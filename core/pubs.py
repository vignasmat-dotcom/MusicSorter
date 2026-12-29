"""Pub des packs : « Trance Top Chart - By Fuvi Clan » à la place de l'album, un logo à la place de la
pochette, une adresse de site dans le commentaire… Repérée ici, puis remplacée par les vraies infos
(ou effacée s'il n'y en a pas). Les fichiers d'origine ne sont pas touchés quand on range en copie."""
from __future__ import annotations

import json
import os
import re
import threading
import zlib
from collections import Counter, defaultdict

from . import artists as A
from .config import data_dir
from .textutil import norm, similarity

_lock = threading.RLock()

_URL = re.compile(r"(?:https?://|www\.|\bt\.me/|\bvk\.com|\bfb\.com|\binstagram\b|\btelegram\b)\S*|"
                  r"(?<![\w.])[\w-]{3,}\.(?:com|net|org|ru|info|biz|club|fm|site|online|xyz|vip|cc|mobi|ws|su|pro)\b(?:/\S*)?", re.I)
_PACK = r"(?:charts?|packs?|selection|collection|compilation|hits|classics|tracks|tunes|edits|remixes|weapons|tools|promos?|bangers|top\s*\d+)"
_ALBUM = re.compile(rf"\b{_PACK}\b.*?(?:-|–|\||\(|\[)?\s*\bby\s+\S|"                         # « Trance Top Chart - By Fuvi Clan »
                    r"\b(?:dj|record|remix|promo)\s*pool\b|\bpromo\s+(?:only|pack|cd|use)\b|\bdj\s*(?:city|pack)\b|\bbpm\s+supreme\b|"
                    r"\bcrooklyn\s+clan\b|\bclub\s+killers\b|\bheavy\s+hits\b|\bcrate\s+(?:gang|connect)\b|\bzip\s*dj\b|\bfuvi\s*clan\b|"
                    r"\bbeatport\b.*\b(?:top|hype|charts?|best|picks|week|pack)\b|\b(?:top|hype|charts?|best)\b.*\bbeatport\b|"
                    r"\b(?:house|techno|trance|edm|electro|hardstyle|hardcore|dance|dj|club|bass|rap|latin|afro|acapella|hits|music)\s+packs?\b|"
                    r"\btraxsource\b.*\b(?:top|hype)\b|\bweek(?:ly)?\s+(?:pack|charts?|selection)\b|\b(?:remix|mashup|bootleg|edit)\s+packs?\b|"
                    r"\bfree\s*(?:download|dl)\b|\bdownload(?:ed)?\s+(?:from|at|by)\b|\bsoundcloud\s+(?:pack|rip)\b", re.I)
_TEXT = re.compile(r"\b(?:free\s*(?:download|dl)|download(?:ed)?\s+(?:from|at|by|on)|(?:ripped|uploaded|tagged|encoded|shared|provided)\s+by|"
                   r"subscribe|follow\s+(?:us|me)|join\s+(?:us|our)|more\s+(?:music|tracks)\s+(?:on|at)|dj\s*pool|record\s*pool|promo\s+use)\b", re.I)
_COMPIL = re.compile(r"\b(?:top\s*\d+|\d+\s+(?:hits|tracks|songs)|hits?|best\s+of|the\s+best|greatest|essentials?|anthems?|classics?|"
                     r"vol(?:ume)?\.?\s*\d+|compilation|collection|party|summer|sommer|winter|spring|ibiza|miami|ade|charts?|workout|fitness|"
                     r"gym|running|playlist|mixtape|mixed\s+by|dj\s+mix|the\s+annual|ministry\s+of\s+sound|sessions?|selection|sampler|"
                     r"\d+\s+years?|festival|tomorrowland|now\s+that'?s|nrj|fun\s+radio|dancefloor|bravo|diskoteka|discoteca|"
                     r"clubland|kontor|dream\s+dance|future\s+trance|various|\d{4}\s*-\s*\d{4}|20[0-3]\d)\b", re.I)


def is_ad_album(album: str) -> bool:
    """« Trance Top Chart - By Fuvi Clan », « www.site.com », « DJ Pool »… Pas les vraies compilations."""
    return bool(album and (_URL.search(album) or _ALBUM.search(album)))


def is_compilation(album: str) -> bool:
    return bool(album and _COMPIL.search(album))


def clean_text(text: str) -> str:
    """Commentaire sans adresses ni pub. « 9A | www.site.com » -> « 9A »."""
    if not text or not (_URL.search(text) or _TEXT.search(text)):
        return text
    keep = [p for p in re.split(r"\s*(?:\||\n|;|\s-\s)\s*", text) if p.strip() and not _TEXT.search(p) and not _URL.search(p)]
    return " | ".join(keep).strip(" -|·•:")


def release_rank(album: str, title: str) -> int:
    """0 : la sortie du morceau lui-même (single), 1 : un album, 2 : une compilation."""
    if not album:
        return 2
    base = re.sub(r"\s*[\(\[].*$", "", title or "")
    if similarity(re.sub(r"\s*[\(\[].*$", "", album), base) >= 0.75:
        return 0
    return 2 if is_compilation(album) or is_ad_album(album) else 1


def cover_sig(data: bytes) -> str:
    return f"{len(data):x}-{zlib.crc32(data):08x}" if data else ""


# ------------------------------------------------------------------ logos déjà rencontrés
def _path():
    return data_dir() / "pubs.json"


def known_logos() -> dict:
    with _lock:
        try:
            d = json.loads(_path().read_text(encoding="utf-8")).get("logos")
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError, AttributeError):
            return {}


def remember_logos(logos: dict[str, str]) -> None:
    with _lock:
        have = known_logos()
        if all(k in have for k in logos):
            return
        have.update({k: v for k, v in logos.items() if k not in have})
        tmp = _path().with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps({"logos": dict(list(have.items())[-500:])}, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, _path())
        except OSError:
            pass


# ------------------------------------------------------------------ repérage
def strip(t) -> None:
    """Enlève la pub des infos lues dans le fichier. Ce qui est enlevé reste noté dans `t._ads`."""
    ads: dict[str, str] = {}
    if is_ad_album(t.album):
        ads["album"], t.album = t.album, ""
        t._weak = {"year"}                               # l'année du pack n'est pas celle du morceau
        author = norm(re.split(r"\bby\b", ads["album"], flags=re.I)[-1])        # « … By Fuvi Clan »
        for f in ("albumartist", "label"):
            v = norm(getattr(t, f) or "")
            if v and (v == author or is_ad_album(getattr(t, f)) or f == "albumartist" and v in ("various", "various artists", "va")):
                ads[f] = getattr(t, f)
                setattr(t, f, "")
    for f in ("comment", "grouping", "label", "composer"):
        old = getattr(t, f) or ""
        new = clean_text(old)
        if new != old:
            ads[f] = old
            setattr(t, f, new)
    if ads:
        t._ads = {**(getattr(t, "_ads", None) or {}), **ads}


def find_logos(tracks: list, least: int = 2) -> dict[str, str]:
    """Une même image sur les morceaux d'au moins `least` artistes différents, avec un album de pack (ou
    sans album commun) : c'est le logo du pack, pas une pochette. {signature: nom du pack}"""
    by = defaultdict(list)
    for t in tracks:
        sig = getattr(t, "_cover_sig", "")
        if sig:
            by[sig].append(t)
    out = {}
    for sig, ts in by.items():
        artists = {A.key(x) for t in ts for x in A.split(t.artist or "")[:1]} - {""}
        albums = Counter((getattr(t, "_ads", None) or {}).get("album") or t.album for t in ts)
        ad = sum(n for a, n in albums.items() if is_ad_album(a))
        if len(artists) >= least and ad >= 0.5 * len(ts) or (len(ts) >= 4 and len(artists) >= 4 and (len(albums) >= 3 or not any(albums))):
            out[sig] = next((a for a, _n in albums.most_common() if is_ad_album(a)), "") or "pack"
    return out


def mark_logos(tracks: list, least: int = 2) -> int:
    """Les logos de pack ne comptent plus comme des pochettes."""
    logos = find_logos(tracks, least)
    if logos:
        remember_logos(logos)
    logos = {**known_logos(), **logos}
    n = 0
    for t in tracks:
        sig = getattr(t, "_cover_sig", "")
        if sig and sig in logos and not getattr(t, "_ad_cover", False):
            t._ad_cover, t.has_cover = True, False
            t._ads = {**(getattr(t, "_ads", None) or {}), "cover": logos[sig]}
            n += 1
    return n


def wipe_of(t) -> set[str]:
    """Champs à effacer dans le fichier rangé (la pub qui n'a pas trouvé de remplaçant)."""
    ads = getattr(t, "_ads", None) or {}
    out = {f for f in ("album", "albumartist", "comment", "grouping", "label", "composer") if f in ads and not getattr(t, f, "")}
    if "cover" in ads and not t.cover_file:
        out.add("cover")
    return out
