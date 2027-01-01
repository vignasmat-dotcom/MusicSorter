"""Serato : ses repères écrits dans les fichiers (MP3, AIFF, FLAC) et ses caisses, dans « _Serato_ ». VirtualDJ et Mixxx savent
lire les mêmes repères. Le son ne change pas, et un fichier qui a déjà des repères (posés dans Serato, ou par Mixed In Key avant
d'arriver ici) n'est pas touché, sauf si tu le demandes ; les anciens sont alors gardés de côté."""
from __future__ import annotations

import base64
import binascii
import colorsys
import hashlib
import os
import struct
import sys
import unicodedata
from pathlib import Path

from mutagen.id3 import GEOB
from mutagen.wave import WAVE

from . import tags

MARKS, GRID, OLD = "Serato Markers2", "Serato BeatGrid", "Serato Markers_"
_FLAC = {MARKS: "SERATO_MARKERS_V2", GRID: "SERATO_BEATGRID"}
_SMALL, _STEP = 470, 512                                   # place réservée par Serato, et de combien elle grandit
# les dix-huit couleurs de ses repères, et celles qu'il donne aux pads 1 à 8
_COLORS = (0xCC0000, 0xCC4400, 0xCC8800, 0xCCCC00, 0x88CC00, 0x44CC00, 0x00CC00, 0x00CC44, 0x00CC88, 0x00CCCC, 0x0088CC, 0x0044CC,
           0x0000CC, 0x4400CC, 0x8800CC, 0xCC00CC, 0xCC0088, 0xCC0044)
_PADS = (0xCC0000, 0xCC8800, 0x0000CC, 0xCCCC00, 0x00CC00, 0xCC00CC, 0x00CCCC, 0x8800CC)
_PLAIN = ("COLOR", b"\0\xff\xff\xff")                       # un morceau sans couleur
TAKES = {".mp3", ".aif", ".aiff", ".flac"}                 # les autres arrivent dans les caisses, sans repères


# ======================================================================================
# Les repères dans un fichier
# ======================================================================================
def _b64(data: bytes) -> bytes:
    return base64.b64encode(data).rstrip(b"=")


def _unb64(s: bytes) -> bytes:
    s = s.replace(b"\n", b"").replace(b"\r", b"")
    try:
        return base64.b64decode(s + (b"A==" if len(s) % 4 == 1 else b"=" * (-len(s) % 4)))
    except binascii.Error as e:
        raise ValueError("infos de Serato illisibles") from e


def _lines(s: bytes) -> bytes:
    return b"\n".join(s[i:i + 72] for i in range(0, len(s), 72))


def _raw(audio, kind: str, name: str) -> bytes:
    """Le bloc de Serato de ce nom, ou rien."""
    if kind == "id3":
        f = audio.tags.get(f"GEOB:{name}") if audio.tags is not None else None
        return f.data if f is not None else b""
    v = audio.get(_FLAC.get(name, name)) if name in _FLAC and audio.tags is not None else None
    if not v:
        return b""
    data = _unb64(v[0].encode("latin-1", "replace"))
    head = b"application/octet-stream\0\0" + name.encode() + b"\0"
    if not data.startswith(head):
        raise ValueError("infos de Serato illisibles")
    return data[len(head):]


def _store(audio, kind: str, name: str, data: bytes) -> None:
    if kind == "id3":
        if audio.tags is None:
            audio.add_tags()
        audio.tags.delall(f"GEOB:{name}")
        if data:
            audio.tags.add(GEOB(encoding=0, mime="application/octet-stream", filename="", desc=name, data=data))
    elif name in _FLAC:
        if data:
            s = _lines(_b64(b"application/octet-stream\0\0" + name.encode() + b"\0" + data))
            audio[_FLAC[name]] = [(s + (b"A" if name == GRID else b"")).decode()]
        elif _FLAC[name] in audio:
            del audio[_FLAC[name]]


def entries(raw: bytes) -> list[tuple[str, bytes]]:
    """[(genre, contenu)] d'un bloc de repères. ValueError : une forme inconnue, à ne pas toucher."""
    if not raw:
        return []
    if raw[:2] != b"\1\1":
        raise ValueError("repères de Serato d'une forme inconnue")
    b = raw[2:].split(b"\0", 1)[0]
    data, out, i = _unb64(b), [], 2
    if not data:
        return []
    if data[:2] != b"\1\1":
        raise ValueError("repères de Serato d'une forme inconnue")
    while i < len(data) and data[i]:
        j = data.find(b"\0", i)
        if j < 0 or j + 5 > len(data):
            raise ValueError("repères de Serato coupés")
        n = struct.unpack(">I", data[j + 1:j + 5])[0]
        if j + 5 + n > len(data):
            raise ValueError("repères de Serato coupés")
        out.append((data[i:j].decode("latin-1"), data[j + 5:j + 5 + n]))
        i = j + 5 + n
    return out


def pack(es: list[tuple[str, bytes]], size: int = 0) -> bytes:
    """Le bloc complet, comme Serato l'écrit : il garde la place déjà prise, et grandit par paliers."""
    data = b"\1\1" + b"".join(n.encode("latin-1") + b"\0" + struct.pack(">I", len(d)) + d for n, d in es) + b"\0"
    s = _b64(data)
    if len(data) % 3:
        s = s[:-1]                                         # (il perd le dernier caractère, qui ne porte que le zéro de fin)
    out = b"\1\1" + _lines(s) + (b"\n" if s and len(s) % 72 == 0 else b"")
    size = max(size, _SMALL)
    while size < len(out) + 2:
        size += _STEP
    return out.ljust(size, b"\0")


def said(es: list[tuple[str, bytes]]) -> list[tuple]:
    """Les repères et les boucles : (genre, pad, début, fin en ms, nom)."""
    out = []
    for n, d in es:
        if n == "CUE" and len(d) >= 13:
            out.append(("repère", d[1], struct.unpack(">I", d[2:6])[0], 0, d[12:].split(b"\0", 1)[0].decode("utf-8", "replace")))
        elif n == "LOOP" and len(d) >= 21:
            out.append(("boucle", d[1], *struct.unpack(">II", d[2:10]), d[20:].split(b"\0", 1)[0].decode("utf-8", "replace")))
    return sorted(out)


def _old_cues(raw: bytes) -> bool:
    """L'ancien bloc « Markers_ » porte-t-il un repère ou une boucle ?"""
    return raw[:2] == b"\2\5" and any(raw[i] == 0 and raw[i + 20] in (1, 3) for i in range(6, len(raw) - 21, 22))


def _grid_of(raw: bytes) -> str:
    """Les temps d'une grille, sans ce qui traîne après (Serato y met n'importe quoi). Vide : pas de grille."""
    n = struct.unpack(">I", raw[2:6])[0] if len(raw) >= 6 else 0
    return raw[2:6 + 8 * n].hex() if 0 < n < 10000 and len(raw) >= 6 + 8 * n else ""


def _mark(x) -> str:
    return hashlib.sha1(repr(x).encode()).hexdigest()[:12]


def near(rgb) -> int:
    """La couleur de Serato la plus proche."""
    h, s, _v = colorsys.rgb_to_hsv(*(x / 255 for x in rgb))

    def far(c: int) -> float:
        d = abs(colorsys.rgb_to_hsv(c >> 16, c >> 8 & 255, c & 255)[0] - h)
        return min(d, 1 - d)
    return min(_COLORS, key=far) if s > 0.15 else 0


def _rgb(c: int) -> bytes:
    return c.to_bytes(3, "big")


def _name(s: str) -> bytes:
    b = s.replace("\0", "").encode("utf-8")[:50]
    return b.decode("utf-8", "ignore").encode("utf-8") + b"\0"


def _cue(i: int, m: dict) -> tuple[str, bytes]:
    c = near(m["rgb"]) if m.get("rgb") else 0
    return "CUE", b"\0" + bytes([i]) + struct.pack(">I", max(0, round(m["pos"] * 1000))) + b"\0" + _rgb(c or _PADS[i]) + b"\0\0" + _name(m["name"])


def _loop(i: int, m: dict) -> tuple[str, bytes]:
    return "LOOP", b"\0" + bytes([i]) + struct.pack(">II", max(0, round(m["pos"] * 1000)), max(0, round(m["end"] * 1000))) + b"\xff\xff\xff\xff\0\x27\xaa\xe1\0\0" + _name(m["name"])


def pads(marks: list[dict]) -> tuple[list[tuple[int, dict]], list[dict]]:
    """Les repères sur les huit pads, et les boucles. Ceux qui ont déjà un pad le gardent ; s'il n'y en a aucun, les huit premiers."""
    cues, loops = [m for m in marks if not m.get("end")], sorted((m for m in marks if m.get("end")), key=lambda m: m["pos"])[:8]
    on = {m["slot"]: m for m in cues if 0 <= m["slot"] < 8}
    if not on:
        on = dict(enumerate(sorted(cues, key=lambda m: m["pos"])[:8]))
    return sorted(on.items()), loops


def write(path, marks: list[dict], grid: dict | None = None, known: str = "", over: bool = False) -> tuple[str, str, list[str]]:
    """Écrit les repères (temps de Serato, en secondes). `known` : la trace de notre dernier passage, qui dit ce qui est à nous,
    même si Serato a réenregistré le fichier depuis. Rend (ce qui s'est passé, nouvelle trace, anciens blocs remplacés) : « fait »,
    « pareil » (déjà là), « d'avant » (il y a d'autres repères : on n'y touche pas, sauf avec `over`), « rien » (aucun repère à
    écrire) ou « format » (Serato ne les lirait pas)."""
    path = Path(path)
    if path.suffix.lower() not in TAKES:
        return "format", "", []
    audio = tags.open_audio(path)
    kind = tags._kind(audio)
    if kind not in ("id3", "flac") or isinstance(audio, WAVE):     # (un WAV déguisé en MP3)
        return "format", "", []
    try:
        raw, grid0, old = _raw(audio, kind, MARKS), _raw(audio, kind, GRID), _raw(audio, kind, OLD)
        es = entries(raw)
    except ValueError:
        return "d'avant", known, []
    my_cues, _, my_grid = known.partition(".")
    strange = bool(said(es) or _old_cues(old)) and my_cues != _mark(said(es))
    cues, loops = pads(marks)
    if strange and not (over and (cues or loops)):
        return "d'avant", known, []
    if not (cues or loops or grid or said(es)):
        return "rien", "", []
    new = grid0
    mine = bool(my_grid) and my_grid == _mark(_grid_of(grid0))     # (une grille posée par Serato reste)
    if mine or not _grid_of(grid0):
        new = b"\1\0" + struct.pack(">Iff", 1, grid["pos"], grid["bpm"]) + b"\0" if grid else b"" if mine else grid0
        mine = bool(grid)
    pick = lambda n: [e for e in es if e[0] == n]                                                                      # noqa: E731
    lock = [("BPMLOCK", b"\1" if mine else b"\0")] if mine or my_grid else pick("BPMLOCK") or [("BPMLOCK", b"\0")]       # (sinon il la recalculerait)
    out = ((pick("COLOR") or [_PLAIN]) + [_cue(i, m) for i, m in cues] + [_loop(i, m) for i, m in enumerate(loops)]
           + lock + [e for e in es if e[0] not in ("COLOR", "CUE", "LOOP", "BPMLOCK")])
    left = _mark(said(out)) + "." + (_mark(_grid_of(new)) if mine else "")
    if out == es and _grid_of(new) == _grid_of(grid0) and not old:
        return "pareil", left, []
    _store(audio, kind, MARKS, pack(out, len(raw)))
    if new != grid0:
        _store(audio, kind, GRID, new)
    if old:                                                # (Serato le croirait plutôt que le nôtre)
        _store(audio, kind, OLD, b"")
    _save(audio, path)
    return "fait", left, [base64.b64encode(x).decode() for x in (raw, old)] if strange else []


def clear(path, known: str, before: list[str] | None = None) -> bool:
    """Enlève ce que nous avions écrit, et seulement si c'est toujours à nous. `before` : les repères d'avant, à remettre."""
    path = Path(path)
    if path.suffix.lower() not in TAKES:
        return False
    audio = tags.open_audio(path)
    kind = tags._kind(audio)
    try:
        raw, grid = (_raw(audio, kind, MARKS), _raw(audio, kind, GRID)) if kind in ("id3", "flac") else (b"", b"")
        es = entries(raw)
    except ValueError:
        return False
    my_cues, _, my_grid = known.partition(".")
    if not raw or my_cues != _mark(said(es)):
        return False
    if before:
        for name, x in zip((MARKS, OLD), before):
            _store(audio, kind, name, base64.b64decode(x))
    else:
        left = [e for e in es if e[0] not in ("CUE", "LOOP")]
        _store(audio, kind, MARKS, b"" if all(e == _PLAIN or e[0] == "BPMLOCK" for e in left) else pack(left, len(raw)))
    if my_grid and my_grid == _mark(_grid_of(grid)):
        _store(audio, kind, GRID, b"")
    _save(audio, path)
    return True


def _save(audio, path: Path) -> None:
    audio.save(v2_version=3) if path.suffix.lower() == ".mp3" else audio.save()


# ======================================================================================
# Les caisses
# ======================================================================================
def _field(tag: str, data: bytes) -> bytes:
    return tag.encode() + struct.pack(">I", len(data)) + data


def _text(tag: str, s: str) -> bytes:
    return _field(tag, s.encode("utf-16-be"))


_TOP = (_text("vrsn", "1.0/Serato ScratchLive Crate") + _field("osrt", _text("tvcn", "key") + _field("brev", b"\0"))
        + b"".join(_field("ovct", _text("tvcn", c) + _text("tvcw", "0")) for c in ("song", "playCount", "artist", "bpm", "key", "album", "length", "comment", "added")))


def from_root(p) -> str:
    """Le chemin comme Serato l'écrit : depuis la racine du disque, sans sa lettre."""
    p = os.path.abspath(str(p))
    return unicodedata.normalize("NFC", os.path.splitdrive(p)[1].replace("\\", "/").lstrip("/"))


def crate(paths) -> bytes:
    return _TOP + b"".join(_field("otrk", _text("ptrk", from_root(p))) for p in paths)


def crate_paths(data: bytes) -> list[str]:
    """Les morceaux d'une caisse (pour relire ce qu'on vient d'écrire)."""
    out, i = [], 0
    while i + 8 <= len(data):
        tag, n = data[i:i + 4], struct.unpack(">I", data[i + 4:i + 8])[0]
        if tag == b"otrk":
            out.append(data[i + 16:i + 8 + n].decode("utf-16-be"))
        i += 8 + n
    return out


def _music() -> list[Path]:
    """Le dossier « Musique » de Windows, même déplacé sur un autre disque."""
    out = []
    if sys.platform.startswith("win"):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                out.append(Path(os.path.expandvars(winreg.QueryValueEx(k, "My Music")[0])))
        except OSError:
            pass
    return [*out, Path.home() / "Music"]


def folder(root, home: list[Path] | None = None) -> Path | None:
    """Le « _Serato_ » qui tient les caisses de ce disque : avec ta musique Windows pour le disque du système, à la racine pour les autres."""
    root = os.path.abspath(str(root))
    drive = os.path.splitdrive(root)[0].lower()
    if drive.startswith("\\\\"):
        return None                                        # (un dossier réseau : Serato ne range pas de caisses là)
    here = [m / "_Serato_" for m in home or _music() if os.path.splitdrive(os.path.abspath(str(m)))[0].lower() == drive]
    top = Path(os.path.splitdrive(root)[0] + os.sep) / "_Serato_"
    return next((d for d in here if d.is_dir()), here[0] if here and not top.is_dir() else top)


def found(home: list[Path] | None = None) -> bool:
    """Serato a déjà servi sur ce PC ?"""
    local = os.environ.get("LOCALAPPDATA") or ""
    return any((m / "_Serato_").is_dir() for m in home or _music()) or bool(local) and os.path.isdir(os.path.join(local, "Serato"))
