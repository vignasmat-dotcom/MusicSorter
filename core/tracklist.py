"""La tracklist d'un mix, retrouvée au son. On écoute une fenêtre de temps en temps, on cherche à quel morceau elle appartient (voir
annuaire.py), puis on suit ce morceau dans le mix, seconde par seconde, jusqu'à l'endroit où il entre et celui où il sort. Une vidéo
filmée en soirée passe par le même chemin. Tout se fait sur le PC."""
from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import analysis, empreinte
from .empreinte import FPS, HOP, LOW, SIZE, SR

WINDOW = 12.0                                              # secondes comparées à chaque essai
CHUNK, STEP = 5.0, 2.5                                     # en suivant un morceau : par tranches de cinq secondes
SHORTEST = 12.0                                            # en dessous, c'est un bruit ou un clin d'œil du DJ
CLEAN = 0.24                                               # part des points qui doivent venir du morceau, sur un son propre (un vrai en donne 0,4 à 0,8)
HOLE = 25.0                                                # un passage sans nom plus court qu'une transition n'est pas un titre
LEFT = "musicsorter-mix-"                                  # nos fichiers provisoires
_BIG = 1 << 20


class Unreadable(Exception):
    """Message à montrer tel quel."""


# ======================================================================================
# Lire un long fichier
# ======================================================================================
def _sweep() -> None:
    """Un fichier provisoire resté là (PC éteint en pleine recherche) est effacé la fois suivante."""
    try:
        for f in Path(tempfile.gettempdir()).glob(LEFT + "*.pcm"):
            if time.time() - f.stat().st_mtime > 6 * 3600:
                f.unlink()
    except OSError:
        pass


class Mix:
    """Le son d'un mix : ses points, sa forme d'onde, et de quoi réécouter un passage. Trois heures tiennent dans un petit fichier
    provisoire, jamais en mémoire."""

    def __init__(self, path, stop=lambda: False, progress=lambda sec: None):
        from .media import _NOWINDOW, ffmpeg_exe, why_unavailable
        from .sets import Columns
        exe = ffmpeg_exe()
        if not exe:
            raise Unreadable(why_unavailable())
        _sweep()
        fd, self.raw = tempfile.mkstemp(suffix=".pcm", prefix=LEFT)
        self.n, cols, parts, self.stopped = 0, Columns(SR), [], False
        cmd = [exe, "-v", "error", "-nostdin", "-i", str(path), "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
        err: list[bytes] = []
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **_NOWINDOW)
            th = threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True)
            th.start()
            edge = 12 * HOP                                # (de quoi juger les points du bord)
            left, done = np.zeros(0, np.int16), 0          # `done` : première image pas encore jugée
            with os.fdopen(fd, "wb") as f:
                while True:
                    if stop():
                        self.stopped = True
                        p.kill()
                        break
                    b = p.stdout.read(SR * 2 * 60)
                    if b:
                        b = b[:len(b) // 2 * 2]
                        f.write(b)
                        y = np.frombuffer(b, "<i2")
                        self.n += len(y)
                        cols.add(np.repeat(y[:, None], 2, 1))
                        left = np.concatenate([left, y])
                        progress(self.n / SR)
                    if len(left) > 4 * edge or not b:
                        start = self.n - len(left)         # (toujours un multiple de HOP)
                        q = empreinte.points(left.astype(np.float32) / 32768, SR)
                        q[:, 0] += start // HOP
                        end = (self.n - edge - SIZE) // HOP if b else 1 << 40
                        parts.append(q[(q[:, 0] >= done) & (q[:, 0] < end)])
                        done = end
                        cut = max(0, done * HOP - edge - start) // HOP * HOP if b else 0
                        left = left[cut:]
                    if not b:
                        break
            p.wait(timeout=30)
            th.join(timeout=2)
        except (OSError, subprocess.SubprocessError) as e:
            self.close()
            raise Unreadable(f"je n'arrive pas à lire ce fichier : {e}") from e
        if self.n < SR * 3 and not self.stopped:
            self.close()
            said = b"".join(err).decode("utf-8", "replace").strip().splitlines()
            none = any("matches no streams" in x or "does not contain any stream" in x for x in said)
            raise Unreadable("ce fichier ne contient pas de son." if none else "je n'arrive pas à lire ce fichier.")
        self.points = np.concatenate(parts) if parts else np.zeros((0, 2), np.int32)
        self.dur = self.n / SR
        self.wave = cols.wave()

    def sound(self, a: float, b: float) -> np.ndarray:
        """Un passage, en mono (11 025 Hz)."""
        i, j = max(0, int(a * SR)), min(self.n, int(b * SR))
        if j <= i:
            return np.zeros(0, np.float32)
        return np.fromfile(self.raw, "<i2", count=j - i, offset=i * 2).astype(np.float32) / 32768

    def close(self) -> None:
        try:
            os.unlink(self.raw)
        except OSError:
            pass


# ======================================================================================
# Suivre un morceau dans le mix
# ======================================================================================
@dataclass
class Hit:
    """Un morceau entendu de `start` à `end` (secondes du mix)."""
    key: object
    start: float
    end: float
    at: float                                              # où il en est quand il entre (secondes du morceau)
    speed: float
    pitched: bool
    share: float                                           # part des points du passage qui viennent de lui
    sure: bool = True
    dense: float = 0.0                                     # la même chose, tous les trous du passage compris : ce qui sépare le vrai du faux
    mine: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int64), repr=False)     # les points du mix qu'il explique

    @property
    def long(self) -> float:
        return self.end - self.start


class _Trail:
    """Les points d'un morceau, pour demander vite « y en a-t-il un à cette hauteur, vers cet instant ? »."""

    def __init__(self, p: np.ndarray):
        self.keys = np.sort((p[:, 1].astype(np.int64) + 2) * _BIG + p[:, 0])
        self.long = int(p[-1, 0]) + 1 if len(p) else 0

    def near(self, u: np.ndarray, f: np.ndarray, reach: int) -> tuple[int, int, np.ndarray]:
        """(points communs, petit décalage à corriger, lesquels) autour des instants attendus `u`."""
        who, off = [], []
        for d in (-1, 0, 1):
            k = (f + d + 2) * _BIG + u
            a, b = np.searchsorted(self.keys, k - reach), np.searchsorted(self.keys, k + reach, "right")
            many = np.maximum(0, b - a)
            total = int(many.sum())
            if total:
                at = np.repeat(a - np.concatenate([[0], np.cumsum(many)[:-1]]), many) + np.arange(total)
                i = np.repeat(np.arange(len(u)), many)
                who.append(i)
                off.append(self.keys[at] - k[i])
        if not who:
            return 0, 0, np.zeros(0, np.int64)
        who, off = np.concatenate(who), np.concatenate(off)
        h = np.bincount(off + reach, minlength=2 * reach + 1)
        s = h.copy()
        s[1:] += h[:-1]
        s[:-1] += h[1:]
        d = int(s.argmax()) - reach
        i = np.unique(who[np.abs(off - d) <= 1])
        return len(i), d, i


def follow(trail: _Trail, pts: np.ndarray, t0: float, at: float, speed: float, pitched: bool) -> Hit | None:
    """Suit un morceau des deux côtés de l'instant `t0` du mix, où il en est à `at` secondes. La vitesse est recalée en chemin."""
    mt, mf = pts[:, 0], pts[:, 1].astype(np.int64)
    w, step = CHUNK * FPS, STEP * FPS
    got: list[tuple[float, float, int, int, np.ndarray]] = []               # (début, fin, points communs, points, lesquels)
    firm = [(t0 * FPS, at * FPS)]
    sp = speed
    for way in (1, -1):
        s, T, u0 = sp, t0 * FPS, at * FPS
        seen, miss, first = [(T, u0)], 0, True
        while miss < 5:
            a = T if way > 0 else T - w
            if a + w < mt[0] or a > mt[-1]:
                break
            u = u0 + (a - T) * s
            if u + w * s < 0 or u > trail.long:
                break
            i, j = np.searchsorted(mt, (a, a + w))
            if j - i >= 10:
                f = np.rint((mf[i:j] + LOW) / s).astype(np.int64) - LOW if pitched else mf[i:j]
                n, d, who = trail.near(np.rint(u + (mt[i:j] - a) * s).astype(np.int64), f, 14 if first else 8)
                if n >= 8 and n >= 0.14 * (j - i):
                    got.append((a, a + w, n, j - i, who + i))
                    u0 += d * (1.0 if first else 0.6)
                    seen.append((a + w / 2, u + (w / 2) * s + d))
                    miss = 0
                    if len(seen) >= 5:                     # (le DJ a pu changer la vitesse : on recale sur les derniers passages)
                        q = np.array(seen[-9:])
                        k = float(np.polyfit(q[:, 0] - q[0, 0], q[:, 1], 1)[0])
                        if abs(k / s - 1) < 0.02:
                            s = k
                    first = False
                else:
                    miss += 1
            u0 += way * step * s
            T += way * step
        if way > 0:
            sp = s if len(seen) >= 5 else sp
        firm += seen[1:]
    if not got:
        return None
    a, b = max(0.0, min(x[0] for x in got)), max(x[1] for x in got)
    mine = np.unique(np.concatenate([x[4] for x in got]))
    q = np.array(sorted(firm))
    if len(q) >= 4:
        k, c = np.polyfit(q[:, 0], q[:, 1], 1)
        if abs(k / speed - 1) < 0.04:
            speed, at = float(k), float(k * a + c) / FPS
        else:
            at = float(np.interp(a, q[:, 0], q[:, 1])) / FPS
    else:
        at = at - (t0 - a / FPS) * speed
    i, j = np.searchsorted(mt, (a, b))
    return Hit(None, a / FPS, min(b, float(mt[-1]) + 1) / FPS, max(0.0, at), speed, pitched, sum(x[2] for x in got) / sum(x[3] for x in got), True, len(mine) / max(1, int(j - i)), mine)


# ======================================================================================
# Tout le mix
# ======================================================================================
def _gaps(spans: list[tuple[float, float]], dur: float) -> list[tuple[float, float]]:
    out, t = [], 0.0
    for a, b in sorted(spans):
        if a > t:
            out.append((t, a))
        t = max(t, b)
    return out + ([(t, dur)] if dur > t else [])


def find(mix: Mix, book, points_of, stop=lambda: False, progress=lambda part, hits: None, noisy: bool = False) -> list[Hit]:
    """Les morceaux du mix, dans l'ordre. `book` : l'annuaire ; `points_of(clé)` : les points d'un morceau. `noisy` : filmé au téléphone."""
    pts, dur = mix.points, mix.dur
    hits: list[Hit] = []
    if not len(pts):
        return hits
    mt = pts[:, 0]
    trails: dict = {}
    free = np.ones(len(pts), bool)                         # les points que personne n'explique encore
    tried: list[float] = []

    def listen(t: float, rest: bool = False, deep: bool = True) -> bool:
        """Essaie la fenêtre centrée sur `t`. `rest` : seulement avec les points encore sans propriétaire (un deuxième morceau dessous)."""
        tried.append(t)
        half = WINDOW / 2
        a = min(max(0.0, t - half), max(0.0, dur - WINDOW))
        i, j = np.searchsorted(mt, (a * FPS, (a + WINDOW) * FPS))
        clip = pts[i:j][free[i:j]] if rest else pts[i:j]
        if len(clip) < 40:
            return False
        y = mix.sound(a - 9, a + WINDOW + 9)
        bpm = analysis.tempo(y, SR) if len(y) > 10 * SR else 0.0
        r = book.ask(clip, bpm, deep or not bpm, 0.0 if noisy else CLEAN)
        if r is None or not (r.maybe if noisy else r.share >= CLEAN and r.z >= 8 or r.share >= 0.35):
            return False
        if r.key not in trails:
            p = points_of(r.key)
            if p is None or not len(p):
                return False
            trails[r.key] = _Trail(p)
        t0 = float(clip[0, 0]) / FPS
        h = follow(trails[r.key], pts, t0, r.at, r.speed, r.pitched)
        if h is None or (h.long < 8 or h.dense < 0.11 if noisy else h.long < SHORTEST or h.share < CLEAN) or rest and free[h.mine].mean() < 0.5:
            return False
        h.key, h.sure = r.key, not noisy or h.dense >= (0.14 if h.long >= 30 else 0.2)          # (sinon, affiché « peut-être »)
        hits.append(h)
        free[h.mine] = False
        return True

    def heard() -> list[tuple[float, float]]:
        return [(h.start, h.end) for h in hits]
    for space, most in ((60.0, 1e9), (27.0, 1e9), (12.0, 90.0)):       # d'abord de loin en loin, puis dans ce qui reste
        while not stop():
            todo = []
            for a, b in _gaps(heard(), dur):
                if not (6 if noisy else 10) <= b - a <= most:
                    continue
                n = max(1, round((b - a) / space))
                todo += [t for t in (a + (b - a) * (k + 0.5) / n for k in range(n)) if all(abs(t - x) > 5 for x in tried)]
            fresh = False
            for k, t in enumerate(todo):
                if stop():
                    break
                if any(a <= t <= b for a, b in heard()):
                    continue
                fresh = listen(t, deep=noisy or space != 27 or k % 2 == 0) or fresh
                progress(1 - sum(b - a for a, b in _gaps(heard() + [(x - 10, x + 10) for x in tried], dur)) / dur, hits)
            if not fresh:
                break
    if not noisy:                                          # un deuxième morceau caché sous le premier (longs mélanges, a cappella)
        for a in np.arange(0, max(0.0, dur - 15), 15.0):
            if stop():
                break
            i, j = np.searchsorted(mt, (a * FPS, (a + 15) * FPS))
            if j - i > 60 and 0.5 < free[i:j].mean() < 0.995 and any(x <= a + 7 <= y for x, y in heard()):
                listen(a + 7.5, rest=True)
    return tidy(hits, noisy)


def tidy(hits: list[Hit], noisy: bool = False) -> list[Hit]:
    """Un seul passage par morceau joué : les bouts recollés, et les sosies (la même musique en deux versions) réduits au plus long."""
    hits = sorted(hits, key=lambda h: -h.long)
    keep: list[Hit] = []
    for h in hits:
        same = next((k for k in keep if k.key == h.key and h.start - k.end < 60 and k.start - h.end < 60), None)
        if same is not None:
            if h.start < same.start:
                same.at = h.at
            n, m = len(same.mine), len(h.mine)
            same.share, same.dense = (same.share * n + h.share * m) / max(1, n + m), max(same.dense, h.dense)
            same.start, same.end, same.sure = min(same.start, h.start), max(same.end, h.end), same.sure or h.sure
            same.mine = np.union1d(same.mine, h.mine)
            continue
        if any(len(h.mine) and np.isin(h.mine, k.mine, assume_unique=True).mean() > 0.55 for k in keep):
            continue
        keep.append(h)
    return sorted((h for h in keep if noisy or h.long >= SHORTEST), key=lambda h: h.start)


def holes(hits: list[Hit], dur: float) -> list[tuple[float, float]]:
    """Les passages où aucun morceau n'a été reconnu."""
    return [(a, b) for a, b in _gaps([(h.start, h.end) for h in hits], dur) if b - a >= HOLE]


def open_mix(path, stop=lambda: False, progress=lambda sec: None) -> Mix:
    if not Path(path).is_file():
        raise Unreadable("ce fichier n'existe plus.")
    return Mix(path, stop, progress)


def piece(path, at: float, sec: float) -> np.ndarray:
    """Quelques secondes d'un long fichier, en mono (11 025 Hz), sans le lire en entier."""
    from .media import _NOWINDOW, ffmpeg_exe
    exe = ffmpeg_exe()
    if not exe:
        return np.zeros(0, np.float32)
    try:
        b = subprocess.run([exe, "-v", "error", "-nostdin", "-ss", f"{max(0.0, at):.2f}", "-t", f"{sec:.2f}", "-i", str(path), "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                           capture_output=True, timeout=60, **_NOWINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return np.zeros(0, np.float32)
    return np.frombuffer(b[:len(b) // 2 * 2], "<i2").astype(np.float32) / 32768
