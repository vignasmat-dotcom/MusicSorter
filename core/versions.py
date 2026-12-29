"""Version d'un morceau (Extended, Remix, Mashup, Radio Edit…), devinée d'après son titre.

Sert au rangement en sous-dossiers par version dans chaque style :
    Hardstyle/Extended/…   Hardstyle/Remix/…   Hardstyle/Radio Edit/…
"""
from __future__ import annotations

import re
from functools import lru_cache

from .textutil import norm, strip_accents

# Ordre d'affichage des sous-dossiers
VERSIONS = ("Original", "Extended", "Radio Edit", "Remix", "Mashup", "Live", "Acapella", "Instrumental")
ORIGINAL = "Original"

_BRACKETS = re.compile(r"[\(\[\{]([^\(\)\[\]\{\}]*)[\)\]\}]")
_MASHUP = re.compile(r"\bmash[\s-]?up\b")
_ACAPELLA = re.compile(r"\ba\s?c+ap+el+a\b|\bvocals?\s+only\b")
_INSTRU = re.compile(r"\binstrumental\b|\binstru\b")
_REMIX = re.compile(r"\b(?:remix|rmx|bootleg|rework|re-?edit|refix|flip|vip|remake|reboot|"
                    r"hardstyle\s+version|kick\s+edit)\b")
_EDIT_BY = re.compile(r"([\w'&.\- ]+?)\s+edit\b")
_PLAIN_EDITS = {"radio", "extended", "original", "club", "short", "clean", "single", "album", "dirty",
                "explicit", "intro", "outro", "dj", "video", "edit", "pro", "main", "the", "an", "a"}
_LIVE = re.compile(r"^live\b|\blive\s+(?:at|@|from|in|version|session|edit|mix)\b|\blive$")
_RADIO = re.compile(r"\b(?:radio\s*(?:edit|mix|version|cut)|short\s*(?:edit|mix|version)|"
                    r"single\s*(?:edit|version|mix)|clean\s*edit|edit\s+radio)\b")
_EXTENDED = re.compile(r"\b(?:extended|club\s*mix|club\s*version|full\s*version|dj\s*mix)\b")


def version_text(title: str, mix: str = "") -> str:
    """Le texte qui décrit la version : entre parenthèses/crochets, après « - », et le mix."""
    title = title or ""
    parts = _BRACKETS.findall(title)
    m = re.search(r"\s[-–—]\s([^-–—]+)$", title)
    if m:
        parts.append(m.group(1))
    if mix:
        parts.append(mix)
    return strip_accents(" | ".join(p.strip() for p in parts if p.strip())).lower()


@lru_cache(maxsize=60000)
def detect(title: str, mix: str = "") -> str:
    """Nom de la version (voir VERSIONS) ; « Original » si rien de particulier."""
    full = strip_accents(title or "").lower()
    txt = version_text(title, mix)
    if _MASHUP.search(full) or _MASHUP.search(txt):
        return "Mashup"
    if not txt:
        return ORIGINAL
    if _ACAPELLA.search(txt):
        return "Acapella"
    if _INSTRU.search(txt):
        return "Instrumental"
    if _REMIX.search(txt):
        return "Remix"
    for chunk in txt.split("|"):
        for m in _EDIT_BY.finditer(chunk.strip()):
            words = m.group(1).strip().split()
            if words and words[-1] not in _PLAIN_EDITS and not _RADIO.search(chunk):
                return "Remix"                       # « (Ransom Edit) » : édit par un autre artiste
        if _LIVE.search(chunk.strip()):
            return "Live"
    if _RADIO.search(txt):
        return "Radio Edit"
    if _EXTENDED.search(txt):
        return "Extended"
    return ORIGINAL


def of_track(t) -> str:
    """Version d'après le titre et le mix ; à défaut, d'après le nom du fichier (les infos
    trouvées en ligne oublient parfois « (Extended Mix) » que le nom du fichier contient)."""
    stem = getattr(getattr(t, "path", None), "stem", "") or ""
    v = detect(getattr(t, "title", "") or stem, getattr(t, "mix", "") or "")
    if v == ORIGINAL and stem and getattr(t, "title", ""):
        v = detect(stem)
    return v


def folder_for(t, plain: str = "") -> str:
    """Sous-dossier de version (vide = directement dans le dossier du style)."""
    v = of_track(t)
    return plain if v == ORIGINAL else v


# ======================================================================================
# Le même titre en plusieurs versions
# ======================================================================================
FIRST = {                                    # version préférée -> ordre des autres
    "Extended": ("Extended", "Original", "Remix", "Mashup", "Radio Edit", "Live", "Instrumental", "Acapella"),
    "Original": ("Original", "Extended", "Radio Edit", "Remix", "Mashup", "Live", "Instrumental", "Acapella"),
    "Radio Edit": ("Radio Edit", "Original", "Extended", "Remix", "Mashup", "Live", "Instrumental", "Acapella"),
}


@lru_cache(maxsize=60000)
def song_key(artist: str, title: str) -> str:
    """Le même titre, quelle que soit la version : « Levels (Extended Mix) », « Levels - Skrillex Remix »."""
    from . import artists as A, identity
    base = norm(identity.version(title or "")["base"] or title or "")
    names = A.split(artist or "")
    who = A.key(names[0]) if names else norm(artist or "")
    return f"{who}|{base}" if who and len(base) >= 2 else ""


def rank(t, first: str = "Extended") -> tuple:
    """Pour classer les versions d'un titre : tes étoiles, puis la version, puis la qualité et la durée."""
    from .quality import score
    order = FIRST.get(first) or FIRST["Extended"]
    v = of_track(t)
    return (-int(t.rating or 0), order.index(v) if v in order else len(order),
            -score(t.quality_info, t.quality), -float(t.duration or 0))


def families(tracks: list, chosen=lambda t: False, first: str = "Extended") -> list[dict]:
    """Titres présents en plusieurs versions : [{"key", "title", "artist", "tracks" (ta préférée en
    premier), "chosen" (True si c'est toi qui l'as choisie)}]. Les simples doublons n'en font pas partie."""
    by: dict[str, list] = {}
    for t in tracks:
        k = song_key(t.artist, t.title)
        if k:
            by.setdefault(k, []).append(t)
    out = []
    for k, ts in by.items():
        if len(ts) < 2 or len({(of_track(t), norm(t.title), round((t.duration or 0) / 8)) for t in ts}) < 2:
            continue
        mine = {id(t) for t in ts if chosen(t)}
        ts = sorted(ts, key=lambda t: (id(t) not in mine, rank(t, first)))
        from . import identity
        out.append({"key": k, "title": identity.version(ts[0].title)["base"] or ts[0].title, "artist": ts[0].artist, "tracks": ts, "chosen": bool(mine)})
    out.sort(key=lambda g: (norm(g["title"]), g["key"]))
    return out
