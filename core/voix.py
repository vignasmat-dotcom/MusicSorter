"""La voix : à quels moments ça chante (ou ça parle, ou ça rappe) dans un morceau.

Le réseau de l'oreille (oreille.py) écoute tout le morceau, quart de seconde par quart de seconde ;
un petit filtre entraîné pour ça (voix.npz) dit s'il y entend une voix. Les hésitations d'un instant
sont lissées, et il reste des passages : [[début, fin], …] en secondes.

Mesuré sur 37 morceaux jamais entendus pendant l'entraînement : juste 90 % du temps. Un synthé qui
imite une voix peut encore le tromper."""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

from . import oreille

FILE = Path(__file__).with_name("voix.npz")
VERSION = 1                                  # à augmenter quand l'écoute change
FRAME, IMAGE = 0.256, 2.048                  # secondes : un instant, une image (8 instants)
KINDS = ("Instrumental", "Un peu de voix", "Chanté")

_lock = threading.Lock()
_head: tuple | None = None


def available() -> bool:
    return FILE.exists() and oreille.available()


def _weights() -> tuple[np.ndarray, float]:
    global _head
    with _lock:
        if _head is None:
            with np.load(FILE) as z:
                _head = z["w"].astype(np.float32), float(z["b"])
        return _head


def _features(F: np.ndarray) -> np.ndarray:
    """Chaque instant (6 hauteurs x 80 traits), et ce qui l'entoure pendant 2 secondes."""
    n = len(F)
    around = np.concatenate([F.mean((1, 2)), F.std((1, 2)), F.mean(1).reshape(n, -1)], 1)
    return np.concatenate([F.reshape(n, 8, -1), np.repeat(around[:, None], 8, 1)], 2)


def curve(y: np.ndarray, sr: int, stop=None) -> np.ndarray:
    """Pour chaque instant de 0,256 s : positif = une voix, négatif = pas de voix."""
    w, b = _weights()
    net, span = oreille._net(), oreille._span(sr)
    count = max(1, int(np.ceil((len(y) / sr - FRAME) / IMAGE)))
    starts = np.arange(count) * IMAGE * sr
    y = np.pad(np.asarray(y, np.float32), (0, max(0, int(starts[-1]) + span + 2 - len(y))))
    out = []
    with np.errstate(over="ignore", under="ignore"):
        for i in range(0, count, 4):
            if stop is not None and stop():
                break
            out.append((_features(net.halfway(oreille.images_at(y, sr, starts[i:i + 4]))) @ w + b).ravel())
    return np.concatenate(out) if out else np.zeros(0, np.float32)


def _smooth(x: np.ndarray, cost: float = 2.0) -> np.ndarray:
    """Chemin le plus probable entre « voix » et « pas de voix » : changer d'avis a un coût."""
    no, yes = 0.0, -cost
    back = np.zeros((len(x), 2), np.int8)
    for t, v in enumerate(x.tolist()):
        a, back[t, 0] = (no, 0) if no >= yes - cost else (yes - cost, 1)
        c, back[t, 1] = (yes, 1) if yes >= no - cost else (no - cost, 0)
        no, yes = a - v / 2, c + v / 2
    s, out = int(yes > no), np.zeros(len(x), np.int8)
    for t in range(len(x) - 1, -1, -1):
        out[t] = s
        s = back[t, s]
    return out


def passages(x: np.ndarray, duration: float = 0.0) -> list[list[float]]:
    """La courbe -> [[début, fin], …] : une respiration ne coupe pas un passage, un bruit bref n'en fait pas un."""
    if not len(x):
        return []
    edge = np.diff(np.concatenate([[0], _smooth(x * 0.7), [0]]))
    out: list[list[float]] = []
    for a, b in zip(np.nonzero(edge == 1)[0] * FRAME, np.nonzero(edge == -1)[0] * FRAME):
        if out and a - out[-1][1] < 1.0:
            out[-1][1] = b
        else:
            out.append([a, b])
    end = duration or len(x) * FRAME
    return [[round(float(a), 1), round(float(min(b, end)), 1)] for a, b in out if b - a >= 0.75 and a < end]


def listen(y: np.ndarray, sr: int, stop=None) -> list[list[float]] | None:
    """Les passages chantés d'un morceau (mono), ou None si l'écoute a été arrêtée."""
    if len(y) < sr * 3 or not available():
        return []
    y = np.asarray(y, np.float32)
    x = curve(y, sr, stop)
    if stop is not None and stop():
        return None
    k = int(FRAME * sr)                                                 # pas de voix dans un silence
    n = min(len(x), len(y) // k)
    quiet = (y[:n * k].reshape(n, k) ** 2).mean(1) < 1e-6
    x[:n][quiet] = np.minimum(x[:n][quiet], -3.0)
    return passages(x, len(y) / sr)


# ======================================================================================
# Ce qu'on en dit
# ======================================================================================
def share(segments: list | None, duration: float) -> float:
    """Part du morceau où l'on entend une voix (0 à 1)."""
    return min(1.0, sum(b - a for a, b in segments or []) / duration) if duration else 0.0


def kind(segments: list | None, duration: float, version: str = "") -> str:
    """« Instrumental », « Un peu de voix » ou « Chanté » ; vide si le morceau n'a pas été écouté."""
    if version in ("Acapella", "Instrumental"):
        return "Chanté" if version == "Acapella" else "Instrumental"
    if segments is None or not duration:
        return ""
    p = share(segments, duration)
    return KINDS[0] if p < 0.08 else KINDS[1] if p < 0.30 else KINDS[2]


def heard(text: str | None) -> bool:
    """Déjà écouté (ou impossible à écouter) ?"""
    return text == "-" or str(text or "").startswith(f"{VERSION}:")


def of_track(t) -> str:
    from . import versions
    return kind(unpack(t.voice), float(t.duration or 0), versions.of_track(t))


def of_row(r: dict) -> str:
    """La même chose pour une ligne de la bibliothèque."""
    from . import versions
    if "voice_kind" in r:
        return r["voice_kind"]
    return kind(unpack(r.get("voice")), float(r.get("duration") or 0),
                r.get("version") or versions.detect(r.get("title") or "", r.get("mix") or ""))


def pack(segments: list | None) -> str:
    """Pour la base : « 1:12.3-45.1;60-72.5 » (version, puis passages) ; « 1: » = écouté, sans voix."""
    return "" if segments is None else f"{VERSION}:" + ";".join(f"{a:g}-{b:g}" for a, b in segments)


def unpack(text: str | None) -> list[list[float]] | None:
    v, _, rest = str(text or "").partition(":")
    if v != str(VERSION):
        return None
    try:
        return [[float(a), float(b)] for a, b in (x.split("-") for x in rest.split(";") if x)]
    except ValueError:
        return None


def overlap(a: list, b: list) -> float:
    """Secondes où deux listes de passages chantent en même temps."""
    tot, i, j = 0.0, 0, 0
    while i < len(a) and j < len(b):
        tot += max(0.0, min(a[i][1], b[j][1]) - max(a[i][0], b[j][0]))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return tot
