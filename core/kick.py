"""La grosse caisse : ronde, punchy ou saturée, et ceux qui ont la même.

Dans les drops, ce qui suit chaque coup (de 45 à 220 ms après l'attaque) est comparé : une grosse caisse de house ne laisse
que du grave, celle d'un hardstyle est saturée et remplit aussi les médiums et les aigus. L'indice va de 1 (sous-marine) à
100 (distordue à fond).

Le portrait en dit plus : l'attaque, la note, la longueur et le grain du coup. Il vient de la médiane d'une soixantaine de coups du
drop : la mélodie et la voix changent d'un temps à l'autre et s'effacent, la grosse caisse reste. Mesuré sur 43 vrais morceaux, le
kick d'un drop retrouve celui de l'autre drop du même morceau huit fois sur dix."""
from __future__ import annotations

import base64

import numpy as np

from . import structure

SR = 11025
KINDS = ("Rond", "Punchy", "Saturé")
_BEATS, _W, _H = 48, 256, 48
_F = np.fft.rfftfreq(_W, 1 / SR)
_LOW, _MID, _HIGH = ((_F >= a) & (_F < b) for a, b in ((30, 160), (160, 900), (900, 4500)))
_WIN = np.hanning(_W).astype(np.float32)


def kind(hard: float) -> str:
    """« Rond », « Punchy », « Saturé », ou "" si la grosse caisse n'a pas été mesurée."""
    return "" if not hard else KINDS[0] if hard < 35 else KINDS[1] if hard < 63 else KINDS[2]


def _drops(cues: list[dict], length: float) -> list[tuple[float, float]]:
    """Les passages les plus pleins : (début, fin) en s."""
    marks = [c for c in cues if structure.kind_of(c) in structure.KINDS]
    marks.sort(key=lambda c: float(c["pos"]))
    ends = [float(c["pos"]) for c in marks[1:]] + [length]
    return [(float(c["pos"]), e) for c, e in zip(marks, ends) if structure.kind_of(c) == "drop"] or [(length * 0.35, length * 0.65)]


def measure(y: np.ndarray, cues: list[dict]) -> int:
    """`y` : le morceau à 11 025 Hz. Saturation de 1 à 100, ou 0 sans grille ni grosse caisse."""
    g = structure.grid_of(cues)
    if not g or not g.get("bpm"):
        return 0
    length, t0, p = len(y) / SR, float(g["pos"]), 60.0 / float(g["bpm"])
    at = [t0 + (round((a - t0) / p) + k) * p for a, b in _drops(cues, length) for k in range(int(round((b - a) / p)))]
    end = min(0.22, p * 0.45)
    pre, n = int(0.012 * SR), int(end * SR) + _W // 2 + _H
    i = np.round(np.array(at) * SR).astype(np.int64) - pre
    i = i[(i >= 0) & (i + pre + n <= len(y))]
    if len(i) < 8:
        return 0
    i = i[np.linspace(0, len(i) - 1, min(_BEATS, len(i))).astype(int)]
    X = y[i[:, None] + np.arange(pre + n)[None, :]]
    S = np.fft.rfft(np.lib.stride_tricks.sliding_window_view(X, _W, axis=1)[:, ::_H] * _WIN, axis=2)
    P = S.real ** 2 + S.imag ** 2                                            # (coups, instants, hauteurs)
    e = P[:, :8][:, :, _LOW].sum((1, 2))
    P = P[e >= np.quantile(e, 0.35) * 0.5]                                   # les temps sans grosse caisse ne comptent pas
    med = np.median(P, 0)
    when = (np.arange(len(med)) * _H + _W / 2 - pre) / SR
    tail = (when > 0.045) & (when < end)
    low, mid, high = (float(med[tail][:, b].sum()) for b in (_LOW, _MID, _HIGH))
    if low <= 1e-9 or not tail.any():
        return 0
    hard = 5 * np.log10(mid / low + 1e-9) + 5 * np.log10(high / low + 1e-9)
    return int(np.clip(round((hard + 26) * 5), 1, 100))


# ======================================================================================
# Le portrait d'un kick
# ======================================================================================
MANY = 64                                                   # coups comparés
BARS = (0.22, 0.34, 0.47, 0.6, 0.78)                        # « même kick » : de une à cinq barres
_W1, _W2, _FFT, _FLOOR = 1024, 256, 2048, 3.5               # graves : fenêtre longue, pour la note ; le reste : fenêtre courte, pour l'attaque
_LOWS, _HIGHS = (32, 42, 52, 62, 75, 90, 110, 140, 180), (180, 300, 500, 850, 1400, 2300, 3700, 5400)
_T1, _T2 = 7, 10                                            # instants
DIM = _T1 * (len(_LOWS) - 1) + _T2 * (len(_HIGHS) - 1)
_F1, _F2 = np.fft.rfftfreq(_FFT, 1 / SR), np.fft.rfftfreq(_W2, 1 / SR)
_B1, _B2 = (np.array([(f >= a) & (f < b) for a, b in zip(e, e[1:])], np.float32).T for f, e in ((_F1, _LOWS), (_F2, _HIGHS)))
_H1, _H2 = np.hanning(_W1).astype(np.float32), np.hanning(_W2).astype(np.float32)
_USUAL = np.frombuffer(base64.b64decode(                    # le kick moyen de 40 morceaux d'électro, pour les petites bibliothèques
    "VIKdrcnSzqp6t9XOuIl0W5jW4a2EWFNEoNnUkW5QWFObybuJc1dgW4+uo46CdoR3gqWki4N/kXlRWlRRTUE3MjQxNTIqIx8sKy0sIxodLi4uKyAYKDk+ODIlHCk7"
    "ODYxIxktOzg0LiQZNEZBPTszMEpXUUpIRERGUEhDQTcy"), np.uint8).astype(np.float32) / 255


def _hits(cues: list[dict], length: float) -> tuple[list[float], float]:
    """Les temps de tous les drops, et la durée d'un temps. Sans grille : rien. (Le premier « drop » n'en est pas toujours un.)"""
    g = structure.grid_of(cues)
    if not g or not g.get("bpm"):
        return [], 0.0
    t0, p = float(g["pos"]), 60.0 / float(g["bpm"])
    return [t0 + (round((a - t0) / p) + k) * p for a, b in _drops(cues, length) for k in range(int(round((b - a) / p)))], p


def portrait(y: np.ndarray, cues: list[dict], length: float = 0.0) -> str:
    """`y` : le morceau (ou son début) à 11 025 Hz ; `length` : sa vraie durée. « - » : pas de grosse caisse à décrire."""
    at, p = _hits(cues, length or len(y) / SR)
    if not at:
        return "-"
    span = min(0.30, p * 0.62)
    i = np.round(np.array(at) * SR).astype(np.int64)
    i = i[(i - _W1 // 2 >= 0) & (i + int(span * SR) + _W1 <= len(y))]
    if len(i) < 8:
        return "-"
    i = i[np.linspace(0, len(i) - 1, min(MANY, len(i))).astype(int)]

    def look(when: np.ndarray, w: int, win: np.ndarray, n: int, bands: np.ndarray) -> np.ndarray:
        k = i[:, None] + np.round(when * SR).astype(np.int64)[None, :] - w // 2
        s = np.fft.rfft(y[k[:, :, None] + np.arange(w)[None, None, :]] * win, n, axis=2)
        return (s.real ** 2 + s.imag ** 2).astype(np.float32) @ bands / (win ** 2).sum()
    low = look(np.linspace(0.02, span - 0.02, _T1), _W1, _H1, _FFT, _B1)
    high = look(np.linspace(0.0, span - 0.01, _T2), _W2, _H2, _W2, _B2)
    e = low.sum((1, 2))
    if float(np.median(e)) < 1e-6:
        return "-"
    keep = e >= np.quantile(e, 0.4) * 0.5                                    # les temps sans grosse caisse ne comptent pas
    v = np.log10(np.concatenate([low[keep].reshape(keep.sum(), -1), high[keep].reshape(keep.sum(), -1)], 1) + 1e-7)
    v = np.median(np.maximum(v - v.max(1, keepdims=True), -_FLOOR), 0)
    return "1" + base64.b64encode(np.round((v + _FLOOR) / _FLOOR * 255).astype(np.uint8).tobytes()).decode()


def read(p: str) -> np.ndarray | None:
    """Un portrait écrit, redevenu des nombres (0 : silence, 1 : le plus fort)."""
    if not p or p[0] != "1":
        return None
    try:
        v = np.frombuffer(base64.b64decode(p[1:]), np.uint8)
    except ValueError:
        return None
    return v.astype(np.float32) / 255 if len(v) == DIM else None


def shape(p: str) -> list[int]:
    """Sa silhouette, pour la dessiner : le grave puis le reste, de 0 à 100, instant par instant."""
    v = read(p)
    if v is None:
        return []
    k = _T1 * (len(_LOWS) - 1)
    a, b = (10 ** ((x - 1) * _FLOOR / 2) for x in (v[:k].reshape(_T1, -1).max(1), v[k:].reshape(_T2, -1).max(1)))      # (de la puissance, en décades, à la hauteur de l'onde)
    return [int(round(100 * float(x))) for x in (*(a / max(a.max(), 1e-3)), *np.minimum(1, 1.5 * b))]


def same(me: str, others: list[tuple[int, str]], limit: int = 40) -> list[tuple[int, int]]:
    """Ceux qui tapent pareil : [(numéro, barres)], le plus proche d'abord. Tous les kicks se ressemblent : c'est l'écart au kick moyen qui parle."""
    x = read(me)
    L = [(u, v) for u, v in ((u, read(p)) for u, p in others) if v is not None]
    if x is None or not L:
        return []
    M = np.array([v for _, v in L])
    mid = (M.sum(0) + 12 * _USUAL) / (len(M) + 12)
    Z, z = M - mid, x - mid
    s = Z @ z / (np.linalg.norm(Z, axis=1) * np.linalg.norm(z) + 1e-9)
    return [(L[i][0], sum(float(s[i]) >= b for b in BARS)) for i in np.argsort(-s)[:limit] if s[i] >= BARS[0]]


def hear(path, cues: list[dict], length: float) -> str:
    """Le portrait d'un morceau déjà rangé. On ne lit pas ce qui suit le dernier drop."""
    from . import analysis
    at, _ = _hits(cues, length)
    if not at:
        return "-"
    y, sr = analysis.decode(path, stop=at[-1] + 2.0)
    return portrait(analysis.resample(y, sr, SR), cues, length)
