"""La grille des temps, au millième près : le début exact de la grosse caisse, et le vrai tempo (128,00 et non 127,99).

De nombreux temps du morceau sont superposés : ce qui revient à chaque temps reste, le reste se fond. L'attaque est la
montée la plus franche. Les graves sont d'abord baissés (`crisp`) : le « clic » d'une grosse caisse arrive jusqu'à 90 ms
avant que la basse qui la suit soit au plus fort, et c'est lui que l'oreille prend pour le temps."""
from __future__ import annotations

import numpy as np


def crisp(y: np.ndarray) -> np.ndarray:
    """Le son sans sa masse de graves (différence avec l'échantillon d'avant)."""
    z = np.empty_like(y)
    z[:1] = 0
    np.multiply(y[:-1], np.float32(-0.95), out=z[1:])
    z[1:] += y[1:]
    return z


def _attack(y: np.ndarray, sr: int, times: np.ndarray) -> tuple[float, float] | None:
    """(décalage en s entre `times` et la vraie attaque de la grosse caisse, netteté)."""
    a, b = int(0.055 * sr), int(0.075 * sr)
    i = np.round(times * sr).astype(np.int64)
    i = i[(i > a) & (i < len(y) - b)]
    if len(i) < 8:
        return None
    seg = y[i[:, None] + np.arange(-a, b)[None, :]] ** 2
    k = max(2, int(0.002 * sr))
    env = np.convolve(seg.mean(axis=0), np.ones(k) / k, mode="valid")
    x0 = k / 2 - a
    top = float(env.max())
    if top <= 0:
        return None
    L = 10 * np.log10(env / top + 1e-4)
    d = max(2, int(0.004 * sr))
    rise = L[2 * d:] - L[:-2 * d]                              # montée sur 8 ms
    late = np.sqrt(env[2 * d:] / top)
    score = rise * late
    j = int(np.argmax(score))
    if rise[j] < 3.0:
        return None                                            # pas d'attaque nette ici
    lo, hi = L[j], L[j + 2 * d]
    seg2 = L[j:j + 2 * d + 1]
    m = int(np.argmax(seg2 >= lo + 0.5 * (hi - lo)))
    return (x0 + j + m) / sr, float(score[j])


def _cluster(o: np.ndarray, w: np.ndarray, tol: float = 0.0035) -> tuple[float, float]:
    """(poids du plus gros paquet de décalages identiques, sa position). Parmi les paquets presque
    aussi gros, le plus tôt : c'est lui le début de la grosse caisse."""
    near = np.abs(o[:, None] - o[None, :]) <= tol
    tot = near @ w
    best = float(tot.max())
    i = int(np.argmin(np.where(tot >= 0.5 * best, o, 9e9)))
    m = near[i]
    c = float((o[m] * w[m]).sum() / w[m].sum())
    m = np.abs(o - c) <= tol
    return best, float((o[m] * w[m]).sum() / w[m].sum()) if m.any() else c


def fine_grid(y: np.ndarray, sr: int, t0: float, period: float) -> tuple[float, float, list, bool]:
    """Précise la grille sur tout le morceau. Renvoie (t0, durée d'un temps, dérive, netteté)."""
    y = crisp(np.asarray(y, np.float32))
    for _ in range(4):                                    # la fenêtre d'écoute suit la grille corrigée
        t1, period, drift, ok = _fine_pass(y, sr, t0, period)
        moved, t0 = abs(t1 - t0), t1
        if moved < 0.003 or drift:
            break
    return t0, period, drift, ok


def _fine_pass(y: np.ndarray, sr: int, t0: float, period: float) -> tuple[float, float, list, bool]:
    """Un morceau électro a presque toujours un tempo rond et constant : on le vérifie sur les attaques."""
    bpm = 60.0 / period
    base = 60.0 / round(bpm) if abs(bpm - round(bpm)) < 0.12 else period
    n = int((len(y) / sr - t0) / base)
    step = 16
    pts = []
    for a in range(0, n - step // 2, step):
        k = np.arange(a, min(a + step, n))
        r = _attack(y, sr, t0 + k * base)
        if r is not None:                                 # l'intro et l'outro comptent plus : c'est là qu'on mixe
            pts.append((k.mean(), r[0], r[1] * (1.5 if a < 0.2 * n or a > 0.8 * n else 1.0)))
    if len(pts) < 4:
        return t0, period, [], bool(pts)
    x, o, w = (np.array(c) for c in zip(*pts))
    b0 = 60.0 / base
    best = None
    for b in np.arange(b0 - 0.32, b0 + 0.3201, 0.005):
        p = 60.0 / b
        weight, pos = _cluster(o - x * (p - base), w)
        if best is None or weight > best[0]:
            best = (weight, p, pos)
    for b in 60.0 / best[1] + np.arange(-0.005, 0.0051, 0.001):
        p = 60.0 / b
        weight, pos = _cluster(o - x * (p - base), w)
        if weight > best[0]:
            best = (weight, p, pos)
    for q in (1, 2):                                      # tempo rond (128 ou 127,5) : préféré s'il colle aussi bien
        v = round(60.0 / best[1] * q) / q
        if abs(v - 60.0 / best[1]) < 0.06:
            weight, pos = _cluster(o - x * (60.0 / v - base), w)
            if weight >= 0.6 * best[0]:
                best = (weight, 60.0 / v, pos)
                break
    weight, p, pos = best
    drift = []
    if weight < 0.3 * w.sum() and len(x) >= 6:            # tempo qui bouge (vrai batteur) : on suit les écarts
        r = o - x * (p - base) - pos
        smooth = np.abs(np.diff(r)) < 0.007
        if smooth.mean() > 0.6 and np.ptp(r) > 0.015:
            r = np.convolve(np.pad(r, 1, mode="edge"), [0.25, 0.5, 0.25], mode="valid")
            drift = [(float(i), float(v)) for i, v in zip(x, r)]
    return t0 + pos, p, drift, True
