"""L'oreille : reconnaît le style d'un morceau rien qu'en l'écoutant.

1. Un réseau de neurones entraîné sur 3,3 millions de morceaux classés par style sur Discogs
   transforme le son en « portrait » (192 nombres) et en styles probables.
2. Tes morceaux déjà rangés servent d'exemples : un inconnu est comparé à ceux-là. L'oreille apprend
   donc TON classement (big room, rawstyle, afro house…), et sait dire à quel point elle est sûre.
Tout se passe sur le PC, en numpy : rien à installer, rien n'est envoyé.

Réseau « Discogs-EffNet » © Music Technology Group, Universitat Pompeu Fabra, sous licence
CC BY-NC-SA 4.0 (pas d'usage commercial), poids réduits à 8 bits : voir oreille-LICENCE.txt.
"""
from __future__ import annotations

import base64
import threading
from pathlib import Path

import numpy as np

FILE = Path(__file__).with_name("oreille.npz")
EXCERPTS = 12                       # extraits de 2 s répartis dans le morceau
FEWER, IN_DROPS, WEIGHT = 8, 8, 0.6  # avec des drops : 8 partout et 8 dedans, là où le style s'entend le mieux (et leur poids dans l'avis)
DIM, TOP = 192, 24                  # taille du portrait, styles gardés avec lui
FRAMES, MELS = 128, 96              # une image de son : 128 instants x 96 hauteurs

# Étiquettes de Discogs à lire autrement (ou trop vagues pour ranger de la musique)
_READ = {"Electronic---Tribal": "Tribal House", "Electronic---Italodance": "Eurodance", "Electronic---Makina": "Hard Trance",
         "Electronic---Freestyle": "Nu Disco & Disco", "Electronic---New Beat": "EBM", "Hip Hop---Bass Music": "Breaks & UK Bass",
         "Rock---Hardcore": "Punk", "Hip Hop---RnB/Swing": "R&B", "Funk / Soul---Rhythm & Blues": "R&B", "Funk / Soul---Swingbeat": "R&B"}
_SKIP = {"Electronic---Electro", "Hip Hop---Electro", "Hip Hop---Miami Bass", "Electronic---Abstract", "Electronic---Experimental",
         "Electronic---Leftfield", "Electronic---Noise", "Electronic---Latin", "Rock---No Wave", "Rock---Experimental", "Rock---Noise",
         "Non-Music---Dialogue", "Non-Music---Story", "Non-Music---Poetry", "Non-Music---Interview", "Stage & Screen---Theme", "Electronic---Ghetto"}
_WIDE = {"House": 0.8, "Techno": 0.85}       # « House » tout court : un style plus précis presque aussi probable passe devant

_LOCK = threading.Lock()
_NET: "_Net | None" = None


def available() -> bool:
    return FILE.exists()


# ======================================================================================
# Le réseau (EfficientNet-B0), en numpy
# ======================================================================================
def _swish(x: np.ndarray) -> np.ndarray:
    t = np.negative(x)
    np.exp(t, out=t)
    t += 1
    x /= t
    return x


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-x))


def _dense(x: np.ndarray, w: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Convolution 1x1."""
    y = x.reshape(-1, x.shape[-1]) @ w
    y += b
    return y.reshape(*x.shape[:-1], -1)


def _depth(x: np.ndarray, w: np.ndarray, b: np.ndarray, step: int) -> np.ndarray:
    """Convolution en profondeur : chaque canal a son propre petit filtre."""
    B, H, W, C = x.shape
    k = w.shape[0]
    p = k // 2
    P = np.zeros((B, H + 2 * p, W + 2 * p, C), np.float32)
    P[:, p:p + H, p:p + W] = x
    a, c, d, e = P.strides
    V = np.lib.stride_tricks.as_strided(P, (k, k, B, (H - 1) // step + 1, (W - 1) // step + 1, C),
                                        (c, d, a, c * step, d * step, e), writeable=False)
    y = np.einsum("ijbhwc,ijc->bhwc", V, w)
    y += b
    return y


class _Net:
    def __init__(self):
        with np.load(FILE) as z:
            def layer(n: str) -> tuple[np.ndarray, np.ndarray]:
                return z[n].astype(np.float32) * z[n + "_s"].astype(np.float32), z[n + "_b"].astype(np.float32)
            self.stem = layer("stem")
            self.blocks = []
            for i, (grow, step, add) in enumerate(z["plan"].tolist()):
                self.blocks.append((layer(f"e{i}") if grow else None, layer(f"d{i}"), step, layer(f"a{i}"), layer(f"b{i}"),
                                    layer(f"p{i}"), bool(add)))
            self.head, self.fc = layer("head"), layer("fc")
            self.proj = z["proj"].astype(np.float32)
            self.labels = [str(x) for x in z["labels"]]

    def _first(self, X: np.ndarray) -> np.ndarray:
        n = len(X)
        P = np.zeros((n, FRAMES + 2, MELS + 2), np.float32)
        P[:, 1:-1, 1:-1] = X
        w, b = self.stem
        V = np.stack([P[:, i:i + FRAMES - 1:2, j:j + MELS - 1:2] for i in range(3) for j in range(3)], -1)
        return _swish((V.reshape(-1, 9) @ w.reshape(9, -1)).reshape(n, FRAMES // 2, MELS // 2, -1) + b)

    @staticmethod
    def _through(x: np.ndarray, blocks: list) -> np.ndarray:
        for grow, deep, step, a, z, out, add in blocks:
            y = _swish(_dense(x, *grow)) if grow else x
            y = _swish(_depth(y, *deep, step))
            m = _sigmoid(_swish(y.mean((1, 2)) @ a[0] + a[1]) @ z[0] + z[1])
            y *= m[:, None, None, :]
            y = _dense(y, *out)
            x = y + x if add else y
        return x

    def run(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(400 styles, empreinte de 1280 nombres) pour chaque image de son."""
        e = _swish(_dense(self._through(self._first(X), self.blocks), *self.head)).mean((1, 2))
        return _sigmoid(e @ self.fc[0] + self.fc[1]), e

    def halfway(self, X: np.ndarray) -> np.ndarray:
        """Ce que le réseau perçoit à mi-chemin : 8 instants x 6 hauteurs x 80 traits par image. C'est là
        qu'il distingue le mieux une voix d'un instrument (voir voix.py), et c'est plus rapide."""
        return self._through(self._first(X), self.blocks[:8])


def _net() -> _Net:
    global _NET
    with _LOCK:
        if _NET is None:
            _NET = _Net()
        return _NET


# ======================================================================================
# Le son vu par le réseau : 96 bandes « mel », une toutes les 16 ms
# ======================================================================================
_PLANS: dict[int, tuple] = {}


def _plan(sr: int) -> tuple:
    """Le réseau attend du 16 kHz ; on calcule la même image directement à la fréquence du morceau."""
    p = _PLANS.get(sr)
    if p is None:
        n = int(round(0.032 * sr))
        size = n
        while not _smooth(size):
            size += 1
        lin, log = 200 / 3, np.log(6.4) / 27

        def hz(m):
            return np.where(m < 15, m * lin, 1000 * np.exp((m - 15) * log))
        edges = hz(np.linspace(0, 15 + np.log(8.0) / log, MELS + 2))
        f = np.arange(size // 2 + 1) * sr / size
        lo, mid, hi = edges[:-2], edges[1:-1], edges[2:]
        B = np.maximum(0, np.minimum((f[:, None] - lo) / (mid - lo), (hi - f[:, None]) / (hi - mid))) * 2 / (hi - lo)
        B *= (512 / n) * (16000 / sr) * (sr / size) / 31.25                       # même énergie qu'à 16 kHz
        top = int(np.nonzero(B.any(1))[0][-1]) + 1
        win = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / n)
        p = _PLANS[sr] = (n, size, B[:top].astype(np.float32), win.astype(np.float32), 0.016 * sr)
    return p


def _smooth(n: int) -> bool:
    for p in (2, 3, 5):
        while n % p == 0:
            n //= p
    return n == 1


def _span(sr: int) -> int:
    """Nombre d'échantillons vus par une image."""
    n, _size, _bank, _win, hop = _plan(sr)
    return int((FRAMES - 1) * hop) + n + 1


def images_at(y: np.ndarray, sr: int, starts: np.ndarray) -> np.ndarray:
    """Une image de son par point de départ (en échantillons). `y` doit dépasser la dernière image."""
    n, size, bank, win, hop = _plan(sr)
    V = np.lib.stride_tricks.sliding_window_view(np.asarray(y, np.float32), n)
    at = np.minimum(np.round(np.asarray(starts, np.float64)[:, None] + np.arange(FRAMES) * hop).astype(np.int64), len(V) - 1)
    S = np.fft.rfft(V[at.ravel()] * win, size, axis=1)[:, :len(bank)]
    P = (S.real ** 2 + S.imag ** 2).astype(np.float32) @ bank
    return np.log10(1 + 10000 * P).reshape(len(starts), FRAMES, MELS)


def _images(y: np.ndarray, sr: int, count: int) -> np.ndarray:
    span = _span(sr)
    if len(y) < span:
        y = np.pad(y, (0, span - len(y)))
    room = len(y) - span
    k = max(1, min(count, 1 + room // max(1, span // 2)))
    return images_at(y, sr, np.linspace(0.07 * room, 0.93 * room, k) if k > 1 else np.array([room * 0.5]))


def _drop_images(y: np.ndarray, sr: int, cues: list[dict], count: int) -> np.ndarray:
    """Images prises dans les drops (d'après les repères). Tableau vide s'il n'y en a pas."""
    marks = sorted((float(c.get("pos") or 0), c.get("kind")) for c in cues if c.get("kind") not in ("grid", None))
    parts = [(a, b) for (a, k), b in zip(marks, [m[0] for m in marks[1:]] + [len(y) / sr]) if k == "drop" and b - a > 4]
    total, span = sum(b - a for a, b in parts), _span(sr)
    if not parts or len(y) < 2 * span:
        return np.zeros((0, FRAMES, MELS), np.float32)
    at = []
    for z in np.linspace(0, total, count + 2)[1:-1]:
        for a, b in parts:
            if z < b - a:
                at.append((a + z) * sr - span / 2)
                break
            z -= b - a
    return images_at(y, sr, np.clip(at, 0, len(y) - span))


def portrait(y: np.ndarray, sr: int, count: int = EXCERPTS, cues: list[dict] = ()) -> str:
    """Portrait d'un morceau (mono), en 350 caractères. Vide si le son est trop court ou muet.
    `cues` : ses repères, pour écouter aussi dans les drops (l'avis sur le style ; la partie qui se compare d'un morceau
    à l'autre reste prise partout)."""
    if len(y) < sr * 3 or not available() or float(np.abs(y[::97]).max()) < 1e-3:
        return ""
    net = _net()
    drops = _drop_images(y, sr, cues, IN_DROPS) if cues else ()
    X = _images(y, sr, min(count, FEWER) if len(drops) else count)
    n = len(X)
    if len(drops):
        X = np.concatenate([X, drops])
    with np.errstate(over="ignore", under="ignore"):
        got = [net.run(X[i:i + 2]) for i in range(0, len(X), 2)]
    acts = np.concatenate([a for a, _e in got])
    acts = acts[:n].mean(0) if len(X) == n else (1 - WEIGHT) * acts[:n].mean(0) + WEIGHT * acts[n:].mean(0)
    vec = np.concatenate([e for _a, e in got])[:n].mean(0) @ net.proj
    raw = np.round(vec / max(1e-9, float(np.abs(vec).max())) * 127).astype(np.int8).tobytes()
    best = np.argsort(-acts)[:TOP]
    raw += best.astype("<u2").tobytes() + np.round(acts[best] * 255).astype(np.uint8).tobytes()
    return "1" + base64.b64encode(raw).decode("ascii")


def _read(p: str) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """(portrait normé, numéros des styles, leurs probabilités)"""
    if not p or p[0] != "1":
        return None
    try:
        raw = base64.b64decode(p[1:])
        v = np.frombuffer(raw, np.int8, DIM).astype(np.float32)
        ids = np.frombuffer(raw, "<u2", TOP, DIM)
        val = np.frombuffer(raw, np.uint8, TOP, DIM + 2 * TOP).astype(np.float32) / 255
        return v / (float(np.linalg.norm(v)) or 1.0), ids, val
    except (ValueError, TypeError):
        return None


# ======================================================================================
# L'apprentissage : tes morceaux rangés servent d'exemples
# ======================================================================================
class Ear:
    """`examples` : [(portrait, style, bpm)] de morceaux dont le style est sûr."""
    MIN_STYLE, MAX_STYLE, MAX_ALL = 2, 140, 2400

    def __init__(self, mapper, examples: list[tuple[str, str, float]] = ()):
        self.mapper = mapper
        net = _net()
        self._direct = []                                            # étiquette Discogs -> style de MusicSorter
        for lb in net.labels:
            st = None if lb in _SKIP else mapper.canonical(_READ.get(lb) or lb.split("---")[1])
            self._direct.append(st if st and not mapper.is_generic(st) else None)
        by: dict[str, list] = {}
        for p, style, bpm in examples:
            r = _read(p) if style else None
            if r is not None:
                by.setdefault(style, []).append((r, float(bpm or 0)))
        by = {k: v for k, v in by.items() if len(v) >= self.MIN_STYLE}
        most = max(20, min(self.MAX_STYLE, self.MAX_ALL // max(1, len(by))))
        self.known = sorted(by)
        self.count = {k: len(v) for k, v in by.items()}
        self.styles = list(self.known) + sorted({s for s in self._direct if s} - set(self.known))
        self._at = {s: i for i, s in enumerate(self.styles)}
        self._ranges = [mapper.bpm_range(s) for s in self.styles]
        self._wide = np.array([_WIDE.get(s, 1.0) for s in self.styles], np.float32)
        self.sure, self.right, self.said = 0.42, 0.0, 0
        rows = []
        for k in self.known:
            v = by[k]
            if len(v) > most:
                v = [v[i] for i in np.linspace(0, len(v) - 1, most).astype(int)]
            rows += [(r, b, k) for r, b in v]
        self.n = len(rows)
        self._model = None
        if len(self.known) >= 2 and self.n >= 8:
            self._fit(rows)

    def _fit(self, rows: list) -> None:
        """Régression sur les portraits ; chaque exemple est aussi rejoué « comme s'il était
        inconnu », ce qui mesure honnêtement la fiabilité sur ta propre musique."""
        X = np.array([r[0][0] for r in rows], np.float64)
        Y = np.array([self._at[r[2]] for r in rows])
        n, k = len(X), len(self.known)
        mean = X.mean(0)
        Z = X - mean
        Z /= np.maximum(np.linalg.norm(Z, axis=1, keepdims=True), 1e-9)
        K = Z @ Z.T
        weight = np.sqrt(n / (k * np.bincount(Y, minlength=k)))[Y]
        T = np.eye(k)[Y] - 1 / k
        best = None
        for lam in (0.1, 0.3, 1.0, 3.0):
            G = np.linalg.inv(K + np.diag(lam / weight))
            al = G @ T
            loo = T - al / np.diag(G)[:, None]
            for beta in (2, 4, 6, 9, 14):
                P = np.exp(beta * (loo - loo.max(1, keepdims=True)))
                P /= P.sum(1, keepdims=True)
                ll = float(np.log(P[np.arange(n), Y] + 1e-9).mean())
                if best is None or ll > best[0]:
                    best = (ll, beta, al, P)
        _ll, beta, al, P = best
        self._model = (mean, Z.T @ al, beta)
        F = self._mix(P, [r[0] for r in rows], np.array([r[1] for r in rows]), Y)
        top = F.argmax(1)
        conf, ok = F[np.arange(n), top], top == Y
        if n >= 30:                                                  # à partir de quand elle a raison 3 fois sur 4
            for s in np.arange(0.34, 0.72, 0.02):
                said = conf >= s
                if said.sum() < 8 or ok[said].mean() >= 0.75:
                    break
            self.sure = round(float(s), 2)
        said = conf >= self.sure
        self.said, self.right = int(said.sum()), float(ok[said].mean()) if said.any() else 0.0

    def _mix(self, P: np.ndarray, heard: list, bpm: np.ndarray, own: np.ndarray | None = None) -> np.ndarray:
        """Tes exemples (P), ce que le réseau sait tout seul, et le tempo habituel de chaque style."""
        n, m = len(heard), len(self.styles)
        D = np.zeros((n, m), np.float32)
        for i, (_v, ids, val) in enumerate(heard):
            for a, x in zip(ids, val):
                st = self._direct[a] if a < len(self._direct) else None
                if st:
                    j = self._at[st]
                    D[i, j] = max(D[i, j], x)
        D = (D * self._wide) ** 1.6
        D /= D.sum(1, keepdims=True) + 0.15 ** 1.6
        L, lam = np.zeros((n, m), np.float32), np.zeros((n, m), np.float32)
        if P is not None:
            k = len(self.known)
            L[:, :k] = P
            c = np.repeat(np.array([[self.count[s] for s in self.known]], np.float32), n, 0)
            if own is not None:
                c[np.arange(n), own] -= 1
            lam[:, :k] = c / (c + 3)
        S = (lam * L + (1 - lam) * D) * self._tempo(bpm)
        return S / np.maximum(S.sum(1, keepdims=True), 1e-6)

    def _tempo(self, bpm: np.ndarray) -> np.ndarray:
        """1 si le tempo est habituel pour le style (même à moitié ou au double), 0,12 s'il en est loin."""
        F = np.full((len(bpm), len(self.styles)), 0.8, np.float32)
        b = np.where(bpm > 0, bpm, 1.0)[:, None] * np.array([1.0, 2.0, 0.5])
        for j, r in enumerate(self._ranges):
            if r:
                off = np.maximum(0, np.maximum(np.log2(r[0] / b), np.log2(b / r[1]))).min(1)
                F[:, j] = np.exp(-0.5 * (off / 0.06) ** 2) * 0.88 + 0.12
        F[bpm <= 0] = 1.0
        return F

    def guess(self, p: str, bpm: float = 0.0, top: int = 4) -> list[tuple[str, float]]:
        """Styles les plus probables, du plus au moins sûr : [(style, probabilité)]."""
        r = _read(p)
        if r is None:
            return []
        P = None
        if self._model:
            mean, W, beta = self._model
            v = r[0] - mean
            s = (v / max(1e-9, float(np.linalg.norm(v)))) @ W
            P = np.exp(beta * (s - s.max()))
            P = (P / P.sum())[None]
        F = self._mix(P, [r], np.array([float(bpm or 0)]))[0]
        return [(self.styles[i], round(float(F[i]), 3)) for i in np.argsort(-F)[:top] if F[i] >= 0.05]
