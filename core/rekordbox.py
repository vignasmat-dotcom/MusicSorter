"""Compatibilité rekordbox (AlphaTheta, anciennement Pioneer DJ).

- Lecture d'une collection exportée par rekordbox (Fichier > Exporter la collection au format xml) :
  BPM, tonalité, genre, couleur, note, commentaires, grilles de tempo et cues sont repris.
- Export d'un fichier rekordbox.xml à importer dans rekordbox : toute la bibliothèque rangée,
  avec ses attributs, les cues/grilles conservés, et des playlists prêtes (genres, Camelot,
  tempo, énergie, couleurs, arborescence des dossiers).

Format : https://rekordbox.com/en/support/developer/ (DJ_PLAYLISTS version 1.0.0).
"""
from __future__ import annotations

import json
import re
import sys
import time
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, unquote

from . import keys
from . import mp3
from .config import APP_NAME, ASIDE, DOUBTS_DIR, PLAYLISTS_DIR, VERSION
from .model import Track
from .textutil import strip_accents


def _alpha(s: str) -> str:
    return strip_accents(str(s)).lower()

# Couleurs de rekordbox (valeur de l'attribut Colour)
COLOURS = {
    "Rose": 0xFF007F, "Rouge": 0xFF0000, "Orange": 0xFFA500, "Jaune": 0xFFFF00,
    "Vert": 0x00FF00, "Turquoise": 0x25FDE9, "Bleu": 0x0000FF, "Violet": 0x660099,
}
COLOUR_NAMES = list(COLOURS)

# Formats lus par rekordbox (OGG, Opus et WMA ne le sont pas)
KINDS = {".mp3": "MP3 File", ".m4a": "M4A File", ".mp4": "M4A File", ".wav": "WAV File",
         ".aif": "AIFF File", ".aiff": "AIFF File", ".flac": "FLAC File"}

ENERGY_COLOURS = {1: "Bleu", 2: "Bleu", 3: "Turquoise", 4: "Vert", 5: "Vert", 6: "Jaune",
                  7: "Orange", 8: "Rouge", 9: "Rouge", 10: "Rose"}


# ======================================================================================
# Conversions
# ======================================================================================
def stars_from_rating(v) -> int:
    try:
        return max(0, min(5, round(int(v) / 51)))
    except (TypeError, ValueError):
        return 0


def rating_from_stars(n) -> int:
    return max(0, min(5, int(n or 0))) * 51


def colour_name(value) -> str:
    """« 0xFF0000 » -> « Rouge » (couleur la plus proche pour une valeur personnalisée)."""
    s = str(value or "").strip()
    if not s:
        return ""
    try:
        n = int(s, 16) if s.lower().startswith("0x") else int(s)
    except ValueError:
        return ""
    for name, v in COLOURS.items():
        if v == n:
            return name
    r, g, b = (n >> 16) & 255, (n >> 8) & 255, n & 255
    return min(COLOURS, key=lambda k: ((COLOURS[k] >> 16 & 255) - r) ** 2 +
               ((COLOURS[k] >> 8 & 255) - g) ** 2 + ((COLOURS[k] & 255) - b) ** 2)


def colour_value(name: str) -> str:
    v = COLOURS.get(name)
    return f"0x{v:06X}" if v is not None else ""


def location_to_path(loc: str) -> str:
    """« file://localhost/C:/Music/A%20B.mp3 » -> « C:/Music/A B.mp3 »."""
    s = loc or ""
    for prefix in ("file://localhost/", "file:///", "file://"):
        if s.startswith(prefix):
            s = s[len(prefix):]
            break
    s = unquote(s)
    if re.match(r"^[A-Za-z]:[/\\]", s):
        return s
    return "/" + s.lstrip("/")


def path_to_location(p) -> str:
    s = Path(p).resolve().as_posix()
    enc = quote(unicodedata.normalize("NFC", s), safe="/:")
    return "file://localhost" + (enc if enc.startswith("/") else "/" + enc)


def path_key(p) -> str:
    s = unicodedata.normalize("NFC", str(p).replace("\\", "/")).rstrip("/")
    if re.match(r"^[A-Za-z]:/", s) or sys.platform in ("win32", "darwin"):
        s = s.lower()
    return s


def tonality(key: str, notation: str, classic_names: dict | None = None) -> str:
    p = keys.parse(key)
    if not p:
        return ""
    if notation == "camelot":
        return keys.camelot(*p)
    return (classic_names or {}).get(p) or keys.name(*p)


# ======================================================================================
# Mix / remixeur / énergie dans le titre et les commentaires
# ======================================================================================
_MIX_RE = re.compile(r"[\(\[]\s*([^()\[\]]*?\b(?:mix|remix|edit|rework|bootleg|dub|version|vip|flip|"
                     r"remaster(?:ed)?|re-?edit)\b[^()\[\]]*)[\)\]]", re.I)
_NOT_REMIXER = re.compile(r"^(original|extended|radio|club|instrumental|vocal|short|long|main|clean|"
                          r"dirty|album|single|acapella|a cappella|dub|edit|the)$", re.I)


def split_mix(title: str) -> tuple[str, str]:
    """« Song (Fisher Remix) » -> (« Fisher Remix », « Fisher »)."""
    found = _MIX_RE.findall(title or "")
    if not found:
        return "", ""
    mix = found[-1].strip()
    m = re.match(r"(.+?)\s+(?:remix|rework|bootleg|flip|re-?edit|edit|vip|dub)\b", mix, re.I)
    remixer = ""
    if m and not _NOT_REMIXER.match(m.group(1).strip()):
        remixer = m.group(1).strip()
    return mix, remixer


_ENERGY_RE = re.compile(r"\benergy\s*[:\-]?\s*(\d{1,2})\b", re.I)
_PREFIX_RE = re.compile(r"^\s*0?\d{1,2}[AB](?:\s*-\s*\d{2,3}(?:[.,]\d+)?\s*BPM)?"
                        r"(?:\s*-\s*Energy\s*\d{1,2})?(?:\s*-\s*(?:Joyeux|Sombre|Agressif|Planant)\b)?\s*(?:\|\s*)?", re.I)


def energy_from_comment(comment: str) -> int:
    m = _ENERGY_RE.search(comment or "")
    if m and 1 <= int(m.group(1)) <= 10:
        return int(m.group(1))
    return 0


def make_comment(t: Track, mode: str) -> str:
    """Commentaire façon Mixed In Key (« 8A - Energy 6 »), en gardant le texte existant."""
    base = _PREFIX_RE.sub("", t.comment or "").strip()
    if mode == "none" or not t.camelot:
        return t.comment
    parts = [t.camelot]
    if mode == "camelot_bpm_energy" and t.bpm:
        parts.append(f"{int(round(t.bpm))} BPM")
    if t.energy:
        parts.append(f"Energy {t.energy}")
    if mode == "camelot_energy_mood" and t.mood:
        parts.append(t.mood)
    prefix = " - ".join(parts)
    return f"{prefix} | {base}" if base else prefix


def dj_attributes(t: Track, s, genre_colours: dict) -> None:
    """Calcule mix/remixeur, couleur et commentaire selon les réglages (idempotent)."""
    if not t.mix:
        t.mix, rmx = split_mix(t.title)
        if rmx and not t.remixer:
            t.remixer = rmx
    if not t.color_locked and (s.replace_colors or not t.rb_color):
        if s.color_mode == "energy":
            t.color = ENERGY_COLOURS.get(t.energy, "") if t.energy else t.rb_color
        elif s.color_mode == "genre":
            t.color = genre_colours.get(t.genre, "") or t.rb_color
        else:
            t.color = t.rb_color
    if s.comment_mode != "none" and not t.comment_locked:
        t.comment = make_comment(t, s.comment_mode)
    t._labels_in_comment = bool(getattr(s, "labels_in_comment", False))   # type: ignore[attr-defined]
    t._note_in_comment = bool(getattr(s, "notes_in_comment", False))      # type: ignore[attr-defined]


# ======================================================================================
# Lecture d'une collection rekordbox
# ======================================================================================
class RekordboxCollection:
    def __init__(self, path):
        self.path = Path(path)
        self.by_path: dict[str, dict] = {}
        self.by_name_size: dict[tuple, dict] = {}
        self.classic_names: dict[tuple, str] = {}
        self.uses_camelot = False
        root = ET.parse(self.path).getroot()
        if root.tag != "DJ_PLAYLISTS":
            raise ValueError("Ce fichier n'est pas une collection rekordbox (DJ_PLAYLISTS attendu).")
        camelot = classic = 0
        coll = root.find("COLLECTION")
        for el in (coll.findall("TRACK") if coll is not None else []):
            loc = el.get("Location", "")
            if not loc:
                continue
            p = location_to_path(loc)
            entry = {"attrs": dict(el.attrib),
                     "tempo": [dict(c.attrib) for c in el.findall("TEMPO")],
                     "marks": [dict(c.attrib) for c in el.findall("POSITION_MARK")],
                     "path": p}
            self.by_path[path_key(p)] = entry
            self.by_name_size.setdefault((Path(p).name.lower(), el.get("Size", "")), entry)
            ton = (el.get("Tonality") or "").strip()
            if ton:
                if re.fullmatch(r"0?\d{1,2}[ABab]", ton):
                    camelot += 1
                else:
                    pk = keys.parse(ton)
                    if pk:
                        classic += 1
                        self.classic_names.setdefault(pk, ton)
        self.uses_camelot = camelot > classic

    def __len__(self) -> int:
        return len(self.by_path)

    def find(self, path, size: int | None = None) -> dict | None:
        e = self.by_path.get(path_key(path))
        if e is None and size:
            e = self.by_name_size.get((Path(path).name.lower(), str(size)))
        return e

    def notation(self, setting: str) -> str:
        if setting in ("classic", "camelot"):
            return setting
        return "camelot" if self.uses_camelot else "classic"


def apply_entry(t: Track, entry: dict) -> None:
    """Reprend dans `t` ce que le DJ a dans rekordbox (prioritaire sur les tags du fichier :
    rekordbox n'écrit pas ses modifications dans les fichiers)."""
    a = entry.get("attrs", {})

    def g(k):
        return (a.get(k) or "").strip()

    for field_name, attr in (("title", "Name"), ("artist", "Artist"), ("album", "Album"),
                             ("composer", "Composer"), ("grouping", "Grouping"),
                             ("comment", "Comments"), ("remixer", "Remixer"), ("label", "Label"),
                             ("mix", "Mix")):
        if g(attr):
            setattr(t, field_name, g(attr))
            if field_name in t.existing or field_name in ("title", "artist", "album", "label"):
                t.existing[field_name] = g(attr)
    if g("Genre"):
        t.existing["rb_genre"] = g("Genre")
    if g("Year") and g("Year") not in ("0", "0000"):
        t.year = g("Year")[:4]
        t.existing["year"] = t.year
    for field_name, attr in (("tracknumber", "TrackNumber"), ("discnumber", "DiscNumber")):
        if g(attr).isdigit() and int(g(attr)):
            setattr(t, field_name, int(g(attr)))
    try:
        bpm = float(g("AverageBpm") or 0)
    except ValueError:
        bpm = 0.0
    if bpm > 0:
        t.bpm = bpm
        t.existing["bpm"] = bpm
    pk = keys.parse(g("Tonality"))
    if pk:
        t.key = keys.name(*pk)
        t.existing["key"] = t.key
    t.rating = stars_from_rating(g("Rating"))
    t.rb_color = colour_name(g("Colour"))
    t.color = t.rb_color
    e = energy_from_comment(t.comment)
    if e:
        t.energy = e
    t.rb = {"tempo": entry.get("tempo") or [], "marks": entry.get("marks") or [],
            "DateAdded": g("DateAdded"), "PlayCount": g("PlayCount"), "LastPlayed": g("LastPlayed")}
    t.add_source("rekordbox")


# ======================================================================================
# Export
# ======================================================================================
def _norm_path(p) -> str:
    try:
        p = Path(p).resolve()
    except OSError:
        p = Path(p)
    return unicodedata.normalize("NFC", str(p)).lower() if sys.platform.startswith(("win", "darwin")) \
        else unicodedata.normalize("NFC", str(p))


def _unique_name(name: str, used: set) -> str:
    base, i, out = name, 2, name
    while out.lower() in used:
        out = f"{base} ({i})"
        i += 1
    used.add(out.lower())
    return out


def _folder(parent: ET.Element, name: str, used: set) -> ET.Element:
    return ET.SubElement(parent, "NODE", Type="0", Name=_unique_name(name, used), Count="0")


def _playlist(parent: ET.Element, name: str, ids: list[int], used: set) -> ET.Element | None:
    if not ids:
        return None
    node = ET.SubElement(parent, "NODE", Name=_unique_name(name, used), Type="1", KeyType="0",
                         Entries=str(len(ids)))
    for i in ids:
        ET.SubElement(node, "TRACK", Key=str(i))
    return node


def _fix_counts(node: ET.Element) -> None:
    for child in node.findall("NODE"):
        _fix_counts(child)
    if node.get("Type") == "0":
        node.set("Count", str(len(node.findall("NODE"))))


def _comment(r: dict, labels: bool, notes: bool = False) -> str:
    """Commentaire, note et étiquettes (« 8A - Energy 7 | >> après Tsunami | #peak time ») : cherchables dans rekordbox."""
    from .smart import value_of
    from .tags import add_note, strip_labels
    base = strip_labels(r.get("comment") or "")
    if notes:
        base = add_note(base, r.get("artist") or "", r.get("title") or "")
    tail = " ".join(f"#{x}" for x in value_of(r, "labels")) if labels else ""
    return f"{base} | {tail}" if base and tail else base or tail


def export_xml(rows: list[dict], root: Path, out: Path, notation: str = "classic",
               classic_names: dict | None = None, log=print, style_order: list | None = None,
               cue_opts: dict | None = None, label_comments: bool = True, note_comments: bool = False) -> dict:
    """Crée le rekordbox.xml de la bibliothèque `root` à partir des lignes de la base."""
    root = Path(root)
    dj = ET.Element("DJ_PLAYLISTS", Version="1.0.0")
    ET.SubElement(dj, "PRODUCT", Name=APP_NAME, Version=VERSION, Company=APP_NAME)
    coll = ET.SubElement(dj, "COLLECTION", Entries="0")

    kept, skipped = [], 0
    for r in rows:
        rel = r.get("path") or ""
        if rel.startswith(ASIDE):
            continue
        p = root / rel
        if not p.exists():
            continue
        if p.suffix.lower() not in KINDS:
            skipped += 1
            continue
        kept.append((r, p))

    today = time.strftime("%Y-%m-%d")
    by_id: dict[int, dict] = {}
    for tid, (r, p) in enumerate(kept, 1):
        extra = {}
        try:
            extra = json.loads(r.get("rb_extra") or "{}") or {}
        except ValueError:
            pass
        bpm = float(r.get("bpm") or 0)
        attrs = {
            "TrackID": str(tid),
            "Name": r.get("title") or p.stem,
            "Artist": r.get("artist") or "",
            "Composer": r.get("composer") or "",
            "Album": r.get("album") or "",
            "Grouping": r.get("grouping") or "",
            "Genre": r.get("genre") or "",
            "Kind": KINDS[p.suffix.lower()],
            "Size": str(p.stat().st_size),
            "TotalTime": str(int(round(float(r.get("duration") or 0)))),
            "DiscNumber": str(int(r.get("discnumber") or 0)),
            "TrackNumber": str(int(r.get("tracknumber") or 0)),
            "Year": str(r.get("year") or "") or "0",
            "AverageBpm": f"{bpm:.2f}",
            "DateAdded": extra.get("DateAdded") or (r.get("added_at") or today)[:10],
            "BitRate": str(int(r.get("bitrate") or 0)),
            "SampleRate": str(int(r.get("samplerate") or 0)),
            "Comments": _comment(r, label_comments, note_comments),
            "PlayCount": str(extra.get("PlayCount") or 0),
            "Rating": str(rating_from_stars(r.get("rating") or 0)),
            "Location": path_to_location(p),
            "Remixer": r.get("remixer") or "",
            "Tonality": tonality(r.get("key") or "", notation, classic_names),
            "Label": r.get("label") or "",
            "Mix": r.get("mix") or "",
        }
        if extra.get("LastPlayed"):
            attrs["LastPlayed"] = extra["LastPlayed"]
        if r.get("color") in COLOURS:
            attrs["Colour"] = colour_value(r["color"])
        el = ET.SubElement(coll, "TRACK", attrs)
        # Grille de tempo et cues repris de rekordbox : rien n'est perdu en réorganisant
        opts = cue_opts or {}
        try:
            cues = json.loads(r.get("cues") or "[]") or []
        except (ValueError, TypeError):
            cues = []
        late = mp3.to_rekordbox(p)                  # (sur un MP3, rekordbox compte 25 à 51 ms de plus que nous)
        tempo = extra.get("tempo") or []
        for t in tempo:
            ET.SubElement(el, "TEMPO", {k: str(v) for k, v in t.items()})
        if not tempo and opts.get("grid") and cues:  # grille trouvée par l'analyse (si demandée)
            from .structure import grid_of
            g = grid_of(cues)
            if g and g.get("bpm"):
                ET.SubElement(el, "TEMPO", {"Inizio": f"{float(g['pos']) + late:.3f}",
                                            "Bpm": f"{float(g['bpm']):.2f}", "Metro": "4/4",
                                            "Battito": str(int(g.get("beat") or 1))})
        marks = extra.get("marks") or []
        if not marks and cues:                     # repères automatiques (si aucun cue rekordbox)
            try:
                from .structure import rekordbox_marks
                marks = rekordbox_marks(cues, opts.get("kinds"), opts.get("hot", True),
                                        opts.get("loop_beats", 0), opts.get("auto", True), late)
            except (ValueError, TypeError, KeyError):
                marks = []
        for m in marks:
            ET.SubElement(el, "POSITION_MARK", {k: str(v) for k, v in m.items()})
        by_id[tid] = {**r, "_abs": p, "_bpm": bpm}
    coll.set("Entries", str(len(by_id)))

    # ---------------------------------------------------------------- playlists
    pls = ET.SubElement(dj, "PLAYLISTS")
    top = ET.SubElement(pls, "NODE", Type="0", Name="ROOT", Count="1")
    main = _folder(top, APP_NAME, set())
    used_main: set = set()

    def sort_ids(ids, key):
        return sorted(ids, key=lambda i: key(by_id[i]))

    def by_artist(r):
        return (_alpha(r.get("artist") or ""), _alpha(r.get("title") or ""))

    def by_tempo(r):
        return (r["_bpm"] or 999, (r.get("artist") or "").lower())

    def group(fn):
        out: dict = {}
        for i, r in by_id.items():
            k = fn(r)
            if k:
                out.setdefault(k, []).append(i)
        return out

    # Sets créés avec le générateur (fichiers « Set - … .m3u8 »)
    sets = sorted((root / PLAYLISTS_DIR).glob("Set - *.m3u8")) if (root / PLAYLISTS_DIR).exists() else []
    if sets:
        index = {_norm_path(r["_abs"]): i for i, r in by_id.items()}
        f = _folder(main, "Sets", used_main)
        used_sets: set = set()
        for m3u in sets:
            ids = []
            try:
                lines = m3u.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            for line in lines:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                q = Path(line)
                i = index.get(_norm_path(q if q.is_absolute() else m3u.parent / q))
                if i:
                    ids.append(i)
            _playlist(f, m3u.stem[6:] or m3u.stem, ids, used_sets)

    # Playlists intelligentes
    from . import smart
    items = smart.load_all()
    if items:
        f = _folder(main, "Playlists intelligentes", used_main)
        used_smart: set = set()
        for pl in items:
            wanted = smart.select(pl, [{**r, "_id": i} for i, r in by_id.items()])
            _playlist(f, pl["name"], [r["_id"] for r in wanted], used_smart)

    f = _folder(main, "Styles", used_main)
    used: set = set()
    rank = {g: i for i, g in enumerate(style_order or [])}
    for g, ids in sorted(group(lambda r: DOUBTS_DIR if r.get("doubt") else r.get("genre")).items(),
                         key=lambda x: (rank.get(x[0], len(rank)), _alpha(x[0]))):     # ton ordre des styles
        _playlist(f, g, sort_ids(ids, by_artist), used)

    f = _folder(main, "Artistes", used_main)
    used = set()
    for a, ids in sorted(group(lambda r: r.get("main_artist") or None).items(), key=lambda x: _alpha(x[0])):
        if len(ids) >= 2:
            _playlist(f, a, sort_ids(ids, by_artist), used)

    tagged: dict = {}
    for i, r in by_id.items():
        for x in smart.value_of(r, "labels"):
            tagged.setdefault(x, []).append(i)
    if tagged:
        f = _folder(main, "Étiquettes", used_main)
        used = set()
        for x in sorted(tagged, key=_alpha):
            _playlist(f, x, sort_ids(tagged[x], by_tempo), used)

    f = _folder(main, "Tonalités (Camelot)", used_main)
    used = set()

    def cam_key(c):
        return (int(c[:-1]), c[-1])
    for c, ids in sorted(group(lambda r: r.get("camelot")).items(), key=lambda x: cam_key(x[0])):
        k = by_id[ids[0]].get("key") or ""
        name = f"{int(c[:-1]):02d}{c[-1]}" + (f" - {tonality(k, 'classic', classic_names)}" if k else "")
        _playlist(f, name, sort_ids(ids, by_tempo), used)

    f = _folder(main, "Tempo (BPM)", used_main)
    used = set()
    for b, ids in sorted(group(lambda r: int(r["_bpm"]) // 10 * 10 if r["_bpm"] else None).items()):
        _playlist(f, f"{b:03d}-{b + 9:03d} BPM", sort_ids(ids, by_tempo), used)

    f = _folder(main, "Énergie", used_main)
    used = set()
    for e, ids in sorted(group(lambda r: int(r.get("energy") or 0) or None).items()):
        _playlist(f, f"Énergie {e:02d}", sort_ids(ids, by_tempo), used)

    f = _folder(main, "Couleurs", used_main)
    used = set()
    for c in COLOUR_NAMES:
        ids = [i for i, r in by_id.items() if r.get("color") == c]
        _playlist(f, c, sort_ids(ids, by_tempo), used)

    f = _folder(main, "Notes", used_main)
    used = set()
    for n in range(5, 0, -1):
        ids = [i for i, r in by_id.items() if int(r.get("rating") or 0) == n]
        _playlist(f, "★" * n, sort_ids(ids, by_artist), used)

    # Arborescence des dossiers : un dossier rekordbox par dossier, une playlist par dossier de morceaux
    f = _folder(main, "Dossiers", used_main)
    tree: dict = {}
    for i, r in by_id.items():
        parts = Path(r["path"]).parts[:-1]
        node = tree
        for part in parts:
            node = node.setdefault(part, {})
        node.setdefault("__ids__", []).append(i)

    def track_order(r):
        return (int(r.get("discnumber") or 0), int(r.get("tracknumber") or 0), (r.get("title") or "").lower())

    def build(parent, node, used_level):
        for name in sorted((k for k in node if k != "__ids__"), key=_alpha):
            child = node[name]
            subdirs = [k for k in child if k != "__ids__"]
            ids = sort_ids(child.get("__ids__", []), track_order)
            if subdirs:
                fol = _folder(parent, name, used_level)
                inner: set = set()
                if ids:
                    _playlist(fol, f"{name} (titres)", ids, inner)
                build(fol, child, inner)
            else:
                _playlist(parent, name, ids, used_level)
    root_ids = tree.get("__ids__", [])
    used = set()
    if root_ids:
        _playlist(f, "Racine", sort_ids(root_ids, track_order), used)
    build(f, tree, used)

    # Retire les dossiers vides puis met à jour les compteurs
    for parent in list(main.iter("NODE")):
        for child in list(parent.findall("NODE")):
            if child.get("Type") == "0" and not list(child.iter("TRACK")):
                parent.remove(child)
    _fix_counts(top)

    ET.indent(dj, space="  ")
    out = Path(out)
    tmp = out.with_suffix(".tmp")
    with open(tmp, "wb") as fh:
        fh.write(b'<?xml version="1.0" encoding="UTF-8"?>\n')
        ET.ElementTree(dj).write(fh, encoding="utf-8", xml_declaration=False)
        fh.write(b"\n")
    tmp.replace(out)
    playlists = sum(1 for n in dj.iter("NODE") if n.get("Type") == "1")
    stats = {"morceaux": len(by_id), "playlists": playlists, "ignorés": skipped}
    if skipped:
        log(f"rekordbox : {skipped} fichier(s) OGG/Opus non exporté(s) (format non lu par rekordbox).")
    return stats


IMPORT_HELP = """Importer dans rekordbox (version 6 ou 7) :

1. Préférences › Affichage › Disposition : coche « rekordbox xml ».
2. Préférences › Avancé › Base de données › rekordbox xml ›
   « Bibliothèque importée » : choisis le fichier rekordbox.xml
   (il se trouve dans le dossier de ta bibliothèque rangée).
3. Dans l'arborescence à gauche, ouvre « rekordbox xml » :
   • clic droit sur le dossier « MusicSorter » › Importer la playlist
     (les morceaux, couleurs, notes, commentaires, cues et grilles
     sont ajoutés à ta collection) ;
   • ou sélectionne des morceaux › clic droit › Importer dans la collection.

Après un rangement en mode « Déplacer », les anciennes entrées de
rekordbox pointent vers des fichiers qui n'existent plus : affiche les
fichiers manquants dans la collection et supprime-les (les nouvelles
entrées importées gardent les cues)."""
