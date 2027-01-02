"""Écrire un son fabriqué ici (réparé, allongé) dans un vrai fichier : au format du morceau d'origine, avec ses infos et sa pochette."""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

from . import files, media, tags
from .model import Track

LOSSLESS = {".flac": "FLAC", ".wav": "WAV", ".aif": "AIFF", ".aiff": "AIFF"}


class Stopped(Exception):
    pass


def suffix_for(src: Path) -> str:
    """Le même format que l'original ; un M4A ou un OGG devient un MP3, lisible partout."""
    x = Path(src).suffix.lower()
    return x if x in LOSSLESS or x == ".mp3" else ".mp3"


def possible(src: Path) -> str:
    """"" si on sait écrire dans ce format, sinon la raison."""
    return "" if suffix_for(src) != ".mp3" or media.available() else media.why_unavailable()


def _deep(src: Path) -> bool:
    """Un fichier en 24 bits reste en 24 bits."""
    import soundfile as sf
    try:
        return "16" not in sf.info(str(src)).subtype and "8" not in sf.info(str(src)).subtype
    except Exception:                                                        # noqa: BLE001
        return False


def write(y: np.ndarray, sr: int, tmp: Path, t: Track, src: Path, bitrate: int = 320, stop: threading.Event | None = None) -> None:
    """`y` : (instants, 2), en 16 bits ou entre -1 et 1. `tmp` : le fichier à remplir, qui a déjà la bonne fin de nom ; `src` : l'original,
    pour sa pochette. Vérifié avant d'être rendu ; s'il y a un souci, rien ne reste."""
    import soundfile as sf
    tmp, kind = Path(tmp), LOSSLESS.get(Path(tmp).suffix.lower())
    if y.dtype != np.int16:
        y = np.clip(y, -1, 1)
    tmp.unlink(missing_ok=True)
    raw = tmp if kind else tmp.with_name(tmp.stem + ".son.wav")
    try:
        sf.write(str(raw), y, sr, format=kind or "WAV", subtype="PCM_24" if y.dtype != np.int16 and (not kind or _deep(src)) else "PCM_16")
        if stop is not None and stop.is_set():
            raise Stopped
        if not kind:
            try:
                media.convert_to_mp3(raw, tmp, bitrate, cancel=stop, best=True)
            except RuntimeError as e:
                if stop is not None and stop.is_set():
                    raise Stopped from e
                raise
        tags.write_track(tmp, t, tags.get_embedded_cover(src), replace_cover=True)
        want = len(y) / sr
        long = sf.info(str(tmp)).duration
        if abs(long - want) > max(0.5, want * 0.01):
            raise RuntimeError(f"le fichier dure {long:.0f} s au lieu de {want:.0f} s")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    finally:
        if raw != tmp:
            files.drop(raw)
