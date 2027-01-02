"""Lecture et écriture des tags (MP3, FLAC, OGG, Opus, M4A, WAV, AIFF) avec mutagen."""
from __future__ import annotations

import base64
import io
import json
import re
import zlib
from pathlib import Path

import mutagen
from mutagen.aiff import AIFF
from mutagen.flac import FLAC, Picture
from mutagen.id3 import (APIC, COMM, ID3, TALB, TBPM, TCOM, TCON, TDRC, TIT1, TIT2, TKEY, TPE1, TPE2,
                         TPE4, TPOS, TPUB, TRCK, TSRC, TXXX, POPM)
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE

from . import keys
from .model import Track
from .pubs import clean_text, cover_sig, wipe_of


class UnsupportedFile(Exception):
    pass


def _kind(audio) -> str | None:
    if isinstance(audio, (MP3, WAVE, AIFF)):
        return "id3"
    if isinstance(audio, FLAC):
        return "flac"
    if isinstance(audio, (OggVorbis, OggOpus)):
        return "vorbis"
    if isinstance(audio, MP4):
        return "mp4"
    return None


def open_audio(path: Path):
    try:
        audio = mutagen.File(str(path))
    except mutagen.MutagenError as e:
        raise UnsupportedFile(f"Fichier illisible : {e}") from e
    if audio is None or _kind(audio) is None:
        raise UnsupportedFile("Format non pris en charge")
    return audio


def _num_pair(v) -> tuple[int, int]:
    """« 3/12 » -> (3, 12) ; « 03 » -> (3, 0)."""
    if v is None:
        return 0, 0
    if isinstance(v, (tuple, list)) and v and isinstance(v[0], int):
        return int(v[0] or 0), int(v[1] or 0) if len(v) > 1 else 0
    m = re.match(r"\s*(\d+)\s*(?:/\s*(\d+))?", str(v))
    if not m:
        return 0, 0
    return int(m.group(1)), int(m.group(2) or 0)


def _year(v) -> str:
    m = re.search(r"(1[89]\d\d|20\d\d)", str(v or ""))
    return m.group(1) if m else ""


def _bpm(v) -> float:
    try:
        b = float(str(v).replace(",", ".").strip())
    except (TypeError, ValueError):
        return 0.0
    return b if 20 <= b <= 400 else 0.0


# ======================================================================================
# Lecture
# ======================================================================================
def read_track(path: Path) -> Track:
    path = Path(path)
    st = path.stat()
    audio = open_audio(path)
    kind = _kind(audio)
    t = Track(path=path, size=st.st_size, mtime=st.st_mtime)

    info = audio.info
    t.duration = float(getattr(info, "length", 0) or 0)
    t.sample_rate = int(getattr(info, "sample_rate", 0) or 0)
    br = int(getattr(info, "bitrate", 0) or 0)
    if not br and t.duration:
        br = int(st.st_size * 8 / t.duration)
    t.bitrate = br // 1000
    codec = str(getattr(info, "codec", "") or "")
    t.codec = codec or type(audio).__name__
    t.lossless = isinstance(audio, (FLAC, WAVE, AIFF)) or codec.lower() == "alac"

    v: dict = {}
    if kind == "id3":
        v = _read_id3(audio)
    elif kind in ("flac", "vorbis"):
        v = _read_vorbis(audio)
    elif kind == "mp4":
        v = _read_mp4(audio)

    t.title = v.get("title", "").strip()
    t.artist = v.get("artist", "").strip()
    t.albumartist = v.get("albumartist", "").strip()
    t.album = v.get("album", "").strip()
    t.genre_raw = v.get("genre", "").strip()
    t.year = _year(v.get("year"))
    t.tracknumber, t.tracktotal = _num_pair(v.get("track"))
    if v.get("tracktotal") and not t.tracktotal:
        t.tracktotal = _num_pair(v.get("tracktotal"))[0]
    t.discnumber, t.disctotal = _num_pair(v.get("disc"))
    if v.get("disctotal") and not t.disctotal:
        t.disctotal = _num_pair(v.get("disctotal"))[0]
    t.bpm = _bpm(v.get("bpm"))
    parsed = keys.parse(v.get("key", ""))
    t.key = keys.name(*parsed) if parsed else ""
    t.isrc = v.get("isrc", "").strip()
    t.label = v.get("label", "").strip()
    t.comment = v.get("comment", "").strip()
    t.remixer = v.get("remixer", "").strip()
    t.composer = v.get("composer", "").strip()
    t.grouping = v.get("grouping", "").strip()
    try:
        e = int(float(str(v.get("energy", "") or 0)))
    except ValueError:
        e = 0
    if not 1 <= e <= 10:
        m = re.search(r"\benergy\s*[:\-]?\s*(\d{1,2})\b", t.comment, re.I)
        e = int(m.group(1)) if m and 1 <= int(m.group(1)) <= 10 else 0
    t.energy = e
    t.has_cover = bool(v.get("has_cover"))
    t._cover_sig = cover_sig(_cover_of(audio, kind) or b"") if t.has_cover else ""   # type: ignore[attr-defined]
    t.rating = int(v.get("rating") or 0)
    if v.get("perso"):                                   # étiquettes de MusicSorter
        t.labels = [x.strip() for x in v["perso"].split(";") if x.strip()]
        t.comment = strip_labels(t.comment)
    t.comment = _NOTE_TAIL.sub("", t.comment)

    t.existing = {
        "title": t.title, "artist": t.artist, "albumartist": t.albumartist, "album": t.album,
        "genre": t.genre_raw, "year": t.year, "tracknumber": t.tracknumber,
        "discnumber": t.discnumber, "bpm": t.bpm, "key": t.key, "isrc": t.isrc,
        "label": t.label, "energy": t.energy,
    }
    if any(t.existing.get(k) for k in ("title", "artist", "album")):
        t.add_source("tags")
    return t


LABELS_TAG = "MUSICSORTER_LABELS"
_HASH_TAIL = re.compile(r"\s*(?:\|\s*)?#[^|]*$")
_NOTE_TAIL = re.compile(r"(?:^|\s*\|\s*)>> [^|]*$")                 # (« >> » : personne n'écrit ça à la main, on sait que c'est de nous)


def strip_labels(comment: str) -> str:
    """« 8A - Energy 7 | >> après Tsunami | #peak time #vocal » -> « 8A - Energy 7 »."""
    return _NOTE_TAIL.sub("", _HASH_TAIL.sub("", comment or "").strip()).strip()


def add_note(comment: str, artist: str, title: str) -> str:
    """Ta note sur ce morceau, au bout du commentaire (elle peut citer un #titre ou une barre : ils sont adoucis)."""
    from . import marks
    n = " ".join(marks.get().note(artist, title).replace("|", "/").replace("#", "").split())
    return " | ".join(x for x in (comment, f">> {n}" if n else "") if x)


def comment_with_labels(t: Track) -> str:
    base = strip_labels(t.comment)
    if getattr(t, "_note_in_comment", False):
        base = add_note(base, t.artist, t.title)
    if not t.labels or not getattr(t, "_labels_in_comment", False):
        return base
    tail = " ".join(f"#{x}" for x in t.labels)
    return f"{base} | {tail}" if base else tail


def _stars(popm: int) -> int:
    """Note Windows (0-255) -> étoiles."""
    return 0 if popm <= 0 else 1 if popm < 32 else 2 if popm < 96 else 3 if popm < 160 else 4 if popm < 224 else 5


_POPM = {1: 1, 2: 64, 3: 128, 4: 196, 5: 255}
_POPM_USER = "Windows Media Player 9 Series"            # lu par l'Explorateur Windows


def _id3_text(tags, key: str) -> str:
    fr = tags.get(key) if tags else None
    if fr is None:
        return ""
    try:
        return "; ".join(str(x) for x in fr.text if str(x).strip())
    except AttributeError:
        return str(fr)


def _read_id3(audio) -> dict:
    tags = audio.tags
    if tags is None:
        return {}
    genre = ""
    tcon = tags.get("TCON")
    if tcon is not None:
        genre = "; ".join(g for g in tcon.genres if g)
    camelot_txt = _id3_text(tags, "TXXX:CAMELOT") or _id3_text(tags, "TXXX:Camelot")
    comment = ""
    for fr in tags.getall("COMM"):
        if not fr.desc or fr.desc.lower() in ("comment", "comments"):
            comment = "; ".join(str(x) for x in fr.text if str(x).strip())
            if comment:
                break
    return {
        "comment": comment,
        "remixer": _id3_text(tags, "TPE4"),
        "composer": _id3_text(tags, "TCOM"),
        "grouping": _id3_text(tags, "TIT1"),
        "energy": _id3_text(tags, "TXXX:ENERGY") or _id3_text(tags, "TXXX:EnergyLevel"),
        "title": _id3_text(tags, "TIT2"),
        "artist": _id3_text(tags, "TPE1"),
        "albumartist": _id3_text(tags, "TPE2"),
        "album": _id3_text(tags, "TALB"),
        "genre": genre,
        "year": _id3_text(tags, "TDRC") or _id3_text(tags, "TYER"),
        "track": _id3_text(tags, "TRCK"),
        "disc": _id3_text(tags, "TPOS"),
        "bpm": _id3_text(tags, "TBPM"),
        "key": _id3_text(tags, "TKEY") or camelot_txt,
        "isrc": _id3_text(tags, "TSRC"),
        "label": _id3_text(tags, "TPUB"),
        "has_cover": bool(tags.getall("APIC")),
        "rating": max([_stars(fr.rating) for fr in tags.getall("POPM")] or [0]),
        "perso": _id3_text(tags, f"TXXX:{LABELS_TAG}"),
    }


def _pct_stars(text: str) -> int:
    """« 80 » (sur 100) ou « 4 » (sur 5) -> 4 étoiles."""
    try:
        v = float(str(text or 0).split(";")[0])
    except ValueError:
        return 0
    return int(max(0, min(5, round(v if v <= 5 else v / 20))))


def _vget(tags, *names) -> str:
    for n in names:
        try:
            vals = tags.get(n)
        except (KeyError, ValueError):
            vals = None
        if vals:
            return "; ".join(str(x) for x in vals if str(x).strip())
    return ""


def _read_vorbis(audio) -> dict:
    tags = audio.tags
    if tags is None:
        return {"has_cover": bool(getattr(audio, "pictures", None))}
    has_cover = bool(getattr(audio, "pictures", None)) or bool(_vget(tags, "metadata_block_picture"))
    return {
        "comment": _vget(tags, "comment", "description"),
        "remixer": _vget(tags, "remixer", "mixartist"),
        "composer": _vget(tags, "composer"),
        "grouping": _vget(tags, "grouping", "contentgroup"),
        "energy": _vget(tags, "energy", "energylevel"),
        "title": _vget(tags, "title"),
        "artist": _vget(tags, "artist"),
        "albumartist": _vget(tags, "albumartist", "album artist", "album_artist"),
        "album": _vget(tags, "album"),
        "genre": _vget(tags, "genre"),
        "year": _vget(tags, "date", "year", "originaldate"),
        "track": _vget(tags, "tracknumber"),
        "tracktotal": _vget(tags, "tracktotal", "totaltracks"),
        "disc": _vget(tags, "discnumber"),
        "disctotal": _vget(tags, "disctotal", "totaldiscs"),
        "bpm": _vget(tags, "bpm"),
        "key": _vget(tags, "initialkey", "key", "camelot"),
        "isrc": _vget(tags, "isrc"),
        "label": _vget(tags, "label", "organization", "publisher"),
        "has_cover": has_cover,
        "rating": _pct_stars(_vget(tags, "rating")),
        "perso": _vget(tags, LABELS_TAG.lower()),
    }


def _mp4_free(tags, name: str) -> str:
    for k in (f"----:com.apple.iTunes:{name}", f"----:com.apple.iTunes:{name.upper()}",
              f"----:com.apple.iTunes:{name.lower()}"):
        vals = tags.get(k)
        if vals:
            out = []
            for x in vals:
                try:
                    out.append(bytes(x).decode("utf-8", "replace"))
                except Exception:
                    out.append(str(x))
            return "; ".join(o for o in out if o.strip())
    return ""


def _read_mp4(audio) -> dict:
    tags = audio.tags
    if tags is None:
        return {}

    def g(k):
        vals = tags.get(k)
        return "; ".join(str(x) for x in vals) if vals else ""

    tmpo = tags.get("tmpo")
    return {
        "comment": g("\xa9cmt"),
        "remixer": _mp4_free(tags, "REMIXER"),
        "composer": g("\xa9wrt"),
        "grouping": g("\xa9grp"),
        "energy": _mp4_free(tags, "ENERGY"),
        "title": g("\xa9nam"),
        "artist": g("\xa9ART"),
        "albumartist": g("aART"),
        "album": g("\xa9alb"),
        "genre": g("\xa9gen"),
        "year": g("\xa9day"),
        "track": tags.get("trkn", [None])[0],
        "disc": tags.get("disk", [None])[0],
        "bpm": tmpo[0] if tmpo else "",
        "key": _mp4_free(tags, "initialkey") or _mp4_free(tags, "KEY"),
        "isrc": _mp4_free(tags, "ISRC"),
        "label": _mp4_free(tags, "LABEL") or g("\xa9pub"),
        "has_cover": bool(tags.get("covr")),
        "rating": _pct_stars(_mp4_free(tags, "RATING")),
        "perso": _mp4_free(tags, LABELS_TAG),
    }


# ======================================================================================
# Pochette intégrée
# ======================================================================================
def get_embedded_cover(path: Path) -> bytes | None:
    try:
        audio = open_audio(Path(path))
    except UnsupportedFile:
        return None
    return _cover_of(audio, _kind(audio))


def _cover_of(audio, kind: str | None) -> bytes | None:
    try:
        if kind == "id3" and audio.tags is not None:
            pics = audio.tags.getall("APIC")
            front = [p for p in pics if p.type == 3] or pics
            return front[0].data if front else None
        if kind == "flac" and audio.pictures:
            front = [p for p in audio.pictures if p.type == 3] or audio.pictures
            return front[0].data
        if kind == "vorbis" and audio.tags is not None:
            for b64 in audio.tags.get("metadata_block_picture", []):
                try:
                    return Picture(base64.b64decode(b64)).data
                except Exception:
                    continue
        if kind == "mp4" and audio.tags is not None and audio.tags.get("covr"):
            return bytes(audio.tags["covr"][0])
    except Exception:
        return None
    return None


def _image_size(data: bytes) -> tuple[int, int]:
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            return im.size
    except Exception:
        return 0, 0


# ======================================================================================
# Écriture
# ======================================================================================
def write_track(path: Path, t: Track, cover: bytes | None = None,
                replace_cover: bool = False, before: dict | None = None) -> None:
    """Écrit les attributs de `t` dans le fichier `path` (les champs vides sont laissés tels quels).
    `before` reçoit les anciennes infos (et l'ancienne pochette si elle change), pour pouvoir annuler."""
    audio = open_audio(Path(path))
    kind = _kind(audio)
    ads = getattr(t, "_ads", None)
    if before is not None:
        before["tags"] = _snapshot(audio, kind)
        if cover or ads and "cover" in wipe_of(t):
            old = _cover_of(audio, kind) or b""
            if replace_cover or not cover or not old:
                before["cover"] = old
    if ads and audio.tags is not None:
        _wipe(audio, kind, wipe_of(t))
    if kind == "id3":
        _write_id3(audio, t, cover, replace_cover)
    elif kind == "flac":
        _write_vorbis(audio, t, cover, replace_cover, flac=True)
    elif kind == "vorbis":
        _write_vorbis(audio, t, cover, replace_cover, flac=False)
    elif kind == "mp4":
        _write_mp4(audio, t, cover, replace_cover)


_ID3_OF = {"album": "TALB", "albumartist": "TPE2", "grouping": "TIT1", "label": "TPUB", "composer": "TCOM"}
_VORBIS_OF = {"label": ("label", "organization", "publisher"), "comment": ("comment", "description")}
_MP4_OF = {"album": "\xa9alb", "albumartist": "aART", "comment": "\xa9cmt", "grouping": "\xa9grp", "composer": "\xa9wrt",
           "label": "----:com.apple.iTunes:LABEL"}


def _wipe(audio, kind: str | None, what: set) -> None:
    """Efface la pub d'un pack : champs sans remplaçant, logo à la place de la pochette, et les liens
    glissés dans les champs que personne ne regarde."""
    tags = audio.tags
    if kind == "id3":
        for f in what & set(_ID3_OF):
            tags.delall(_ID3_OF[f])
        if "comment" in what:
            for fr in list(tags.getall("COMM")):
                if clean_text("; ".join(str(x) for x in fr.text)) != "; ".join(str(x) for x in fr.text):
                    tags.delall(fr.HashKey)
        if "cover" in what:
            tags.delall("APIC")
        for k in ("WXXX", "WOAF", "WOAR", "WOAS", "WCOM", "WPUB", "WORS"):
            tags.delall(k)
        for fr in list(tags.getall("TXXX")):
            text = "; ".join(str(x) for x in fr.text)
            if fr.desc.lower() in ("comment", "description", "synopsis", "purl", "url", "website") and clean_text(text) != text:
                tags.delall(fr.HashKey)
    elif kind in ("flac", "vorbis"):
        for f in what - {"cover"}:
            for k in _VORBIS_OF.get(f, (f,)):
                if k in tags:
                    del tags[k]
        if "cover" in what:
            if kind == "flac":
                audio.clear_pictures()
            for k in ("metadata_block_picture", "coverart", "coverartmime"):
                if k in tags:
                    del tags[k]
    elif kind == "mp4":
        for f in what & set(_MP4_OF):
            tags.pop(_MP4_OF[f], None)
        if "cover" in what:
            tags.pop("covr", None)


# ------------------------------------------------------------------ infos gardées pour pouvoir annuler
_NOT_KEPT = ("APIC", "GEOB", "PRIV", "MCDI", "SYLT", "USLT", "CHAP", "CTOC", "POPM")      # jamais changés par une correction
_NOT_KEPT_V = ("metadata_block_picture", "coverart", "coverartmime", "rating")


def _snapshot(audio, kind: str | None) -> str:
    """Les infos du fichier telles quelles, sans les images ni les étoiles (quelques centaines d'octets)."""
    tags = audio.tags
    if tags is None:
        return ""
    if kind == "id3":
        box, raw = ID3(), io.BytesIO()
        for f in tags.values():
            if f.FrameID not in _NOT_KEPT:
                box.add(f)
        box.save(raw, v2_version=4)
        data = raw.getvalue()
    elif kind in ("flac", "vorbis"):
        data = json.dumps([[k, v] for k, v in tags if k.lower() not in _NOT_KEPT_V]).encode()
    else:
        rows = []
        for k, v in tags.items():
            if k != "covr" and not k.endswith(":RATING"):
                free = isinstance(v, list) and v and isinstance(v[0], MP4FreeForm)
                rows.append([k, "free" if free else "", [[base64.b64encode(bytes(x)).decode(), int(x.dataformat)] for x in v] if free else v])
        data = json.dumps(rows, default=str).encode()
    return base64.b64encode(zlib.compress(data, 9)).decode("ascii")


def restore(path: Path, snapshot: str, cover: bytes | None = None) -> None:
    """Remet les infos gardées par `write_track` ; `cover` : ancienne pochette (b"" : il n'y en avait pas,
    None : elle n'avait pas changé)."""
    audio = open_audio(Path(path))
    kind = _kind(audio)
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags
    data = zlib.decompress(base64.b64decode(snapshot)) if snapshot else b""
    if kind == "id3":
        for k in [f.HashKey for f in tags.values() if f.FrameID not in _NOT_KEPT]:
            tags.delall(k)
        if data:
            for f in ID3(io.BytesIO(data)).values():
                tags.add(f)
        if cover is not None:
            tags.delall("APIC")
            if cover:
                tags.add(APIC(encoding=3, mime=_mime(cover), type=3, desc="Cover", data=cover))
        audio.save(v2_version=3) if isinstance(audio, MP3) else audio.save()
        return
    if kind in ("flac", "vorbis"):
        for k in {k for k, _v in tags if k.lower() not in _NOT_KEPT_V}:
            del tags[k]
        for k, v in json.loads(data or b"[]"):
            tags.append((k, v))
    else:
        for k in [k for k in tags if k != "covr" and not k.endswith(":RATING")]:
            del tags[k]
        for k, how, v in json.loads(data or b"[]"):
            tags[k] = [MP4FreeForm(base64.b64decode(b), dataformat=d) for b, d in v] if how else \
                [tuple(x) if isinstance(x, list) else x for x in v] if isinstance(v, list) else v
    if cover is not None:
        blank = Track(path=Path(path))
        blank._ads = {"cover": ""}                                        # type: ignore[attr-defined]
        if cover:
            (_write_mp4 if kind == "mp4" else lambda a, t, c, r: _write_vorbis(a, t, c, r, kind == "flac"))(audio, blank, cover, True)
            return
        _wipe(audio, kind, {"cover"})
    audio.save()


def _mime(data: bytes) -> str:
    return "image/png" if data[:4] == b"\x89PNG" else "image/webp" if data[8:12] == b"WEBP" else "image/jpeg"


def write_marks(path: Path, t: Track) -> None:
    """Écrit seulement les étoiles et les étiquettes (et efface celles qui ont été retirées)."""
    audio = open_audio(Path(path))
    kind = _kind(audio)
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags
    joined = "; ".join(t.labels)
    if kind == "id3":
        tags.delall("POPM")
        tags.delall(f"TXXX:{LABELS_TAG}")
        if t.rating:
            tags.add(POPM(email=_POPM_USER, rating=_POPM[max(1, min(5, t.rating))], count=0))
        if joined:
            tags.add(TXXX(encoding=3, desc=LABELS_TAG, text=[joined]))
        old = ""
        for fr in list(tags.getall("COMM")):
            if not fr.desc or fr.desc.lower() in ("comment", "comments"):
                old = old or "; ".join(str(x) for x in fr.text if str(x).strip())
                tags.delall(fr.HashKey)
        keep, t.comment = t.comment, old
        text = comment_with_labels(t)
        t.comment = keep
        if text:
            tags.add(COMM(encoding=3, lang="eng", desc="", text=[text]))
        audio.save(v2_version=3) if isinstance(audio, MP3) else audio.save()
        return
    free = "----:com.apple.iTunes:{}".format
    names = {"mp4": (free("RATING"), free(LABELS_TAG), "\xa9cmt")}.get(kind, ("rating", LABELS_TAG.lower(), "comment"))
    values = (str(t.rating * 20) if t.rating else "", joined)
    for name, value in zip(names, values):
        if name in tags:
            del tags[name]
        if value:
            tags[name] = [MP4FreeForm(value.encode("utf-8"))] if kind == "mp4" else [value]
    old = "; ".join(str(x) for x in (tags.get(names[2]) or []))
    keep, t.comment = t.comment, old
    text = comment_with_labels(t)
    t.comment = keep
    if text:
        tags[names[2]] = [text]
    elif names[2] in tags:
        del tags[names[2]]
    audio.save()


def write_cover(path: Path, cover: bytes) -> None:
    """Remplace uniquement la pochette du fichier (les autres tags ne sont pas touchés)."""
    write_track(Path(path), Track(path=Path(path)), cover, replace_cover=True)


def _pair(n: int, total: int) -> str:
    return f"{n}/{total}" if total else str(n)


def _write_id3(audio, t: Track, cover, replace_cover) -> None:
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags

    def put(frame_cls, value):
        if value:
            tags.setall(frame_cls.__name__, [frame_cls(encoding=3, text=[str(value)])])

    put(TIT2, t.title)
    put(TPE1, t.artist)
    put(TPE2, t.albumartist)
    put(TALB, t.album)
    put(TCON, t.genre)
    put(TDRC, t.year)
    if t.tracknumber:
        put(TRCK, _pair(t.tracknumber, t.tracktotal))
    if t.discnumber:
        put(TPOS, _pair(t.discnumber, t.disctotal))
    if t.bpm:
        put(TBPM, str(int(round(t.bpm))))
    put(TKEY, t.key)
    put(TSRC, t.isrc)
    put(TPUB, t.label)
    put(TPE4, t.remixer)
    put(TCOM, t.composer)
    put(TIT1, t.grouping)
    comment = comment_with_labels(t)
    if comment:
        for fr in list(tags.getall("COMM")):
            if not fr.desc or fr.desc.lower() in ("comment", "comments"):
                tags.delall(fr.HashKey)
        tags.add(COMM(encoding=3, lang="eng", desc="", text=[comment]))
    if t.rating:
        tags.setall("POPM", [POPM(email=_POPM_USER, rating=_POPM[max(1, min(5, t.rating))], count=0)])
    if t.labels:
        tags.setall(f"TXXX:{LABELS_TAG}", [TXXX(encoding=3, desc=LABELS_TAG, text=["; ".join(t.labels)])])
    for desc, value in (("CAMELOT", t.camelot), ("ENERGY", str(t.energy) if t.energy else "")):
        if value:
            tags.delall(f"TXXX:{desc}")
            tags.delall(f"TXXX:{desc.capitalize()}")
            tags.add(TXXX(encoding=3, desc=desc, text=[value]))
    if cover and (replace_cover or not tags.getall("APIC")):
        tags.delall("APIC")
        tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover))
    if isinstance(audio, MP3):
        audio.save(v2_version=3)       # ID3v2.3 : le plus compatible (Windows, voitures, ...)
    else:
        audio.save()


def _write_vorbis(audio, t: Track, cover, replace_cover, flac: bool) -> None:
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags

    def put(name, value):
        if value:
            tags[name] = [str(value)]

    put("title", t.title)
    put("artist", t.artist)
    put("albumartist", t.albumartist)
    put("album", t.album)
    put("genre", t.genre)
    put("date", t.year)
    if t.tracknumber:
        put("tracknumber", t.tracknumber)
        put("tracktotal", t.tracktotal or "")
    if t.discnumber:
        put("discnumber", t.discnumber)
        put("disctotal", t.disctotal or "")
    if t.bpm:
        put("bpm", int(round(t.bpm)))
    put("initialkey", t.key)
    put("camelot", t.camelot)
    put("isrc", t.isrc)
    put("label", t.label)
    put("comment", comment_with_labels(t))
    put("rating", t.rating * 20 if t.rating else "")
    put(LABELS_TAG.lower(), "; ".join(t.labels))
    put("remixer", t.remixer)
    put("composer", t.composer)
    put("grouping", t.grouping)
    put("energy", t.energy or "")

    if cover:
        pic = Picture()
        pic.type = 3
        pic.mime = "image/jpeg"
        pic.desc = "Cover"
        pic.data = cover
        pic.width, pic.height = _image_size(cover)
        pic.depth = 24
        if flac:
            if replace_cover or not audio.pictures:
                audio.clear_pictures()
                audio.add_picture(pic)
        else:
            if replace_cover or not tags.get("metadata_block_picture"):
                for k in ("metadata_block_picture", "coverart", "coverartmime"):
                    if k in tags:
                        del tags[k]
                tags["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
    audio.save()


def _write_mp4(audio, t: Track, cover, replace_cover) -> None:
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags

    def put(name, value):
        if value:
            tags[name] = [str(value)]

    def free(name, value):
        if value:
            tags[f"----:com.apple.iTunes:{name}"] = [MP4FreeForm(str(value).encode("utf-8"))]

    put("\xa9nam", t.title)
    put("\xa9ART", t.artist)
    put("aART", t.albumartist)
    put("\xa9alb", t.album)
    if t.genre:
        tags.pop("gnre", None)
        put("\xa9gen", t.genre)
    put("\xa9day", t.year)
    if t.tracknumber:
        tags["trkn"] = [(int(t.tracknumber), int(t.tracktotal or 0))]
    if t.discnumber:
        tags["disk"] = [(int(t.discnumber), int(t.disctotal or 0))]
    if t.bpm:
        tags["tmpo"] = [int(round(t.bpm))]
    free("initialkey", t.key)
    free("CAMELOT", t.camelot)
    free("ISRC", t.isrc)
    free("LABEL", t.label)
    free("REMIXER", t.remixer)
    free("ENERGY", t.energy or "")
    put("\xa9cmt", comment_with_labels(t))
    free("RATING", t.rating * 20 if t.rating else "")
    free(LABELS_TAG, "; ".join(t.labels))
    put("\xa9wrt", t.composer)
    put("\xa9grp", t.grouping)
    if cover and (replace_cover or not tags.get("covr")):
        tags["covr"] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
    audio.save()
