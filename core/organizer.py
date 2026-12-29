"""Calcul des dossiers de destination à partir d'un modèle, et détection des doublons."""
from __future__ import annotations

import re
from pathlib import Path

from . import artists as A, files, samesound
from .config import DOUBTS_DIR, DUPLICATES_DIR, OTHER_ARTISTS
from .model import ST_DONE, ST_DUP_DONE, ST_DUPLICATE, ST_ERROR, ST_READY, ST_UNCHANGED, Track
from .textutil import norm_keep_version, safe_component, safe_value, strip_accents
from . import versions, voix

DEFAULTS = {
    "genre": "Inconnu", "style": "Inconnu", "genre_raw": "Inconnu", "artist": "Artiste inconnu",
    "main_artist": "Artiste inconnu",
    "albumartist": "Artiste inconnu", "album": "Sans album", "title": "Sans titre",
    "year": "Année inconnue", "decade": "Décennie inconnue", "key": "Tonalité inconnue",
    "key_fr": "Tonalité inconnue", "camelot": "Tonalité inconnue", "bpm": "BPM inconnu",
    "bpm_range": "BPM inconnu", "initial": "#", "label": "Label inconnu",
    "tracknumber": "", "discnumber": "", "ext": "", "energy": "Énergie inconnue",
    "mood": "Ambiance inconnue", "voice": "Voix inconnue",
    "color": "Sans couleur", "rating": "Sans note", "remixer": "", "mix": "", "version": "Original",
}

_TOKEN = re.compile(r"\{(\w+)(?::(\d+))?\}")
_GROUP = re.compile(r"\[([^\[\]]*)\]")


def field_values(t: Track, unknown_genre: str = "Inconnu") -> dict[str, object]:
    year = t.year if t.year and t.year.isdigit() else ""
    bpm = int(round(t.bpm)) if t.bpm else 0
    artist_for_initial = strip_accents(t.albumartist or t.artist or "")
    artist_for_initial = re.sub(r"^(the|les|le|la|l')\s+", "", artist_for_initial, flags=re.I)
    first = next((c for c in artist_for_initial if c.isalnum()), "")
    initial = first.upper() if first.isalpha() else ("0-9" if first else "")
    multi_disc = (t.disctotal or 0) > 1 or (t.discnumber or 0) > 1
    return {
        "genre": t.genre or unknown_genre,
        "style": t.genre or unknown_genre,
        "genre_raw": t.genre_raw,
        "artist": t.artist,
        "main_artist": getattr(t, "_artist_folder", "") or main_artist(t),
        "albumartist": t.albumartist or t.artist,
        "album": t.album,
        "title": t.title or t.path.stem,
        "year": year,
        "decade": f"Années {year[:3]}0" if year else "",
        "tracknumber": t.tracknumber or "",
        "discnumber": t.discnumber if multi_disc else "",
        "key": t.key,
        "key_fr": t.key_fr,
        "camelot": t.camelot,
        "bpm": bpm or "",
        "bpm_range": f"{bpm // 10 * 10}-{bpm // 10 * 10 + 9} BPM" if bpm else "",
        "initial": initial,
        "label": t.label,
        "energy": t.energy or "",
        "mood": t.mood,
        "voice": voix.of_track(t),
        "color": t.color,
        "rating": f"{t.rating} étoile{'s' if t.rating > 1 else ''}" if t.rating else "",
        "remixer": t.remixer,
        "mix": t.mix,
        "version": versions.of_track(t),
        "ext": t.ext.lstrip("."),
    }


def _fmt(value, width: str | None) -> str:
    if width and str(value).isdigit():
        return f"{int(value):0{int(width)}d}"
    return safe_value(str(value))


def render(template: str, t: Track, unknown_genre: str = "Inconnu", version_folders: bool = False,
           version_plain: str = "") -> Path:
    """Chemin relatif (avec extension) d'un morceau selon le modèle.

    `version_folders` : ajoute un sous-dossier de version (Extended, Remix…) juste après le
    dossier du style ; `version_plain` : sous-dossier des morceaux sans version particulière
    (vide = directement dans le dossier du style)."""
    vals = field_values(t, unknown_genre)

    def sub_tokens(text: str, use_defaults: bool) -> str | None:
        missing = False

        def rep(m):
            nonlocal missing
            v = vals.get(m.group(1), "")
            if v in ("", None, 0):
                if not use_defaults:
                    missing = True
                    return ""
                v = DEFAULTS.get(m.group(1), "")
            return _fmt(v, m.group(2))
        out = _TOKEN.sub(rep, text)
        return None if missing else out

    parts = []
    style_idx = None
    comps = template.replace("\\", "/").split("/")
    for n, raw in enumerate(comps):
        comp = _GROUP.sub(lambda g: sub_tokens(g.group(1), False) or "", raw)
        comp = sub_tokens(comp, True) or ""
        comp = re.sub(r"\s{2,}", " ", comp).strip(" -")
        if comp:
            parts.append(safe_component(comp))
            if style_idx is None and n < len(comps) - 1 and re.search(r"\{(?:style|genre)\b", raw):
                style_idx = len(parts) - 1
    if not parts:
        parts = [safe_component(t.path.stem)]
    if version_folders and "{version" not in template:
        sub = versions.folder_for(t, version_plain)
        if sub:
            at = style_idx + 1 if style_idx is not None else (1 if len(parts) > 1 else 0)
            parts.insert(at, safe_component(sub))
    parts[-1] = parts[-1] + t.ext
    return Path(*parts)


def _render_kept(template: str, t: Track, *how) -> Path:
    """render(), sans refaire le calcul quand rien de ce qui compte n'a changé."""
    sig = (template, how, t.genre, t.genre_raw, t.artist, t.main_artist, getattr(t, "_artist_folder", ""), t.albumartist, t.album, t.title, str(t.path),
           t.year, t.tracknumber, t.discnumber, t.disctotal, t.key, t.bpm, t.label, t.energy, t.mood, t.voice, t.duration if t.voice else 0, t.color,
           t.rating, t.remixer, t.mix)
    memo = getattr(t, "_rel_memo", None)
    if memo is None or memo[0] != sig:
        t._rel_memo = memo = (sig, render(template, t, *how))            # type: ignore[attr-defined]
    return memo[1]


# ======================================================================================
# Dossiers d'artistes
# ======================================================================================
def main_artist(t: Track) -> str:
    """Artiste principal : « Timmy Trumpet & Savage » -> « Timmy Trumpet », « W&W » reste entier."""
    return A.primary(t.artist, t.main_artist) or t.main_artist or ""


def artist_folders(tracks: list[Track], dest_root: Path | None = None, existing: list[dict] | None = None,
                   unknown: str = "Inconnu", minimum: int = 1) -> None:
    """Choisit le dossier d'artiste de chaque morceau : une seule écriture par artiste (« Tiesto »,
    « TIËSTO » et « Tiësto » vont ensemble), en gardant celle des dossiers déjà créés. Les artistes
    qui ont moins de `minimum` morceaux partagent le dossier « Autres artistes »."""
    canon = A.Canon()
    count: dict[str, int] = {}
    if dest_root is not None:
        try:
            for d in sorted(Path(dest_root).iterdir()):
                if d.is_dir() and not d.name.startswith((".", "_")) and d.name != DOUBTS_DIR:
                    canon.fix(d.name)
        except OSError:
            pass
    for r in existing or []:
        n = r.get("main_artist") or A.primary(r.get("artist") or "")
        if n:
            canon.add(n)
            count[A.key(n)] = count.get(A.key(n), 0) + 1
    names = {}
    for t in tracks:
        names[id(t)] = n = main_artist(t)
        if n:
            canon.add(n, official=bool(t.main_artist))
            if not getattr(t, "_from_library", False):
                count[A.key(n)] = count.get(A.key(n), 0) + 1
    for t in tracks:
        n = names[id(t)]
        if n and minimum > 1 and count.get(A.key(n), 0) < minimum:
            t._artist_folder = OTHER_ARTISTS                             # type: ignore[attr-defined]
        else:
            t._artist_folder = canon.get(n) if n else ""                 # type: ignore[attr-defined]


# ======================================================================================
def ruled(t: Track, rel: Path) -> Path:
    """Chemin prévu par le modèle, ou dans le dossier que tu as choisi (à la main, ou par une règle)."""
    folder = t.folder or (getattr(t, "_ruled", None) or {}).get("folder")
    if folder:
        return Path(*folder.split("/")) / rel.name
    return Path(DOUBTS_DIR) / rel.name if t.doubt and len(rel.parts) > 1 else rel


def _unique(target: Path, reserved: set[str], source: Path, there: files.Listing | None = None) -> Path:
    there = there or files.Listing()
    s, ext, i = str(target), target.suffix, 2
    base, cand = s[:len(s) - len(ext)] if ext else s, s
    while True:
        k = cand.lower()
        if k not in reserved and (not there.has(cand) or files.same(cand, source)):
            reserved.add(k)
            return target if cand is s else Path(cand)
        cand = f"{base} ({i}){ext}"
        i += 1


def _inherit(best: Track, other: Track, unknown_genre: str) -> None:
    """La version gardée récupère les infos qui lui manquent chez son doublon."""
    if other.artist and (not best.artist or getattr(best, "_guess", False) and not getattr(other, "_guess", False)):
        best.artist, best.title, best.main_artist = other.artist, other.title, other.main_artist   # « track07 »
    for f in ("album", "albumartist", "year", "isrc", "label", "key"):
        if not getattr(best, f) and getattr(other, f):
            setattr(best, f, getattr(other, f))
    if not best.tracknumber and other.tracknumber:
        best.tracknumber, best.tracktotal = other.tracknumber, other.tracktotal
    if not best.discnumber and other.discnumber:
        best.discnumber, best.disctotal = other.discnumber, other.disctotal
    if not best.bpm and other.bpm:
        best.bpm = other.bpm
    if (not best.genre or best.genre == unknown_genre) and other.genre and other.genre != unknown_genre:
        best.genre, best.genre_raw = other.genre, other.genre_raw
    if not best.cover_file and not best.has_cover and other.cover_file:
        best.cover_file = other.cover_file
    best.add_source("doublon")


def dup_key(t: Track) -> str:
    return norm_keep_version(t.artist) + "|" + norm_keep_version(t.title)


def plan(tracks: list[Track], dest_root: Path, template: str, organize: bool = True,
         detect_duplicates: bool = True, existing: list[dict] | None = None,
         unknown_genre: str = "Inconnu", version_folders: bool = False,
         version_plain: str = "", artist_min: int = 1) -> list[tuple[Path, Path]]:
    """Calcule t.dest pour chaque morceau.

    `existing` : morceaux déjà présents dans la bibliothèque de destination (base SQLite).
    Renvoie la liste des déplacements à faire AVANT le tri pour les anciens fichiers
    devenus doublons (moins bonne qualité que le nouveau).
    """
    dest_root = Path(dest_root)
    there = files.Listing()                 # (chaque dossier n'est lu qu'une fois)
    reserved: set[str] = set()
    relocate: list[tuple[Path, Path]] = []
    active = [t for t in tracks
              if not t.excluded and not t.is_video and t.status not in (ST_ERROR, ST_DONE, ST_DUP_DONE)]
    for t in tracks:
        if t.is_video:
            t.dest = None                   # une vidéo n'est rangée qu'une fois convertie en MP3

    for t in active:
        t.duplicate_of = ""
        if t.status in (ST_DUPLICATE, ST_UNCHANGED):
            t.status = ST_READY

    if detect_duplicates:
        groups: dict[str, list[Track]] = {}
        for t in active:
            if t.artist and t.title:
                groups.setdefault(dup_key(t), []).append(t)
        for group in groups.values():
            clusters: list[list[Track]] = []
            for t in group:
                for c in clusters:
                    if abs(c[0].duration - t.duration) <= 4:
                        c.append(t)
                        break
                else:
                    clusters.append([t])
            for c in clusters:
                if len(c) < 2:
                    continue
                c.sort(key=lambda x: -x.quality)
                best = c[0]
                for d in c[1:]:
                    d.status = ST_DUPLICATE
                    d.duplicate_of = best.display_name
                    _inherit(best, d, unknown_genre)

        # Le même son sous un autre nom : la meilleure qualité est gardée, avec les infos de l'autre
        for c in samesound.clusters([(t.sound, t) for t in active if t.sound and t.status != ST_DUPLICATE]):
            c.sort(key=lambda x: -x.quality)
            for d in c[1:]:
                d.status = ST_DUPLICATE
                _inherit(c[0], d, unknown_genre)
            for d in c[1:]:
                d.duplicate_of = f"{c[0].display_name} (même son)"

        # Comparaison avec ce qui est déjà dans la bibliothèque
        if existing:
            heard = samesound.Index([(e["sound"], e) for e in existing if e.get("sound")])
            index: dict[str, list[dict]] = {}
            for e in existing:
                index.setdefault(e["dupkey"], []).append(e)
            for t in active:
                if t.status == ST_DUPLICATE:
                    continue
                named = [e for e in index.get(dup_key(t), []) if abs((e.get("duration") or 0) - t.duration) <= 4] if t.artist and t.title else []
                for e in named + [e for _c, e in heard.find(t.sound) if e not in named] if t.sound else named:
                    ep = dest_root / e["path"]
                    if not there.has(ep) or files.same(ep, t.path):
                        continue
                    if t.quality > (e.get("quality") or 0):
                        if not t.artist and e.get("artist"):          # même son, mais sans nom : il reprend celui d'avant
                            t.artist, t.title = e["artist"], e.get("title") or t.title
                        # Le nouveau est meilleur : l'ancien part dans _Doublons
                        target = _unique(dest_root / DUPLICATES_DIR / e["path"], reserved, ep, there)
                        relocate.append((ep, target))
                    else:
                        t.status = ST_DUPLICATE
                        t.duplicate_of = f"{e.get('artist', '')} - {e.get('title', '')} (déjà rangé{'' if e in named else ', même son'})"
                    break

    if organize and "{main_artist}" in template:
        top = template.startswith("{main_artist}")
        artist_folders(active, dest_root if top else None, existing, unknown_genre, artist_min if top else 1)
    for t in active:
        if not organize:
            t.dest = t.path
            continue
        rel = ruled(t, _render_kept(template, t, unknown_genre, version_folders, version_plain))
        if t.status == ST_DUPLICATE:
            rel = Path(DUPLICATES_DIR) / rel
        target = dest_root / rel
        if target.name.lower() == t.path.name.lower() and files.same(target, t.path):
            t.dest = t.path
            reserved.add(str(target).lower())
            if t.status != ST_DUPLICATE:
                t.status = ST_UNCHANGED
            continue
        t.dest = _unique(target, reserved, t.path, there)
    return relocate
