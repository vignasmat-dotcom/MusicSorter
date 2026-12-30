"""La tonalité : dans quelle gamme est un morceau (Am, F#m, C…).

Réseau « S-KEY » de Deezer Research (ICASSP 2025, licence MIT, voir tonalite-LICENCE.txt), refait en numpy : le son devient
un spectre note par note (12 notes sur 7 octaves), puis sept petites couches donnent une chance à chacune des 24 gammes.
Il a appris sur un million de morceaux ; l'ancienne méthode comparait seulement les notes à deux profils écrits en 1982.

Mêmes réponses que l'original, en bien plus rapide : une seule transformée de Fourier sert à toutes les octaves, et chaque
calcul avance par petits blocs qui restent dans la mémoire rapide du processeur."""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

FILE = Path(__file__).with_name("tonalite.npz")
SR, HOP, NOTES = 11025, 256, 84
MAJ = (9, 10, 11, 0, 1, 2, 3, 4, 5, 6, 7, 8)              # sortie n -> note (0 = do) ; le réseau commence au la
MIN = (11, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10)              # et au si pour les gammes mineures
VERSION, COUNT = 2, 3                                     # 1 : l'ancienne méthode, par profils
_BLOCK = 1 << 15

_net: dict | None = None
_lock = threading.Lock()


def available() -> bool:
    return FILE.exists()


def listen(y: np.ndarray) -> tuple[int, bool, float]:
    """`y` : le son à 11 025 Hz. (note de 0 = do à 11 = si, mineur ?, certitude de 0 à 1).
    Trois extraits de 12 s répartis dans le morceau suffisent : même réponse que sur le morceau entier, bien plus vite."""
    w = 12 * SR
    if len(y) > (w + SR) * COUNT:
        y = np.concatenate([y[a:a + w] for a in np.linspace(0, len(y) - w, COUNT + 2)[1:-1].astype(int)])
    p = scores(y)
    i = int(p.argmax())
    return i % 12, i >= 12, float(p[i])


def _load() -> dict:
    global _net
    with _lock:
        if _net is None:
            with np.load(FILE) as z:
                n = {k: z[k].astype(np.float32) for k in z.files}
            n["k"] = np.concatenate([n.pop("kr"), n.pop("ki")]).T.copy()   # (128 points, 12 notes : réel puis imaginaire)
            _net = n
        return _net


# ======================================================================================
# Le spectre note par note
# ======================================================================================
def _good(n: int) -> int:
    """Taille voisine, facile pour la transformée de Fourier (produit de 2, 3 et 5), multiple de 1024."""
    m = max(1, -(-n // 1024))
    while True:
        k = m
        for p in (2, 3, 5):
            while k % p == 0:
                k //= p
        if k == 1:
            return m * 1024
        m += 1


def spectrum(y: np.ndarray) -> np.ndarray:
    """`y` : le son à 11 025 Hz. Décibels ramenés entre 0 et 1 : (84 notes, un instant toutes les 23 ms)."""
    n = _load()
    y = np.asarray(y, np.float32)
    X, out, t = np.fft.rfft(y, _good(y.size + 128)), [], y.size // HOP + 1
    for i in range(8):
        hop = HOP >> i
        if i:                                              # l'octave du dessous : deux fois moins de points
            X = X[:len(X) // 2 + 1] * np.float32(0.5)
            y = np.fft.irfft(X, len(X) * 2 - 2)
        p = np.concatenate([y[64:0:-1], y[:(t - 1) * hop + 64]])
        if p.size < (t - 1) * hop + 128:
            p = np.pad(p, (0, (t - 1) * hop + 128 - p.size))
        f = np.lib.stride_tricks.as_strided(p, (t, 128), (p.itemsize * hop, p.itemsize), writeable=False)
        r = np.ascontiguousarray(f) @ n["k"]
        out.append((r[:, :12] ** 2 + r[:, 12:] ** 2).T)
    m = np.concatenate(out[::-1])[9:93] * n["len"][:NOTES, None]
    db = 5 * np.log10(np.maximum(m, 1e-20))
    return (np.maximum(db, db.max() - 80) / 80 + 1).astype(np.float32)


# ======================================================================================
# Le réseau
# ======================================================================================
def _gelu(x: np.ndarray) -> np.ndarray:
    """max(x, 0) - |x| / 2 / P(|x|)^4 (Abramowitz et Stegun 7.1.27, erreur < 0,0005), sur place et par blocs."""
    f = x.reshape(-1)
    a, p = np.empty(_BLOCK, np.float32), np.empty(_BLOCK, np.float32)
    for i in range(0, f.size, _BLOCK):
        v = f[i:i + _BLOCK]
        u, q = a[:v.size], p[:v.size]
        np.abs(v, out=u)
        np.multiply(u, 0.019527, out=q)
        for c in (0.00034365, 0.1151945, 0.19685358):
            q += np.float32(c)
            q *= u
        q += 1
        np.multiply(q, q, out=q)
        np.multiply(q, q, out=q)
        np.divide(u, q, out=u)
        u *= np.float32(0.5)
        np.maximum(v, 0, out=v)
        v -= u
    return x


def _norm(x: np.ndarray) -> np.ndarray:
    f = x.reshape(-1)
    m = float(f.mean(dtype=np.float64))
    f = f - np.float32(m)
    f *= np.float32(1 / np.sqrt(float(f @ f) / f.size + 1e-5))
    return f.reshape(x.shape)


def _depth(x: np.ndarray, w: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Convolution canal par canal, bords répétés : les décalages dans le temps d'un côté, un produit de matrices, puis les notes."""
    k = w.shape[-1]
    r = k // 2
    c, f, t = x.shape
    out, lag = np.empty((c, f, t), np.float32), np.empty((k, f + 2 * r, t), np.float32)
    for i in range(c):
        p, o = np.pad(x[i], r, mode="edge"), out[i]
        for v in range(k):
            lag[v] = p[:, v:v + t]
        m = (w[i, 0] @ lag.reshape(k, -1)).reshape(k, f + 2 * r, t)
        np.add(m[0, :f], b[i], out=o)
        for u in range(1, k):
            o += m[u, u:u + f]
    return out


def _mix(h: np.ndarray, w1: np.ndarray, b1: np.ndarray, w2: np.ndarray, b2: np.ndarray, g: np.ndarray, x: np.ndarray) -> None:
    """x += les deux couches denses du bloc, appliquées à h point par point."""
    c = len(b2)
    h, o = h.reshape(c, -1), x.reshape(c, -1)
    w2, b2 = w2 * g[:, None], (b2 * g)[:, None]
    for i in range(0, h.shape[1], 1024):
        z = w1 @ h[:, i:i + 1024]
        z += b1[:, None]
        o[:, i:i + 1024] += w2 @ _gelu(z) + b2


def scores(y: np.ndarray | None, spec: np.ndarray | None = None) -> np.ndarray:
    """Chance de chacune des 24 gammes : 12 majeures puis 12 mineures, à partir de do."""
    n = _load()
    x = (spectrum(y) if spec is None else spec)[None]
    for i in range(7):
        w, b = n[f"time_downsampling_blocks.{i}.conv.weight"][:, :, 0], n[f"time_downsampling_blocks.{i}.conv.bias"]
        c, f, t = x.shape
        t //= 2
        if not t:
            break
        z = _norm(x)[:, :, :2 * t].reshape(c, f * t, 2).transpose(0, 2, 1).reshape(2 * c, f * t)      # deux instants d'un coup
        x = w.reshape(len(b), 2 * c) @ z
        x += b[:, None]
        x = _gelu(x).reshape(-1, f, t)
        q = f"convnext_blocks.{i}."
        _mix(_norm(_depth(x, n[q + "dwconv.weight"], n[q + "dwconv.bias"])), n[q + "pwconv1.weight"], n[q + "pwconv1.bias"],
             n[q + "pwconv2.weight"], n[q + "pwconv2.bias"], n[q + "gamma"], x)
    v = x.reshape(x.shape[0], 7, 12, -1).mean((1, 3))                      # les octaves et le temps réunis
    v = n["classifier.weight"][:, :, 0, 0] @ v + n["classifier.bias"][:, None]
    v = (v - n["batch_norm.running_mean"][:, None]) / np.sqrt(n["batch_norm.running_var"][:, None] + 1e-5)
    e = np.exp(v - v.max())
    e /= e.sum()
    out = np.empty(24, np.float32)
    out[list(MAJ)] = e[0]
    out[[12 + m for m in MIN]] = e[1]
    return out
