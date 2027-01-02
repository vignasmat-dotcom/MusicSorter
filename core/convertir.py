"""Convertir en lot : FLAC, WAV et AIFF en MP3, avec leurs infos, leur pochette et leurs repères. Un original n'est jamais effacé :
ou bien le MP3 part dans un dossier à part, ou bien il prend sa place et l'original attend dans « _Archives »."""
from __future__ import annotations

import copy
import os
import shutil
import threading
from pathlib import Path

from . import files, media, memo, mp3, tags, waves
from .config import ARCHIVES_DIR, STEMS_DIR
from .library import Journal, Library
from .model import Track

HEAVY = {".flac", ".wav", ".aif", ".aiff"}


class Stopped(Exception):
    pass


class Busy(RuntimeError):
    """Le fichier est ouvert ailleurs : Windows ne le déplace pas."""


def heavy(t: Track) -> bool:
    """Un fichier sans perte, qui prend cinq fois la place d'un MP3."""
    return not t.is_video and (Path(t.path).suffix.lower() in HEAVY or t.lossless)


def size_of(p) -> int:
    try:
        return os.stat(p).st_size
    except OSError:
        return 0


def weigh(tracks: list[Track], bitrate: int) -> dict:
    """Combien de fichiers, la place qu'ils prennent, et celle que prendront les MP3."""
    now = sum(t.size or size_of(t.path) for t in tracks)
    return {"n": len(tracks), "now": now, "then": int(sum((t.duration or 0) * bitrate * 125 + 150_000 for t in tracks))}


def in_folder(folder: Path, limit: int = 5000) -> list[Path]:
    out = []
    for p, _e in files.walk(folder, True, lambda d: os.path.basename(d) in (STEMS_DIR, ARCHIVES_DIR)):
        p = Path(p)
        if p.suffix.lower() in HEAVY and not p.name.startswith(("._", files.TEMP)):
            out.append(p)
            if len(out) >= limit:
                break
    return sorted(out)


def encode(src: Path, tmp: Path, t: Track, bitrate: int, stop: threading.Event | None = None) -> None:
    """Le MP3 complet, prêt à être nommé : le son, les infos, la pochette. Vérifié avant d'être rendu."""
    tmp.unlink(missing_ok=True)
    try:
        media.convert_to_mp3(src, tmp, bitrate, cancel=stop, best=True)
        tags.write_track(tmp, t, tags.get_embedded_cover(src), replace_cover=True)
        long, want = media.probe(tmp).get("duration") or 0, t.duration or media.probe(src).get("duration") or 0
        if want and abs(long - want) > max(0.5, want * 0.01):
            raise RuntimeError(f"le MP3 dure {long:.0f} s au lieu de {want:.0f} s")
    except RuntimeError as e:
        tmp.unlink(missing_ok=True)
        if stop is not None and stop.is_set():
            raise Stopped from e
        raise
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def free(p: Path, taken: set | None = None) -> Path:
    """Un nom libre, réservé dans `taken` : plusieurs conversions tournent en même temps."""
    k, q = 2, p
    while q.exists() or taken and os.path.normcase(str(q)) in taken:
        q, k = p.with_name(f"{p.stem} ({k}){p.suffix}"), k + 1
    if taken is not None:
        taken.add(os.path.normcase(str(q)))
    return q


def beside(src: Path, out: Path, t: Track, bitrate: int, taken: set, lock, stop=None) -> Path | None:
    """Une copie en MP3, ailleurs. None : elle y est déjà (on reprend là où on s'était arrêté)."""
    dst = out.with_suffix(".mp3")
    with lock:
        made = os.path.normcase(str(dst)) not in taken and dst.exists()
    if made and t.duration and abs((media.probe(dst).get("duration") or 0) - t.duration) < 1:
        return None
    with lock:
        dst = free(dst, taken)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = files.temp_of(dst)
    encode(src, tmp, t, bitrate, stop)
    files.settle(tmp, dst)
    return dst


def verdict(q: dict | None, bitrate: int) -> dict | None:
    """L'avis sur la qualité suit (mêmes règles que quality.py) : un vrai FLAC donne un bon MP3, un faux reste un faux."""
    from .quality import BROKEN, FAKE, GOOD, LOW, OK_
    if not q or not q.get("verdict"):
        return q
    real = int(q.get("kbps") or 0)
    if q["verdict"] == BROKEN:
        v = BROKEN
    elif real and real <= 192 and bitrate >= 1.45 * real:
        v = FAKE
    elif real and real <= 128 or bitrate < 150:
        v = LOW
    else:
        v = OK_ if real and real < 256 or bitrate < 230 else GOOD
    return {**q, "verdict": v}


def shift(times: list[dict], by: float, names=("Inizio", "Start", "End")) -> list[dict]:
    """Les temps venus de rekordbox : sur un MP3, il compte un peu plus de silence au début."""
    return [{k: f"{float(v) + by:.3f}" if k in names and v not in ("", None) else v for k, v in m.items()} for m in times or []]


def swap(t: Track, lib: Library, journal: Journal, tmp: Path, dst: Path, lock, hands_off, dress) -> tuple[Track, dict, bytes | None]:
    """Le fichier prêt `tmp` devient `dst` et prend la place du morceau ; l'original part dans « _Archives ». `dress(new)` : ce qui change
    dans sa fiche. Rend (le morceau tel qu'il est maintenant, ce qu'on savait du son d'avant, son onde)."""
    src = Path(t.path)
    with lock:
        was = lib.row(src)
        key = memo.audio_key(src)
        known, wave = memo.get(key), waves.load(key)
        aside = free(lib.root / ARCHIVES_DIR / lib.rel(src))
        try:
            hands_off([t])
            aside.parent.mkdir(parents=True, exist_ok=True)
            if not files.rename(src, aside):               # (« _Archives » est sur un autre disque)
                shutil.move(str(src), str(aside))
        except OSError as e:
            tmp.unlink(missing_ok=True)
            if isinstance(e, PermissionError):
                raise Busy("le fichier est ouvert ailleurs : ferme-le et réessaie") from e
            raise
        journal.record("move", src, aside)
        lib.move_entry(src, aside)
        files.settle(tmp, dst)
        journal.record("create", src, dst)
        new = copy.copy(t)
        st = dst.stat()
        new.path, new.size, new.mtime = dst, st.st_size, st.st_mtime
        dress(new)
        late = mp3.to_rekordbox(dst) - mp3.to_rekordbox(aside)
        if late and t.rb and (t.rb.get("marks") or t.rb.get("tempo")):
            new.rb = {**t.rb, "marks": shift(t.rb.get("marks"), late), "tempo": shift(t.rb.get("tempo"), late)}
        lib.upsert(new, dst, was=was)
        return new, known, wave


def in_place(t: Track, lib: Library, journal: Journal, bitrate: int, taken: set, lock, hands_off, stop=None) -> Track:
    """Le MP3 prend la place de l'original, qui part dans « _Archives ». Rend le morceau tel qu'il est maintenant."""
    src = Path(t.path)
    with lock:
        dst = free(src.with_suffix(".mp3"), taken)
    tmp = files.temp_of(dst)
    encode(src, tmp, t, bitrate, stop)

    def dress(new: Track) -> None:
        new.codec, new.bitrate, new.lossless, new.sample_rate, new.quality_info = "mp3", bitrate, False, 44100, verdict(t.quality_info, bitrate)
    new, known, wave = swap(t, lib, journal, tmp, dst, lock, hands_off, dress)
    k = memo.audio_key(dst)
    if known and k:                                        # le son est le même : rien à réécouter
        memo.put(k, **{n: v for n, v in {**known, "quality": verdict(known.get("quality"), bitrate)}.items() if n != "v"})
    if wave and k:
        waves.save(k, wave)
    return new
