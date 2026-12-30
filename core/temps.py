"""Les temps : où tombe chaque temps, et lequel est le premier de la mesure.

Réseau « Beat This! » (petite version) de l'université de Linz (ISMIR 2024, licence MIT, voir temps-LICENCE.txt), refait en
numpy. Il a appris sur des milliers de morceaux de tous les genres, et il entend une mesure là où la grosse caisse ne dit rien.
Il est bien plus lent que la grille habituelle (structure.py) : il ne sert que quand elle hésite."""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

FILE = Path(__file__).with_name("temps.npz")
SR, HOP, N_FFT, MELS, FPS = 22050, 441, 1024, 128, 50
LONG = 1000                                               # instants écoutés d'un coup : 20 s

_net: dict | None = None
_lock = threading.Lock()


def available() -> bool:
    return FILE.exists()


def _load() -> dict:
    global _net
    with _lock:
        if _net is None:
            with np.load(FILE) as z:
                n = {k: z[k].astype(np.float32) for k in z.files}
            lin, log = 200 / 3, np.log(6.4) / 27           # échelle « mel » de Slaney

            def mel(f):
                return f / lin if f < 1000 else 15 + np.log(f / 1000) / log
            m = np.linspace(mel(30.0), mel(11000.0), MELS + 2)
            e = np.where(m < 15, m * lin, 1000 * np.exp((m - 15) * log))
            f = np.arange(N_FFT // 2 + 1) * SR / N_FFT
            lo, mid, hi = e[:-2], e[1:-1], e[2:]
            n["mel"] = np.maximum(0, np.minimum((f[:, None] - lo) / (mid - lo), (hi - f[:, None]) / (hi - mid))).astype(np.float32)
            n["win"] = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT)).astype(np.float32)
            _net = n
        return _net


def picture(y: np.ndarray) -> np.ndarray:
    """Le son vu par le réseau : 128 hauteurs, toutes les 20 ms (son à 22 050 Hz, mono)."""
    n = _load()
    p = np.pad(np.asarray(y, np.float32), N_FFT // 2, mode="reflect")
    f = np.lib.stride_tricks.sliding_window_view(p, N_FFT)[::HOP]
    out = np.empty((len(f), MELS), np.float32)
    for i in range(0, len(f), 256):
        out[i:i + 256] = np.abs(np.fft.rfft(f[i:i + 256] * n["win"], axis=1)).astype(np.float32) @ n["mel"]
    return np.log1p(out * np.float32(1000 / np.sqrt(N_FFT)))


# ======================================================================================
# Le réseau
# ======================================================================================
def _gelu(x: np.ndarray) -> np.ndarray:
    """max(x, 0) - |x| / 2 / P(|x|)^4 (Abramowitz et Stegun 7.1.27, erreur < 0,0005), sur place et par blocs."""
    f, k = x.reshape(-1), 1 << 15
    a, p = np.empty(k, np.float32), np.empty(k, np.float32)
    for i in range(0, f.size, k):
        v = f[i:i + k]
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


def _rms(x: np.ndarray, g: np.ndarray) -> np.ndarray:
    r = np.sqrt(np.einsum("...i,...i->...", x, x))[..., None]
    return x / np.maximum(r, 1e-12) * (g * np.float32(np.sqrt(len(g))))


def _turn(n: int) -> tuple[np.ndarray, np.ndarray]:
    a = np.arange(n)[:, None] / 10000 ** (np.arange(0, 32, 2) / 32)
    return np.cos(a).astype(np.float32), np.sin(a).astype(np.float32)


def _spin(x: np.ndarray, c: np.ndarray, s: np.ndarray) -> np.ndarray:
    """Position dans le temps (ou dans les hauteurs), donnée par une rotation."""
    out = np.empty_like(x)
    a, b = x[..., 0::2], x[..., 1::2]
    out[..., 0::2] = a * c - b * s
    out[..., 1::2] = b * c + a * s
    return out


def _attend(q: np.ndarray, k: np.ndarray, v: np.ndarray) -> np.ndarray:
    """softmax(q k') v, une ligne à la fois : la grande table reste dans la mémoire rapide."""
    q = q * np.float32(1 / np.sqrt(32))
    out = np.empty_like(v)
    many, n = q.shape[0], q.shape[1]
    if n <= 64:                                            # petites tables : toutes ensemble
        a = q @ k.transpose(0, 2, 1)
        a -= a.max(-1, keepdims=True)
        np.exp(a, out=a)
        a /= a.sum(-1, keepdims=True)
        return a @ v
    for j in range(many):
        kt = k[j].T
        for i in range(0, n, 250):
            a = q[j, i:i + 250] @ kt
            a -= a.max(1, keepdims=True)
            np.exp(a, out=a)
            a /= a.sum(1, keepdims=True)
            out[j, i:i + 250] = a @ v[j]
    return out


def _layer(x: np.ndarray, w: dict, t: str, turn: tuple) -> np.ndarray:
    """Attention puis couches denses. x : (lignes, instants, traits)."""
    b, n, d = x.shape
    h = d // 32
    z = _rms(x, w[t + "qn"]).reshape(-1, d)
    qkv = (z @ w[t + "q"]).reshape(b, n, 3, h, 32).transpose(2, 0, 3, 1, 4).reshape(3, b * h, n, 32)
    y = _attend(_spin(qkv[0], *turn), _spin(qkv[1], *turn), qkv[2]).reshape(b, h, n, 32).transpose(0, 2, 1, 3)
    gate = 1 / (1 + np.exp(-(z @ w[t + "g"] + w[t + "gb"])))
    y = (y * gate.reshape(b, n, h, 1)).reshape(-1, d)
    x = x + (y @ w[t + "o"]).reshape(b, n, d)
    z = _rms(x, w[t + "fn"]).reshape(-1, d)
    y = np.empty_like(z)
    for i in range(0, len(z), 1024):
        u = z[i:i + 1024] @ w[t + "u"]
        u += w[t + "ub"]
        y[i:i + 1024] = _gelu(u) @ w[t + "d"] + w[t + "db"]
    return x + y.reshape(b, n, d)


def _conv(x: np.ndarray, w: np.ndarray, b: np.ndarray) -> np.ndarray:
    """x : (hauteurs, instants, traits). Le filtre avance de sa propre taille en hauteur et d'un instant en temps."""
    k, (f, n, c) = w.shape[2], x.shape
    p = np.pad(x, ((0, 0), (1, 1), (0, 0)))
    m = w.transpose(2, 3, 1, 0)                             # (hauteur, temps, entrée, sortie)
    out = np.zeros((f // k, n, w.shape[0]), np.float32)
    for i in range(k):
        for j in range(3):
            out += (p[i::k, j:j + n].reshape(-1, c) @ m[i, j]).reshape(out.shape)
    out += b
    return _gelu(out)


def activity(S: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(temps, premier temps) : une valeur par instant, positive là où le réseau entend un temps."""
    w = _load()
    n = len(S)
    x = _conv((S * w["in_a"] + w["in_b"]).T[:, :, None].astype(np.float32), w["c0"], w["cb0"])
    tt = _turn(n)
    for k in range(3):
        tf = _turn(len(x))
        x = _layer(x.transpose(1, 0, 2), w, f"f{k}", tf).transpose(1, 0, 2)
        x = _conv(_layer(x, w, f"t{k}", tt), w[f"c{k + 1}"], w[f"cb{k + 1}"])
    x = (x.transpose(1, 2, 0).reshape(n, -1) @ w["lin"] + w["linb"])[None]
    for k in range(6):
        x = _layer(x, w, f"m{k}", tt)
    y = _rms(x[0], w["on"]) @ w["head"] + w["headb"]
    return y[:, 0] + y[:, 1], y[:, 1]


# ======================================================================================
# L'avis du réseau sur une grille
# ======================================================================================
def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-x))


def _spots(cues: list[dict], length: float) -> list[float]:
    """Où écouter : à l'arrivée des drops (c'est là que le premier temps s'entend le mieux), puis ailleurs."""
    s = LONG / FPS
    at = [float(c["pos"]) - 4 for c in cues if c.get("kind") == "drop"] + [length * f for f in (0.45, 0.65, 0.25)]
    out: list[float] = []
    for a in at:
        a = max(0.0, min(a, length - s))
        if all(abs(a - b) > s * 0.6 for b in out):
            out.append(a)
    return out[:3]


def judge(y: np.ndarray, sr: int, t0: float, period: float, cues: list[dict], stop=lambda: False) -> dict | None:
    """Que pense le réseau de cette grille (`t0` : premier temps d'une mesure) ? None s'il a été arrêté.
    {"shift": fraction de temps à ajouter (0, ¼, ½ ou ¾), "beat": temps entiers à ajouter, "sure": bool}"""
    n, X, W, D = 0.0, [], [], []                             # temps entendus (en temps de la grille), leur force, et « est-ce un premier temps ? »
    out = {"shift": 0.0, "beat": 0, "sure": False}
    for a in _spots(cues, len(y) / sr):
        if stop():
            return None
        got = _heard(y, sr, a)
        if got is None:
            continue
        X.append((got[0] - t0) / period)
        W.append(got[1])
        D.append(got[2])
        n += LONG / FPS / period
        out = _verdict(np.concatenate(X), np.concatenate(W), np.concatenate(D), n)
        if out.pop("clear"):                                 # aucun doute : inutile d'écouter plus
            break
    out.pop("clear", None)
    return out


def find(y: np.ndarray, sr: int, stop=lambda: False) -> dict | None:
    """Tempo d'un morceau sans grosse caisse nette (folk, jazz, piano, live). None s'il a été arrêté.
    {"bpm": 0 si rien de régulier, "first": premier temps d'une mesure (s), ou None si le tempo flotte ou si ce n'est pas à 4 temps}"""
    T, D, gaps = [], [], []
    for a in _spots([], len(y) / sr):
        if stop():
            return None
        got = _heard(y, sr, a)
        if got is not None:
            T.append(got[0])
            D.append(got[2])
            gaps.append(np.diff(got[0]))
    out = {"bpm": 0.0, "first": None}
    if not T:
        return out
    gaps = np.concatenate(gaps)
    gaps = gaps[(gaps > 0.24) & (gaps < 1.5)]
    if len(gaps) < 12 or np.quantile(gaps, 0.8) / np.quantile(gaps, 0.2) > 1.15:
        return out
    mid = float(np.median(gaps))
    mid = float(gaps[np.abs(gaps / mid - 1) < 0.08].mean())
    out["bpm"] = round(60 / mid, 1)
    t, d = np.concatenate(T), np.concatenate(D)              # un seul tempo d'un bout à l'autre ? (batterie jouée : souvent non)
    ps = mid * (1 + np.arange(-0.015, 0.0151, 0.0002))
    z = np.exp(2j * np.pi * t[None, :] / ps[:, None]).mean(axis=1)
    i = int(np.argmax(np.abs(z)))
    if abs(z[i]) < 0.8:
        return out
    p = float(ps[i])
    first = float(np.angle(z[i]) / (2 * np.pi)) * p
    k = np.round((t - first) / p).astype(int)
    one = np.array([float(d[k % 4 == j].mean()) if np.any(k % 4 == j) else 0.0 for j in range(4)])
    three = np.array([float(d[k % 3 == j].mean()) if np.any(k % 3 == j) else 0.0 for j in range(3)])
    e = np.sort(one)
    if e[-1] >= 0.5 and e[-1] - e[-2] >= 0.25 and three.max() < e[-1]:
        first += int(np.argmax(one)) * p
        out.update(bpm=round(60 / p, 2), first=first % (4 * p))
    return out


LATE = 0.015                 # le réseau place les temps ~15 ms après l'attaque


def _heard(y: np.ndarray, sr: int, a: float) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """Les 20 s qui commencent à `a` : (instants des temps, leur force, chances d'être un premier temps)."""
    seg = np.asarray(y[int(a * sr):int((a + LONG / FPS) * sr)], np.float32)
    if sr != SR:
        m = int(len(seg) * SR / sr)
        seg = np.interp(np.arange(m) * (sr / SR), np.arange(len(seg)), seg).astype(np.float32)
    top = float(np.abs(seg).max()) if len(seg) else 0.0
    if top < 1e-3 or len(seg) < SR * 5:
        return None
    b, d = activity(picture(seg / top)[:LONG])
    at, when = _peaks(b)
    if len(at) < 4:
        return None
    q = _sigmoid(d)
    return a + when - LATE, _sigmoid(b[at]), np.max([q[np.clip(at + i, 0, len(q) - 1)] for i in (-1, 0, 1)], 0)


def _peaks(b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(images des temps entendus, leurs instants précis en s)."""
    top = np.array([b[max(0, i - 3):i + 4].max() for i in range(len(b))])
    at = np.flatnonzero((b >= top) & (b > 0))
    at = at[np.concatenate([[True], np.diff(at) > 1])] if len(at) else at
    at = at[(at > 0) & (at < len(b) - 1)]
    l, c, r = b[at - 1], b[at], b[at + 1]
    bend = np.minimum(l - 2 * c + r, -1e-6)
    return at, (at + np.clip(0.5 * (l - r) / bend, -0.5, 0.5)) / FPS


def _verdict(x: np.ndarray, w: np.ndarray, d: np.ndarray, n: float) -> dict:
    """Décalage de la grille d'après les temps entendus. On ne bouge que si l'écart est franc."""
    z = np.sum(w * np.exp(2j * np.pi * x)) / np.sum(w)
    off, same = float(np.angle(z) / (2 * np.pi)), float(abs(z))
    shift = round(off * 4) / 4 if same >= 0.6 and abs(off) > 0.17 and len(x) > 0.4 * n else 0.0
    k = np.round(x - (off if same >= 0.6 else 0)).astype(int) % 4
    one = np.array([float(d[k == j].mean()) if np.any(k == j) else 0.0 for j in range(4)])
    j, e = int(np.argmax(one)), np.sort(one)
    if j and not (one[j] >= 0.55 and one[j] - one[0] >= 0.3):
        j = 0
    if shift < 0:                                            # un quart de temps plus tôt = trois quarts plus tard, un temps avant
        shift, j = shift + 1, (j - 1) % 4
    return {"shift": shift, "beat": j, "sure": bool(same >= 0.7 and e[-1] >= 0.55), "clear": same >= 0.9 and e[-1] >= 0.85 and e[-2] <= 0.2}
