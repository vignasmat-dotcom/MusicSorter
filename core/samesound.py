"""« Même son » : reconnaît deux fichiers du même enregistrement, même avec un autre nom, un autre
format, un autre débit ou un silence au début. On compare l'allure du morceau (basses, médiums,
aigus) sur 128 tranches : deux copies se ressemblent à plus de 99 %, deux morceaux différents
à moins de 70 %."""
from __future__ import annotations

import base64
import struct
from functools import lru_cache

import numpy as np

SLICES = 128
SAME = 0.975                         # ressemblance minimale
CLOSE = 1.6                          # écart de durée maximal (s), sans compter les silences


def sign(raw: bytes) -> str:
    """Signature d'une forme d'onde « MSW1 » : durée utile et 3 × 128 valeurs, en texte (≈ 520 caractères)."""
    cols, hop, _t0 = struct.unpack("<Iff", raw[4:16]) if len(raw or b"") >= 16 else (0, 0.0, 0.0)
    if cols < SLICES * 2:
        return ""
    a = np.frombuffer(raw, np.uint8, offset=16).reshape(3, cols).astype(np.float32)
    level = a.sum(0)
    on = np.flatnonzero(level > 0.12 * np.percentile(level, 95))
    if len(on) < SLICES * 2:
        return ""
    a = a[:, on[0]:on[-1] + 1]
    n = a.shape[1]
    edges = np.linspace(0, n, SLICES + 1).astype(int)
    total = np.concatenate([np.zeros((3, 1), np.float32), np.cumsum(a, 1, dtype=np.float64).astype(np.float32)], 1)
    m = (total[:, edges[1:]] - total[:, edges[:-1]]) / (edges[1:] - edges[:-1])
    m -= m.mean(1, keepdims=True)
    m /= np.abs(m).max(1, keepdims=True) + 1e-6
    q = np.round(m * 127).astype(np.int8)
    return f"{n * hop:.2f}:{base64.b85encode(q.tobytes()).decode()}"


@lru_cache(maxsize=60000)
def _vector(sig: str) -> tuple[float, np.ndarray] | None:
    try:
        d, data = sig.split(":", 1)
        m = np.frombuffer(base64.b85decode(data), np.int8).reshape(3, SLICES).astype(np.float32)
    except (ValueError, AttributeError):
        return None
    m = m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-6)
    return float(d), (m / np.sqrt(3)).ravel()


def likeness(a: str, b: str) -> float:
    """Ressemblance de deux signatures (0 si les durées ne correspondent pas)."""
    x, y = _vector(a), _vector(b)
    if not x or not y or abs(x[0] - y[0]) > CLOSE:
        return 0.0
    return float(x[1] @ y[1])


class Index:
    """Cherche vite les copies d'un son parmi des milliers."""

    def __init__(self, items: list[tuple[str, object]]):
        got = sorted(((v[0], i, v[1]) for i, (s, _o) in enumerate(items) if (v := _vector(s))), key=lambda x: x[:2])
        self.dur = np.array([g[0] for g in got])
        self.obj = [items[g[1]][1] for g in got]
        self.mat = np.array([g[2] for g in got]) if got else np.zeros((0, 3 * SLICES), np.float32)

    def find(self, sig: str) -> list[tuple[float, object]]:
        v = _vector(sig)
        if not v or not len(self.dur):
            return []
        a, b = np.searchsorted(self.dur, [v[0] - CLOSE, v[0] + CLOSE], side="left")
        if a >= b:
            return []
        c = self.mat[a:b] @ v[1]
        return sorted(((float(c[k]), self.obj[a + k]) for k in np.flatnonzero(c >= SAME)), key=lambda x: -x[0])


def clusters(items: list[tuple[str, object]]) -> list[list]:
    """Groupes d'objets au même son (au moins deux par groupe)."""
    idx = Index(items)
    seen, out = set(), []
    for s, o in items:
        if not s or id(o) in seen:
            continue
        g = [x for _c, x in idx.find(s) if id(x) not in seen]
        if len(g) > 1:
            seen |= {id(x) for x in g}
            out.append(g)
    return out
