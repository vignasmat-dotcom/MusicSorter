"""Forme d'onde en trois couleurs (basses, médiums, aigus), comme sur les platines CDJ. Calculée
pendant l'analyse avec les spectres déjà prêts, gardée en cache et envoyée telle quelle à
l'interface : elle s'affiche instantanément."""
from __future__ import annotations

import hashlib
import struct
import zlib
from pathlib import Path

import numpy as np

from .config import data_dir

MAGIC = b"MSW1"
CACHE_MAX = 6000


def _dir() -> Path:
    d = data_dir() / "ondes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def key(t) -> str:
    """Même son = même forme d'onde, quels que soient le nom et les tags."""
    from . import memo
    k = memo.audio_key(t.path)
    return k or hashlib.sha1(str(t.path).encode("utf-8")).hexdigest()[:22]


def from_features(f) -> bytes:
    """Une colonne toutes les ~12 ms : hauteur des basses, médiums et aigus (0-255)."""
    lo = np.sqrt(f.bands[:, 0])
    mid = np.sqrt(f.bands[:, 1] + f.bands[:, 2])
    hi = np.sqrt(f.bands[:, 3] + f.high)

    def q(a, share):
        top = float(np.percentile(a, 99.6)) or 1.0
        return (np.clip(a / top, 0, 1) ** 0.85 * share * 255).astype(np.uint8)
    data = np.concatenate([q(lo, 1.0), q(mid, 0.74), q(hi, 0.46)]).tobytes()
    hop = 256 / f.sr
    return MAGIC + struct.pack("<Iff", len(lo), hop, 512 / f.sr) + data


def from_audio(y: np.ndarray, sr: int) -> bytes:
    from .analysis import TARGET_SR, features, resample
    if sr != TARGET_SR:
        y, sr = resample(y, sr, TARGET_SR), TARGET_SR
    return from_features(features(y, sr))


def save(k: str, raw: bytes) -> None:
    try:
        (_dir() / f"{k}.w3").write_bytes(zlib.compress(raw, 5))
    except OSError:
        pass


def exists(k: str) -> bool:
    return bool(k) and (_dir() / f"{k}.w3").exists()


def load(k: str) -> bytes | None:
    try:
        raw = zlib.decompress((_dir() / f"{k}.w3").read_bytes())
        return raw if raw[:4] == MAGIC else None
    except (OSError, zlib.error):
        return None


def get(t) -> bytes:
    """Forme d'onde d'un morceau : du cache, sinon calculée (et gardée)."""
    k = key(t)
    raw = load(k)
    if raw is None:
        from .analysis import decode_full, features
        raw = from_features(features(*decode_full(Path(t.path))))
        save(k, raw)
    return raw


def reduce(raw: bytes, n: int) -> bytes:
    """Version miniature (n colonnes) pour les lignes de la liste."""
    cols, hop, t0 = struct.unpack("<Iff", raw[4:16])
    a = np.frombuffer(raw, np.uint8, offset=16).reshape(3, cols)
    n = max(8, min(int(n), cols))
    k = cols // n
    b = a[:, :n * k].reshape(3, n, k).astype(np.float32)
    top = np.sort(b, axis=2)[:, :, -max(1, k // 5):].mean(axis=2)            # le haut de la vague, sans les pointes isolées
    return MAGIC + struct.pack("<Iff", n, hop * k, t0) + top.astype(np.uint8).tobytes()


def prune() -> int:
    """Garde le cache raisonnable et retire l'ancien format."""
    n = 0
    try:
        for kind in ("*.w3", "*.pts"):                 # les ondes, et les empreintes sonores (4 à 10 Ko chacune)
            files = sorted(_dir().glob(kind), key=lambda f: f.stat().st_mtime)
            for f in files[:max(0, len(files) - CACHE_MAX)]:
                f.unlink(missing_ok=True)
                n += 1
        old = data_dir() / "formes_d_onde"
        if old.is_dir():
            for f in old.glob("*.npz"):
                f.unlink(missing_ok=True)
                n += 1
            old.rmdir()
    except OSError:
        pass
    return n
