"""Ta bibliothèque dans d'autres logiciels DJ : Serato, Traktor et VirtualDJ, avec tes repères et tes playlists. MusicSorter écrit
leurs fichiers à eux ; il ne touche ni à leurs réglages, ni à ce que tu y as déjà fait."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from contextlib import nullcontext
from pathlib import Path

from . import files, memo, mp3, serato, structure
from .config import APP_NAME, data_dir
from .model import Track
from .textutil import safe_component

TRAKTOR_DIR = "_Traktor"
FAMILIES = ("Styles", "Playlists", "Sets")                 # seules les listes rangées là sont refaites : les tiennes restent
_lock = threading.Lock()


# ======================================================================================
# Repères et grille d'un morceau, dans notre temps
# ======================================================================================
def _num(v, d=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def marks_of(t: Track, opts: dict) -> list[dict]:
    """[{"name", "pos", "end" (boucle) ou 0, "slot" (pad 0 à 7) ou -1, "rgb"}]. Ceux de ton rekordbox passent avant les nôtres."""
    theirs = (t.rb or {}).get("marks") or []
    late = mp3.to_rekordbox(t.path) if theirs else 0.0
    out: list[dict] = []
    for m in theirs or structure.rekordbox_marks(t.cues, opts.get("kinds"), True, opts.get("loop_beats", 0), opts.get("auto", True)):
        loop = str(m.get("Type")) == "4"
        slot = int(_num(m.get("Num"), -1))
        x = {"name": m.get("Name") or "", "pos": max(0.0, _num(m.get("Start")) - late), "end": max(0.0, _num(m.get("End")) - late) if loop else 0.0,
             "slot": slot if 0 <= slot < 8 and not loop else -1, "rgb": tuple(int(_num(m.get(c))) for c in ("Red", "Green", "Blue")) if m.get("Red") not in (None, "") else None}
        if loop and x["end"] <= x["pos"]:
            continue
        twin = next((o for o in out if abs(o["pos"] - x["pos"]) < 0.002 and bool(o["end"]) == bool(x["end"])), None)
        if twin is None:
            out.append(x)
        elif twin["slot"] < 0 <= x["slot"]:                # (rekordbox note deux fois un repère : en mémoire, et sur un pad)
            twin.update(slot=x["slot"], rgb=x["rgb"] or twin["rgb"], name=x["name"] or twin["name"])
    return sorted(out, key=lambda m: m["pos"])


def grid_of(t: Track, opts: dict) -> dict | None:
    """Un premier temps de mesure et le tempo. La grille de ton rekordbox suit toujours ; la nôtre, si tu l'as demandée."""
    rb = (t.rb or {}).get("tempo") or []
    pos = bpm = 0.0
    beat = 1
    if rb:
        if len({round(_num(x.get("Bpm")), 1) for x in rb}) > 1:
            return None                                    # (un tempo qui bouge : mieux vaut la grille du logiciel qu'une fausse)
        pos, bpm, beat = _num(rb[0].get("Inizio")) - mp3.to_rekordbox(t.path), _num(rb[0].get("Bpm")), int(_num(rb[0].get("Battito"), 1)) or 1
    elif opts.get("grid"):
        g = structure.grid_of(t.cues)
        if g:
            pos, bpm, beat = _num(g.get("pos")), _num(g.get("bpm")), int(g.get("beat") or 1)
    if bpm < 20:
        return None
    return {"pos": pos - (beat - 1) * 60 / bpm, "bpm": bpm}


def later(marks: list[dict], grid: dict | None, by: float) -> tuple[list[dict], dict | None]:
    """Les mêmes, `by` secondes plus loin (le silence que l'autre logiciel compte en plus), et la grille sur sa première mesure."""
    ms = [{**m, "pos": m["pos"] + by, "end": m["end"] + by if m["end"] else 0.0} for m in marks]
    return ms, {**grid, "pos": (grid["pos"] + by) % (240 / grid["bpm"])} if grid else None


# ======================================================================================
# Un logiciel ouvert réécrit ses fichiers en se fermant : il faut le savoir avant
# ======================================================================================
def running(word: str) -> bool:
    """Un programme dont le nom contient `word` tourne-t-il ?"""
    if not sys.platform.startswith("win"):
        return False
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, timeout=15, creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return any(word.lower().encode() in line.split(b'",')[0].lower() for line in out.splitlines())


def _tidy(s: str) -> str:
    return "".join(c for c in str(s or "") if c >= " " or c == "\t")     # (un caractère de contrôle casserait tout le fichier)


def _put(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(files.TEMP + path.name)
    tmp.write_bytes(data)
    os.replace(tmp, path)


# ======================================================================================
# Les repères dans les fichiers (Serato les lit là, VirtualDJ aussi)
# ======================================================================================
def _load(name: str) -> dict:
    try:
        d = json.loads((data_dir() / name).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _keep(name: str, d: dict) -> None:
    _put(data_dir() / name, json.dumps(d, separators=(",", ":")).encode())


TRACES, BEFORE = "serato.json", "serato_avant.json"        # ce que nous avons écrit ; les repères d'avant, quand tu les as fait remplacer


def cues_to_files(tracks: list[Track], opts: dict, stop=None, progress=None, alone=nullcontext, over: bool = False) -> dict:
    """Écrit les repères dans les fichiers. Rend le compte de chaque cas (voir serato.write), et les fichiers en panne.
    `alone(t)` : le temps d'écrire, personne d'autre ne lit ce fichier."""
    with _lock:
        known, before, n, bad = _load(TRACES), _load(BEFORE) if over else {}, {"fait": 0, "pareil": 0, "d'avant": 0, "rien": 0, "format": 0}, []
        for i, t in enumerate(tracks):
            if stop is not None and stop.is_set():
                break
            k = memo.audio_key(t.path)
            try:
                ms, g = later(marks_of(t, opts), grid_of(t, opts), mp3.to_whole(t.path))
                with alone(t):
                    what, trace, old = serato.write(t.path, ms, g, known.get(k, ""), over and bool(k))
                n[what] += 1
                if k and trace:
                    known[k] = trace
                if old:
                    before.setdefault(k, old)
                if what == "fait":
                    st = os.stat(t.path)
                    t.size, t.mtime = st.st_size, st.st_mtime
            except Exception as e:                                                                 # noqa: BLE001
                bad.append({"file": Path(t.path).name, "why": str(e) or type(e).__name__, "err": e})
            if progress:
                progress(i + 1, len(tracks), t)
        _keep(TRACES, known)
        if before:
            _keep(BEFORE, before)
        return {**n, "bad": bad}


def cues_written() -> int:
    return len(_load(TRACES))


def cues_out_of_files(tracks: list[Track], stop=None, progress=None, alone=nullcontext) -> int:
    """Enlève des fichiers les repères que nous y avions mis, s'ils n'ont pas changé depuis, et remet ceux d'avant."""
    with _lock:
        known, before, n = _load(TRACES), _load(BEFORE), 0
        for i, t in enumerate(tracks):
            if stop is not None and stop.is_set():
                break
            k = memo.audio_key(t.path)
            if k in known:
                try:
                    with alone(t):
                        gone = serato.clear(t.path, known[k], before.get(k))
                    if gone:
                        n += 1
                        st = os.stat(t.path)
                        t.size, t.mtime = st.st_size, st.st_mtime
                    known.pop(k)
                    before.pop(k, None)
                except Exception:                                                                  # noqa: BLE001
                    pass
            if progress:
                progress(i + 1, len(tracks), t)
        _keep(TRACES, known)
        _keep(BEFORE, before)
        return n


# ======================================================================================
# Serato : une caisse par style, par playlist et par set
# ======================================================================================
def to_crates(groups: list, folder: Path) -> int:
    """`groups` : [(famille, [(nom, morceaux)])]. Seules nos caisses (« MusicSorter… ») sont remplacées."""
    sub, done = Path(folder) / "Subcrates", set()

    def put(names: list[str], tracks: list) -> None:
        f = sub / ("%%".join(safe_component(x).replace("%%", "%") for x in names) + ".crate")
        k, stem = 2, f.stem
        while f.name.lower() in done:
            f, k = f.with_name(f"{stem} ({k}).crate"), k + 1
        done.add(f.name.lower())
        _put(f, serato.crate(t.path for t in tracks))
    put([APP_NAME], [])
    n = 0
    for family, lists in groups:
        if lists:
            put([APP_NAME, family], [])
        for name, tracks in lists:
            put([APP_NAME, family, name], tracks)
            n += 1
    for old in sub.glob(f"{APP_NAME}%%*.crate"):
        if old.stem.split("%%")[1] in FAMILIES and old.name.lower() not in done:
            old.unlink(missing_ok=True)
    return n


# ======================================================================================
# Traktor : une collection et des playlists (NML), à importer
# ======================================================================================
_KEYS = {k: i for i, k in enumerate(("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"))}
_SAME = {"C#": "Db", "D#": "Eb", "F#": "Gb", "G#": "Ab", "A#": "Bb", "Cb": "B", "B#": "C", "E#": "F", "Fb": "E"}


def traktor_key(key: str) -> int:
    """0 à 11 : do majeur à si majeur ; 12 à 23 : les mineures. -1 : inconnue."""
    k = (key or "").strip()
    minor = k.endswith("m")
    k = k[:-1] if minor else k
    i = _KEYS.get(_SAME.get(k, k), -1)
    return i + 12 * minor if i >= 0 else -1


def volume_id(drive: str) -> str:
    """Le numéro du disque, comme Traktor l'écrit."""
    if sys.platform.startswith("win") and drive:
        try:
            import ctypes
            n = ctypes.c_uint32()
            if ctypes.windll.kernel32.GetVolumeInformationW(drive + "\\", None, 0, ctypes.byref(n), None, None, None, 0):
                return f"{n.value:08x}"
        except (OSError, AttributeError):
            pass
    return ""


def _spot(p) -> tuple[str, str, str]:
    """(disque, dossier, fichier) : « D: », « /:Musique/:Trance/: », « Titre.mp3 »."""
    drive, rest = os.path.splitdrive(os.path.abspath(str(p)))
    parts = [x for x in rest.replace("\\", "/").split("/") if x]
    return drive, "/:" + "".join(x + "/:" for x in parts[:-1]), parts[-1]


def _day(s: str) -> str:
    d = (s or "")[:10].split("-")
    return "/".join(str(int(x)) for x in d) if len(d) == 3 and all(x.isdigit() for x in d) else ""


def _entry(t: Track, opts: dict, serial: str) -> ET.Element:
    drive, folder, name = _spot(t.path)
    now = time.localtime(t.mtime or None)
    e = ET.Element("ENTRY", {"MODIFIED_DATE": f"{now.tm_year}/{now.tm_mon}/{now.tm_mday}", "MODIFIED_TIME": str(now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec),
                             "TITLE": _tidy(t.title) or Path(t.path).stem, "ARTIST": _tidy(t.artist)})
    ET.SubElement(e, "LOCATION", {"DIR": folder, "FILE": name, "VOLUME": drive, "VOLUMEID": serial})
    if t.album or t.tracknumber:
        ET.SubElement(e, "ALBUM", {**({"TRACK": str(t.tracknumber)} if t.tracknumber else {}), "TITLE": _tidy(t.album)})
    ET.SubElement(e, "MODIFICATION_INFO", {"AUTHOR_TYPE": "user"})
    info = {"BITRATE": str(t.bitrate * 1000) if t.bitrate else "", "GENRE": _tidy(t.genre), "LABEL": _tidy(t.label), "COMMENT": _tidy(t.comment), "REMIXER": _tidy(t.remixer),
            "MIX": _tidy(t.mix), "KEY": t.key, "PLAYTIME": str(int(t.duration)) if t.duration else "", "PLAYTIME_FLOAT": f"{t.duration:.6f}" if t.duration else "",
            "RANKING": str(t.rating * 51) if t.rating else "", "IMPORT_DATE": _day(getattr(t, "_added", "")), "RELEASE_DATE": f"{t.year}/1/1" if str(t.year).isdigit() else "",
            "FILESIZE": str(t.size // 1024) if t.size else ""}
    ET.SubElement(e, "INFO", {k: v for k, v in info.items() if v})
    marks, grid = later(marks_of(t, opts), grid_of(t, opts), mp3.to_whole(t.path))
    bpm = grid["bpm"] if grid else t.bpm
    if bpm:
        ET.SubElement(e, "TEMPO", {"BPM": f"{bpm:.6f}", "BPM_QUALITY": "100.000000"})
    k = traktor_key(t.key)
    if k >= 0:
        ET.SubElement(e, "MUSICAL_KEY", {"VALUE": str(k)})

    def cue(name: str, kind: int, pos: float, long: float = 0.0, pad: int = -1) -> ET.Element:
        return ET.SubElement(e, "CUE_V2", {"NAME": _tidy(name) or "n.n.", "DISPL_ORDER": "0", "TYPE": str(kind), "START": f"{pos * 1000:.6f}",
                                           "LEN": f"{long * 1000:.6f}", "REPEATS": "-1", "HOTCUE": str(pad)})
    if grid:
        ET.SubElement(cue("AutoGrid", 4, grid["pos"]), "GRID", {"BPM": f"{grid['bpm']:.6f}"})
    on = {id(m): i for i, m in serato.pads(marks)[0]}                      # (les huit pads, comme pour Serato)
    for m in marks:
        cue(m["name"], 5 if m["end"] else 0, m["pos"], m["end"] - m["pos"] if m["end"] else 0.0, on.get(id(m), -1))
    return e


def _nml(entries: list, lists: list[tuple[str, list]]) -> bytes:
    root = ET.Element("NML", {"VERSION": "19"})
    ET.SubElement(root, "HEAD", {"COMPANY": "www.native-instruments.com", "PROGRAM": "Traktor"})
    ET.SubElement(root, "MUSICFOLDERS")
    c = ET.SubElement(root, "COLLECTION", {"ENTRIES": str(len(entries))})
    c.extend(entries)
    ET.SubElement(root, "SETS", {"ENTRIES": "0"})
    top = ET.SubElement(ET.SubElement(root, "PLAYLISTS"), "NODE", {"TYPE": "FOLDER", "NAME": "$ROOT"})
    sub = ET.SubElement(top, "SUBNODES", {"COUNT": str(len(lists))})
    for name, tracks in lists:
        pl = ET.SubElement(ET.SubElement(sub, "NODE", {"TYPE": "PLAYLIST", "NAME": _tidy(name)}), "PLAYLIST", {"ENTRIES": str(len(tracks)), "TYPE": "LIST"})
        for t in tracks:
            ET.SubElement(ET.SubElement(pl, "ENTRY"), "PRIMARYKEY", {"TYPE": "TRACK", "KEY": "".join(_spot(t.path))})
    ET.SubElement(root, "INDEXING")
    return b'<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n' + ET.tostring(root, encoding="utf-8", short_empty_elements=False)


def to_traktor(groups: list, tracks: list[Track], root: Path, opts: dict, stop=None, progress=None) -> tuple[Path, int]:
    """`_Traktor/MusicSorter.nml` (toute la collection) et une playlist par fichier, avec ses morceaux et leurs repères."""
    d = Path(root) / TRAKTOR_DIR
    serial = volume_id(os.path.splitdrive(os.path.abspath(str(root)))[0])
    made: dict[int, ET.Element] = {}
    for i, t in enumerate(tracks):
        if stop is not None and stop.is_set():
            return d, 0
        made[id(t)] = _entry(t, opts, serial)
        if progress:
            progress(i + 1, len(tracks), t)
    _put(d / f"{APP_NAME}.nml", _nml([made[id(t)] for t in tracks], []))
    done, n = set(), 0
    for family, lists in groups:
        for name, ts in lists:
            f, k = d / "Playlists" / f"{safe_component(f'{family} - {name}')}.nml", 2
            while f.name.lower() in done:
                f, k = f.with_name(f"{safe_component(f'{family} - {name}')} ({k}).nml"), k + 1
            done.add(f.name.lower())
            _put(f, _nml([made[id(t)] for t in ts], [(name, ts)]))
            n += 1
    for old in (d / "Playlists").glob("*.nml"):
        if old.name.lower() not in done:
            old.unlink(missing_ok=True)
    return d, n


def traktor_found() -> bool:
    d = Path.home() / "Documents" / "Native Instruments"
    try:
        return any(x.name.lower().startswith("traktor") for x in d.iterdir()) if d.is_dir() else False
    except OSError:
        return False


# ======================================================================================
# VirtualDJ : des listes toutes prêtes ; les repères, il les lit dans les fichiers
# ======================================================================================
def virtualdj_home() -> Path | None:
    out = []
    if sys.platform.startswith("win"):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\VirtualDJ") as k:
                out.append(Path(winreg.QueryValueEx(k, "HomeFolder")[0]))
        except OSError:
            pass
        if os.environ.get("LOCALAPPDATA"):
            out.append(Path(os.environ["LOCALAPPDATA"]) / "VirtualDJ")
    out += [Path.home() / "Documents" / "VirtualDJ"]
    return next((d for d in out if str(d) and d.is_dir() and ((d / "database.xml").exists() or (d / "settings.xml").exists() or (d / "MyLists").is_dir())), None)


def _songs(tracks: list) -> bytes:
    root = ET.Element("VirtualFolder", {"noDuplicates": "no", "singleDrive": "no", "ordered": "yes"})
    for i, t in enumerate(tracks):
        a = {"path": os.path.abspath(str(t.path)), "size": str(t.size or ""), "artist": _tidy(t.artist), "title": _tidy(t.title), "songlength": f"{t.duration:.1f}" if t.duration else "",
             "bpm": f"{t.bpm:.1f}" if t.bpm else "", "key": t.key}
        ET.SubElement(root, "song", {**{k: v for k, v in a.items() if v}, "idx": str(i)})
    ET.indent(root, "\t")
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8") + b"\n"


def to_virtualdj(groups: list, home: Path) -> int:
    """« MyLists/MusicSorter », et dedans une liste par style, par playlist et par set."""
    top, n = Path(home) / "MyLists", 0
    mine = top / f"{APP_NAME}.subfolders"
    if not (top / f"{APP_NAME}.vdjfolder").exists():
        _put(top / f"{APP_NAME}.vdjfolder", _songs([]))
    for family, lists in groups:
        sub, done = mine / f"{family}.subfolders", set()
        if lists:
            _put(mine / f"{family}.vdjfolder", _songs([]))
        for name, tracks in lists:
            f, k = sub / f"{safe_component(name)}.vdjfolder", 2
            while f.name.lower() in done:
                f, k = f.with_name(f"{safe_component(name)} ({k}).vdjfolder"), k + 1
            done.add(f.name.lower())
            _put(f, _songs(tracks))
            n += 1
        for old in sub.glob("*.vdjfolder"):
            if old.name.lower() not in done:
                old.unlink(missing_ok=True)
    return n
