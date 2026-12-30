"""La grosse caisse : ronde, punchy ou saturée.

Dans les drops, ce qui suit chaque coup (de 45 à 220 ms après l'attaque) est comparé : une grosse caisse de house ne laisse
que du grave, celle d'un hardstyle est saturée et remplit aussi les médiums et les aigus. L'indice va de 1 (sous-marine) à
100 (distordue à fond)."""
from __future__ import annotations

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
