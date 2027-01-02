"""Réparer un morceau : les craquements et les crêtes coupées net (saturation), un côté trop faible, des basses qui s'annulent en mono,
un décalage.

Craquement. On prédit chaque instant d'après ceux d'avant (filtre « LPC », trame par trame) : ce que la prédiction rate, c'est
l'inattendu. Un craquement y fait une pointe seule ; un kick ou une charley aussi, mais il reste du son derrière, et le bord d'une onde
grave revient à chaque période : ceux-là ne sont pas touchés, ni ce qui retombe toujours au même endroit du rythme. Les quelques points
abîmés sont recalculés avec leurs voisins.

Crête coupée. Au plafond, l'onde est plate : la vraie forme est retrouvée de la même façon, sous une condition, dépasser le plafond.
Mesuré sur un vrai morceau dont on a aussi la version jamais coupée : l'erreur baisse de 9 dB. Ensuite tout est baissé d'autant,
pour que les crêtes retrouvées tiennent.

Basses en mono. Un club joue les basses sur un seul canal : celles qui sont à l'envers d'un côté, ou trop larges, s'y annulent. Elles sont
remises au centre, à la même force.

Rien n'est écrit ici : le fichier d'origine ne change pas."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np

from . import calme, club, structure

P, FRAME = 32, 2048                                         # ordre de la prédiction pour recalculer, trame pour les crêtes
SOFT, NORMAL, STRONG = 0, 1, 2
_HOW = {SOFT: (8.0, 3.0, 0.30, 1), NORMAL: (8.0, 2.5, 0.55, 3), STRONG: (9.0, 2.0, 0.55, 3)}      # seuil, solitude, retour d'une onde, passages
MANY = 12                                                   # craquements francs par minute à partir desquels on en parle
CEIL = 0.97
CHUNK, EDGE = 10.0, 0.3                                     # secondes par morceau de travail, et ce qui déborde de chaque côté


class Stopped(Exception):
    pass


class Impossible(Exception):
    """Message à montrer tel quel."""


@dataclass
class Bilan:
    """Ce qu'on a trouvé, avant de toucher à quoi que ce soit."""
    clicks: float = 0.0                                     # craquements francs, par minute (ceux qui suivent le rythme ne comptent pas)
    busy: tuple = ()                                        # les endroits du temps où la musique en fait elle-même : on n'y touche pas
    clips: float = 0.0                                      # crêtes coupées, par seconde
    top: tuple = (1.0, 1.0)                                 # le plafond, à gauche et à droite
    peak: float = 0.0                                       # dB
    side: float = 0.0                                       # dB, gauche moins droite
    shift: tuple = (0.0, 0.0)                               # décalage
    bass: float = 0.0                                       # dB que les basses perdent en mono
    flip: bool = False                                      # … parce qu'un côté est à l'envers
    length: float = 0.0

    def found(self) -> dict:
        """Ce qui vaut la peine d'être réparé. (Une crête coupée ressemble à un petit craquement : il en faut bien plus pour en parler.)"""
        return {"clics": self.clicks >= MANY * (8 if self.clips >= 5 else 1), "coupe": self.clips >= 5, "cote": 1.5 <= abs(self.side) <= 9, "mono": self.bass >= 0.7,
                "decalage": max(map(abs, self.shift)) >= 0.02}


# ======================================================================================
# L'inattendu
# ======================================================================================
def _lpc(R: np.ndarray, p: int) -> np.ndarray:
    """Levinson, toutes les trames à la fois."""
    A, E = np.zeros((len(R), p + 1)), R[:, 0].copy()
    A[:, 0] = 1
    for i in range(1, p + 1):
        k = -(R[:, i] + (A[:, 1:i] * R[:, i - 1:0:-1]).sum(1)) / E
        A[:, 1:i] = A[:, 1:i] + k[:, None] * A[:, i - 1:0:-1]
        A[:, i] = k
        E *= 1 - k ** 2
    return A


def _surprise(u: np.ndarray, p: int = 20, n: int = 1024) -> np.ndarray:
    """Ce que les 20 points d'avant n'expliquent pas."""
    h, e = n // 2, np.zeros(len(u))
    m = (len(u) - n) // h + 1
    if m < 1:
        return e
    F = np.lib.stride_tricks.sliding_window_view(u, n)[::h][:m]
    R = np.fft.irfft(np.abs(np.fft.rfft(F * np.hanning(n), 2 * n, axis=1)) ** 2, axis=1)[:, :p + 1]
    R[:, 0] = R[:, 0] * (1 + 1e-6) + 1e-12
    at = (np.arange(m) * h)[:, None] + np.arange(h // 2 - p, h // 2 + h)[None, :]
    y = np.fft.irfft(np.fft.rfft(u[at], n, axis=1) * np.fft.rfft(_lpc(R, p), n, axis=1), axis=1)[:, p:p + h]
    e[h // 2:h // 2 + m * h] = y.reshape(-1)
    return e


def _levels(e: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray, int]:
    """Par tranches de 6 ms : (tranches, niveau ordinaire, points par tranche)."""
    b = int(sr * 0.006)
    n = len(e) // b
    lv = e[:n * b].reshape(n, b)
    return lv, np.partition(lv, b // 2, 1)[:, b // 2] + 1e-7, b


def _clicks(e: np.ndarray, sr: int, how: tuple) -> np.ndarray:
    """Où sont les craquements. `e` : l'inattendu, sans signe."""
    need, alone, again, _ = how
    lv, med, b = _levels(e, sr)
    if len(lv) < 40:
        return np.zeros(0, np.int64)
    base = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(med, 4, "edge"), 9), 1)
    i, v = lv.argmax(1) + np.arange(len(lv)) * b, lv.max(1)
    far = int(sr * 0.09)
    ok = (v > need * base) & (v > 1e-4) & (i > far) & (i < len(e) - far)
    i, v = i[ok], v[ok]
    if not len(i):
        return i
    one = int(sr * 0.001)
    w = np.arange(-5 * one, 6 * one)
    X = e[i[:, None] + w]
    near = (X * (np.abs(w) > one)).max(1)                                    # seul de son espèce à 5 ms à la ronde…
    before = np.sqrt((X[:, (w < -one) & (w > -4 * one)] ** 2).mean(1))
    after = np.sqrt((X[:, (w > 1.5 * one) & (w < 5 * one)] ** 2).mean(1))
    ok = (near * alone <= v) & (after <= 2.2 * before + 1e-9)                # … et rien ne commence là
    i, v = i[ok], v[ok]
    if not len(i):
        return i
    step = max(1, sr // 2000)
    h = int(0.08 * sr) // step
    Y = e[i[:, None] + np.arange(-h * step - step // 2, h * step + step - step // 2)].reshape(len(i), 2 * h + 1, step).max(2)
    Y = np.maximum(Y, np.maximum(np.pad(Y, ((0, 0), (1, 0)))[:, :-1], np.pad(Y, ((0, 0), (0, 1)))[:, 1:]))
    lag = np.arange(int(0.004 * sr) // step, int(0.04 * sr) // step)
    back = np.sort(np.stack([Y[:, h - lag], Y[:, h + lag], Y[:, h - 2 * lag], Y[:, h + 2 * lag]]), 0)[1].max(1)      # revient-il à chaque période ?
    return i[back < again * v]


def _spans(e: np.ndarray, at: np.ndarray, sr: int) -> list[tuple[int, int]]:
    """D'où à où va chaque craquement, sa traîne comprise."""
    _, med, b = _levels(e, sr)
    out, most = [], sr // 490
    for i in at:
        lim = max(0.05 * e[i], 2 * med[min(len(med) - 1, i // b)])
        lo, hi, q = i, i, 0
        while i - lo < most // 2 and q < 4:
            lo -= 1
            q = q + 1 if e[lo] < lim else 0
        lo, q = lo + q - 3, 0
        while hi - i < most and q < 10:
            hi += 1
            q = q + 1 if e[hi] < lim else 0
        out.append((lo, hi - q + 3))
    return out


# ======================================================================================
# Recalculer des points perdus
# ======================================================================================
_LAGS = np.abs(np.arange(P)[:, None] - np.arange(P)[None, :])


def _solve(z: np.ndarray, k: np.ndarray, rounds: int) -> np.ndarray:
    """Les points `k` de `z`, tels que la suite des sons reste la plus prévisible possible (Janssen, 1986)."""
    n = len(z)
    win = np.hanning(n)
    D = np.abs(k[:, None] - k[None, :])
    for _ in range(rounds):
        r = np.fft.irfft(np.abs(np.fft.rfft(z * win, 2 * n)) ** 2)[:P + 1]
        a = np.concatenate([[1.0], -np.linalg.solve(r[_LAGS] + (1e-8 * r[0] + 1e-12) * np.eye(P), r[1:])])
        c = np.correlate(a, a, "full")[P:]
        rest = z.copy()
        rest[k] = 0
        f = np.convolve(rest, np.concatenate([c[:0:-1], c]), "same")[k]
        z[k] = np.linalg.solve(np.where(D <= P, c[np.minimum(D, P)], 0.0), -f)
    return z[k]


def _mend(u: np.ndarray, spans: list[tuple[int, int]]) -> None:
    for lo, hi in spans:
        a, b = max(0, lo - 700), min(len(u), hi + 700)
        z, k = u[a:b].copy(), np.arange(lo - a, hi - a + 1)
        k = k[(k >= P) & (k < len(z) - P)]
        if not len(k):
            continue
        z[k] = np.interp(k, [k[0] - 1, k[-1] + 1], [z[k[0] - 1], z[k[-1] + 1]])
        u[a + k] = _solve(z, k, 2)


def _unclip(u: np.ndarray, top: float) -> int:
    """Rend leur forme aux crêtes coupées. Rend combien."""
    hit = np.abs(u) >= top * 0.9995
    d = np.flatnonzero(np.diff(np.concatenate([[False], hit, [False]])))
    lo, hi = d[::2], d[1::2]
    long_ = hi - lo > 200                                                    # (un plateau aussi long n'est pas une crête)
    for a, b in zip(lo[long_], hi[long_]):
        hit[a:b] = False
    if not hit.any():
        return 0
    src, h = u.copy(), FRAME // 2
    for a in range(0, max(1, len(u) - FRAME + 1), h):
        k = np.flatnonzero(hit[a:a + FRAME])
        k = k[(k >= P) & (k < FRAME - P)]
        if not len(k) or len(k) > FRAME * 0.45 or not ((k >= h // 2) & (k < h // 2 + h)).any():
            continue
        z, s = u[a:a + FRAME].copy(), np.sign(src[a:a + FRAME][k])
        new = s * np.clip(s * _solve(z, k, 3), top, 2.2 * top)               # il ne peut que dépasser
        mid = (k >= h // 2) & (k < h // 2 + h)
        u[a + k[mid]] = new[mid]
    return int((~long_ & (hi - lo >= 3)).sum())


# ======================================================================================
# Tout le morceau
# ======================================================================================
@dataclass
class Copie:
    """Le morceau réparé, prêt à comparer : avant et après au même volume, en 16 bits."""
    sr: int
    before: np.ndarray
    after: np.ndarray
    gain: float = 1.0
    clicks: int = 0
    clips: int = 0
    done: list = field(default_factory=list)


def _lows(y: np.ndarray) -> np.ndarray:
    from .mixer import split_bass
    return split_bass(y, 110.0, 180.0)


def _together(low: np.ndarray) -> tuple[float, bool]:
    """(ce que ces basses perdent en mono, en dB ; un côté est à l'envers)."""
    l2, r2, lr = float((low[:, 0].astype(np.float64) ** 2).sum()), float((low[:, 1].astype(np.float64) ** 2).sum()), float((low[:, 0].astype(np.float64) * low[:, 1]).sum())
    both = l2 + r2
    if both <= 1e-9 * max(1, len(low)):
        return 0.0, False
    return float(min(40.0, max(0.0, -10 * np.log10((both + 2 * lr) / (2 * both) + 1e-9)))), lr < 0


def _load(path, stop) -> tuple[np.ndarray, int]:
    parts, sr = [], 0
    for y, sr in club.blocks(path, 10.0, stop):
        parts.append(y.copy())
    if stop is not None and stop.is_set():
        raise Stopped
    if not parts:
        raise Impossible("Ce fichier ne contient pas de son.")
    return np.concatenate(parts), sr


def _phase(t: np.ndarray, g: dict) -> np.ndarray:
    return ((t - float(g["pos"])) * float(g["bpm"]) / 60) % 1


def _off_beat(t: np.ndarray, cues) -> tuple[float, tuple]:
    """Des craquements tombent n'importe où dans le temps, des percussions toujours aux mêmes endroits. (part de ces instants qui n'a
    rien à voir avec le rythme, les trente-deuxièmes de temps où il s'en passe trop pour que ce soit le hasard)."""
    g = structure.grid_of(cues or [])
    if not g or not g.get("bpm") or len(t) < 8:
        return 1.0, ()
    x, busy = (_phase(t, g) * 32).astype(int) % 32, set()
    for _ in range(4):
        left = x[~np.isin(x, list(busy))]
        n, free = len(left), np.array([i not in busy for i in range(32)])
        if n < 8 or free.sum() < 12:
            return 0.0, tuple(busy)
        o = np.bincount(left, minlength=32)[free]
        odd, k = float(((o - n / len(o)) ** 2).sum() / (n / len(o))), len(o) - 1          # khi-deux : k en moyenne pour le hasard
        if odd < k + 5 * (2 * k) ** 0.5 or odd / n < 0.35:
            return n / len(t) * 32 / len(o), tuple(busy)
        more = {int(i) for i in np.flatnonzero(free)[o > max(4, 2.5 * n / len(o))]}
        if not more:                                                         # (un peu inégal, mais nulle part en particulier)
            return n / len(t) * 32 / len(o), tuple(busy)
        busy |= more
    return 0.0, tuple(busy)


def look(path, cues=None, stop=None, sound=None) -> tuple[Bilan, np.ndarray, int]:
    """(ce qui ne va pas, le son, sa fréquence)."""
    y, sr = sound or _load(path, stop)
    b = Bilan(length=len(y) / sr)
    top = np.maximum(y.max(0), -y.min(0)).astype(float)
    b.peak = float(20 * np.log10(max(top.max(), 1e-9)))
    b.top = tuple(float(t) for t in top)
    b.shift = tuple(float(v) for v in y.mean(0, dtype=np.float64))
    if 0.3 < top.max() <= 1.02:
        b.clips = round(sum(club.runs(y[:, c:c + 1], t * 0.9995) for c, t in enumerate(top)) / b.length, 1)
    e = (y.astype(np.float64) ** 2).sum(0) if len(y) < 2e7 else (y[::7].astype(np.float64) ** 2).sum(0)
    b.side = float(np.clip(10 * np.log10((e[0] + 1e-9) / (e[1] + 1e-9)), -60, 60))
    if abs(b.side) < 20:                                                     # (un seul côté joue : rien à comparer)
        b.bass, b.flip = _together(_lows(y))
    hits = []
    step = int(CHUNK * sr)
    for a in range(0, len(y), step * (1 if len(y) < 12 * step else 2)):      # (un morceau sur deux suffit pour savoir)
        if stop is not None and stop.is_set():
            raise Stopped
        for c in (0, 1):
            u = y[a:a + step, c].astype(np.float64)
            hits += [(a + i) / sr for i in _clicks(np.abs(_surprise(u)), sr, _HOW[SOFT])]
    t = np.unique(np.round(np.array(sorted(hits)), 3)) if hits else np.zeros(0)
    free, b.busy = _off_beat(t, cues)
    b.clicks = round(free * len(t) / b.length * 60 * (1 if len(y) < 12 * step else 2), 1)
    return b, y, sr


def repair(y: np.ndarray, sr: int, b: Bilan, what: dict, cues=None, stop=None, progress=lambda a, n: None) -> Copie:
    """`what` : {clics: 0 à 2 ou None, coupe, cote, mono, decalage}. Le son `y` n'est pas modifié."""
    out = np.empty_like(y)
    how, unclip = what.get("clics"), bool(what.get("coupe"))
    step, edge = int(CHUNK * sr), int(EDGE * sr)
    jobs = [(a, c) for a in range(0, len(y), step) for c in (0, 1)]
    done, count = [0], {"clicks": 0, "clips": 0}
    g = structure.grid_of(cues or [])

    def one(job):
        if stop is not None and stop.is_set():
            return
        a, c = job
        lo, hi = max(0, a - edge), min(len(y), a + step + edge)
        u = y[lo:hi, c].astype(np.float64)
        if what.get("decalage"):
            u -= b.shift[c]
        if unclip and b.clips and len(u) >= FRAME:
            count["clips"] += _unclip(u, b.top[c] if not what.get("decalage") else max(abs(b.top[c] - b.shift[c]), 1e-3))
        if how is not None and len(u) > sr // 2:
            for _ in range(_HOW[how][3]):
                e = np.abs(_surprise(u))
                at = _clicks(e, sr, _HOW[how])
                at = at[(at + lo >= a) & (at + lo < a + step)] if len(at) else at
                if len(at) and g and b.busy:
                    at = at[~np.isin((_phase((at + lo) / sr, g) * 32).astype(int) % 32, b.busy)]
                if not len(at):
                    break
                count["clicks"] += len(at)
                _mend(u, _spans(e, at, sr))
        out[a:a + step, c] = u[a - lo:a - lo + step]
        done[0] += 1
        progress(done[0], len(jobs))
    with ThreadPoolExecutor(max_workers=max(1, calme.few())) as ex:
        list(ex.map(one, jobs))
    if stop is not None and stop.is_set():
        raise Stopped
    if what.get("cote"):                                                     # le côté faible remonte
        out[:, 1 if b.side > 0 else 0] *= 10 ** (abs(b.side) / 20)
    if what.get("mono"):                                                     # les basses au centre, à la même force
        low = _lows(out)
        lost, flip = _together(low)
        one = (low[:, 0] - low[:, 1] if flip else low[:, 0] + low[:, 1]) / 2
        was, now = float((low.astype(np.float64) ** 2).mean()), float((one.astype(np.float64) ** 2).mean())
        out += (one * min(2.0, (was / max(now, 1e-12)) ** 0.5)).astype(np.float32)[:, None] - low
        progress(len(jobs), len(jobs))
    top = float(max(out.max(initial=0), -out.min(initial=0)))
    gain = min(1.0, CEIL / max(top, 1e-9))

    def pcm(x):
        return (np.clip(x * gain, -1, 1) * 32767).astype("<i2")
    return Copie(sr, pcm(y), pcm(out), gain, count["clicks"], count["clips"], [k for k in ("clics", "coupe", "cote", "mono", "decalage") if what.get(k) not in (None, False)])
