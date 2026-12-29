"""L'empreinte d'un son, comme Shazam : les points les plus forts de chaque instant, à leur hauteur.

Un extrait de 30 s d'un site est-il VRAIMENT ton fichier, ou seulement un titre qui porte le même nom ? On glisse les
points de l'extrait sur ceux du morceau : si c'est le même enregistrement, une grande partie tombe pile au même
endroit, même après un MP3 compressé, un changement de volume ou une intro ajoutée. Un remix, une reprise ou un
homonyme n'y arrive jamais, même dans la même tonalité et au même tempo.
Rien n'est envoyé nulle part : tout se passe sur le PC, avec l'extrait que le site donne à écouter."""
from __future__ import annotations

import base64
import zlib
from dataclasses import dataclass

import numpy as np

SR = 11025
SIZE, HOP = 1024, 256                 # une image toutes les 23 ms, une hauteur tous les 10,8 Hz
FPS = SR / HOP
LOW, HIGH = 22, 440                   # de 240 à 4700 Hz : ce que tous les MP3 gardent
AROUND_F, AROUND_T = 10, 7            # un point doit dominer ce voisinage
PER_SECOND = 14
SAME = 0.25                           # part de points communs à partir de laquelle c'est le même enregistrement
MAYBE = 0.16
STRETCH = [s for k in range(1, 13) for s in (1 + k / 200, 1 - k / 200)]                          # jusqu'à ± 6 %
_WIN = np.hanning(SIZE + 1)[:-1].astype(np.float32)


@dataclass
class Verdict:
    score: float = 0.0                # part des points de l'extrait retrouvés au bon endroit
    at: float = 0.0                   # où commence l'extrait dans le morceau (s)
    speed: float = 1.0                # vitesse du morceau par rapport à l'extrait

    @property
    def same(self) -> bool:
        return self.score >= SAME

    @property
    def other(self) -> bool:
        return self.score < MAYBE


def _slide_max(a: np.ndarray, r: int, axis: int) -> np.ndarray:
    """Maximum sur 2r+1 voisins, en quelques passes."""
    a = np.moveaxis(a, axis, 0)
    n, w = a.shape[0], 2 * r + 1
    pad = np.full((r,) + a.shape[1:], -np.inf, a.dtype)
    x = np.concatenate([pad, a, pad])
    k = 1
    while k * 2 <= w:                                      # fenêtres de 1, 2, 4, 8…
        x = np.maximum(x[:-k], x[k:])
        k *= 2
    if k < w:
        x = np.maximum(x[:n], x[w - k:w - k + n])
    return np.moveaxis(x[:n], 0, axis)


def points(y: np.ndarray, sr: int) -> np.ndarray:
    """Points d'un son mono : tableau (n, 2) d'entiers, (instant, hauteur), dans l'ordre du temps."""
    from .analysis import resample
    y = resample(np.asarray(y, np.float32), sr, SR)
    n = (len(y) - SIZE) // HOP + 1
    if n < 20:
        return np.zeros((0, 2), np.int32)
    V = np.lib.stride_tricks.sliding_window_view(y, SIZE)[::HOP]
    out = []
    step, edge = 2048, AROUND_T
    for a in range(0, n, step):                           # par morceaux : la mémoire reste petite, même pour un mix de 2 h
        lo, hi = max(0, a - edge), min(n, a + step + edge)
        S = np.abs(np.fft.rfft(V[lo:hi] * _WIN, axis=1)[:, LOW - AROUND_F:HIGH + AROUND_F]).astype(np.float32)
        S = np.log(S + 1e-4)
        S -= S.mean(1, keepdims=True)                     # (le volume ne compte pas)
        top = _slide_max(_slide_max(S, AROUND_F, 1), AROUND_T, 0)
        S, top = S[:, AROUND_F:-AROUND_F], top[:, AROUND_F:-AROUND_F]
        t, f = np.nonzero((S >= top) & (S > 0.8))
        keep = (t + lo >= a) & (t + lo < a + step)
        out.append(np.stack([t[keep] + lo, f[keep], (S[t[keep], f[keep]] * 1000).astype(np.int64)], 1))
    p = np.concatenate(out)
    if not len(p):
        return np.zeros((0, 2), np.int32)
    # les plus forts de chaque seconde : un passage calme en donne autant qu'un drop
    sec = (p[:, 0] / FPS).astype(np.int64)
    p = p[np.lexsort((-p[:, 2], sec))]
    sec = np.sort(sec)
    rank = np.arange(len(p)) - np.searchsorted(sec, sec)
    p = p[rank < PER_SECOND]
    return p[np.lexsort((p[:, 1], p[:, 0]))][:, :2].astype(np.int32)


def pack(p: np.ndarray) -> str:
    if not len(p):
        return ""
    d = np.diff(p[:, 0], prepend=0).clip(0, 65535).astype("<u2").tobytes() + p[:, 1].astype("<u2").tobytes()
    return base64.b85encode(zlib.compress(d, 6)).decode()


def unpack(s: str) -> np.ndarray:
    try:
        a = np.frombuffer(zlib.decompress(base64.b85decode(s or "")), "<u2").reshape(2, -1).astype(np.int32)
    except (ValueError, zlib.error):
        return np.zeros((0, 2), np.int32)
    return np.stack([np.cumsum(a[0]), a[1]], 1)


class Song:
    """Un morceau entier, prêt à être comparé à plusieurs extraits."""

    def __init__(self, p: np.ndarray):
        o = np.argsort(p[:, 1], kind="stable") if len(p) else np.zeros(0, int)
        self.t, self.f = p[o, 0] if len(p) else np.zeros(0, np.int32), p[o, 1] if len(p) else np.zeros(0, np.int32)
        self.first = np.searchsorted(self.f, np.arange(HIGH - LOW + 3))
        self.n = len(p)
        self.long = int(p[:, 0].max()) + 1 if len(p) else 0

    def _votes(self, t: np.ndarray, f: np.ndarray) -> tuple[float, int]:
        """(points communs, décalage) pour le meilleur décalage. Une hauteur et un instant voisins sont acceptés."""
        diffs = []
        for df in (-1, 0, 1):
            g = f + df
            ok = (g >= 0) & (g < len(self.first) - 1)
            a, b = self.first[g[ok]], self.first[g[ok] + 1]
            many = b - a
            if not many.sum():
                continue
            at = np.repeat(a - np.concatenate([[0], np.cumsum(many)[:-1]]), many) + np.arange(many.sum())
            diffs.append(self.t[at] - np.repeat(t[ok], many))
        if not diffs:
            return 0.0, 0
        d = np.concatenate(diffs)
        base = int(d.min())
        h = np.bincount(d - base).astype(np.float32)
        s = h.copy()
        s[1:] += h[:-1]
        s[:-1] += h[1:]
        k = int(s.argmax())
        return float(s[k]), k + base

    def find(self, clip: np.ndarray, stretch: bool = True) -> Verdict:
        """Cherche cet extrait dans le morceau. `stretch` : essaie aussi un peu plus vite ou plus lentement (DJ, vinyle)."""
        if self.n < 60 or len(clip) < 60:
            return Verdict()
        t, f = clip[:, 0], clip[:, 1]
        n, at = self._votes(t, f)
        best = Verdict(min(1.0, n / len(clip)), at / FPS, 1.0)
        if best.same or not stretch:
            return best
        hz = f + LOW
        for s in STRETCH:
            ts = np.round(t / s).astype(np.int64)
            for pitched in (False, True):                 # tonalité gardée (logiciel de DJ) ou qui suit la vitesse (vinyle)
                n, at = self._votes(ts, np.round(hz * s).astype(np.int64) - LOW if pitched else f)
                if n / len(clip) > best.score:
                    best = Verdict(min(1.0, n / len(clip)), at / FPS, s)
        return best


def compare(song: np.ndarray, clip: np.ndarray, stretch: bool = True) -> Verdict:
    return Song(song).find(clip, stretch)


# ---------------------------------------------------------------- gardées à côté des formes d'onde
def _file(k: str):
    from .waves import _dir
    return _dir() / f"{k}.pts"


def save(k: str, p: np.ndarray) -> None:
    if k and len(p):
        try:
            _file(k).write_text(pack(p), encoding="ascii")
        except OSError:
            pass


def load(k: str) -> np.ndarray | None:
    try:
        p = unpack(_file(k).read_text(encoding="ascii")) if k else ()
        return p if len(p) else None
    except (OSError, UnicodeDecodeError):
        return None


def of_file(path, k: str = "") -> np.ndarray:
    """Points d'un fichier : déjà connus, sinon calculés (et gardés)."""
    from . import analysis, memo
    k = k or memo.audio_key(path)
    p = load(k)
    if p is None:
        p = points(*analysis.decode(path))
        save(k, p)
    return p
