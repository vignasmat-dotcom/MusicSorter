"""Tous les remixes d'un titre : ceux que tu as, et ceux qui existent en ligne et que tu n'as pas (Deezer et Apple Music).
MusicSorter ne télécharge rien : il montre, fait écouter, et dit où les trouver."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from . import artists as A
from . import identity, versions
from .online import ACCEPT, artist_similarity, _items
from .textutil import norm, similarity

_NOT = re.compile(r"\b(?:karaoke|tribute|made famous|in the style of|cover(?:ed)?\s+by|8d|slowed|sped\s*up|nightcore|lullaby|ringtone|megamix|"
                  r"continuous mix|dj mix|mixed|commentary|workout|fitness|piano version|reverb)\b", re.I)
ORDER = ("Remix", "Extended", "Original", "Mashup", "Radio Edit", "Live", "Instrumental", "Acapella")


def who_of(title: str, artist: str = "") -> str:
    """Le remixeur, ou "" si c'est une version de l'artiste."""
    v = identity.version(title)
    name = identity.remixer(title) if v["credit"] else ""
    return name if norm(name) != norm(artist) else name


def same_song(artist: str, base: str, c_artist: str, c_title: str) -> bool:
    """Le même titre, quelle que soit la version ? Un remix peut être classé chez son remixeur : l'artiste d'origine doit alors être cité."""
    v = identity.version(c_title)
    if not base or similarity(base, v["base"]) < 0.88:
        return False
    if artist_similarity(artist, c_artist) >= 0.85:
        return True
    names = [A.key(x) for x in A.split(artist)] or [A.key(artist)]
    hay = f" {A.key(c_title)} {A.key(c_artist)} "
    return any(len(n) > 2 and f" {n} " in hay for n in names)


def signature(title: str) -> tuple:
    """Deux fiches de la même version (« Zatox Remix » et « Zatox Extended Remix » restent séparées)."""
    v = identity.version(title)
    long_ = bool(re.search(r"\bextended|club mix\b", v["text"], re.I))
    kind = versions.detect(title)
    return ("Original" if kind in ("Extended", "Radio Edit") and not v["credit"] and not long_ else kind, tuple(sorted(v["credit"])), long_)


def mine_of(title: str, dur: float, tracks: list) -> tuple[int, int]:
    """(ton fichier de cette version exacte, ton fichier de cette version mais pas de la même longueur)"""
    v, near = identity.version(title), 0
    for t in tracks:
        w = identity.version(t.title)
        if not identity.same_version(v, w) or versions.detect(title) in ("Live", "Acapella", "Instrumental") and versions.of_track(t) != versions.detect(title):
            continue
        if not dur or not t.duration or abs(dur - t.duration) <= 12:
            return t.uid, 0
        near = near or t.uid
    return 0, near


def search(t, deezer, itunes=None, mine: list = ()) -> list[dict]:
    """[{title, artist, kind, who, dur, year, cover, preview, link, source, uid, near}] ; ConnectionError sans internet."""
    v = identity.version(t.title)
    base = v["base"] or t.title
    names = A.split(t.artist or "")
    who = names[0] if names else t.artist
    found: list = []

    def on_deezer(q: str) -> list:
        js = deezer.http.get_json(f"{deezer.BASE}/search", {"q": q, "limit": 100})
        if js is None:
            return [None]
        return [deezer._from_item(it, 0.0) for it in _items(js, "data")]

    def on_apple(q: str) -> list:
        js = itunes.http.get_json(itunes.URL, {"term": q, "media": "music", "entity": "song", "limit": 100, "country": itunes.country})
        if js is None:
            return [None]
        return [itunes._from_item(it, 0.0) for it in _items(js, "results") if it.get("kind") in (None, "song")]
    asks = [(on_deezer, f'artist:"{who}" track:"{base}"'), (on_deezer, f"{who} {base} remix"), (on_deezer, f"{who} {base}"), (on_deezer, f"{base} {who} bootleg edit")]
    if itunes is not None:
        asks += [(on_apple, f"{who} {base} remix"), (on_apple, f"{who} {base}")]
    with ThreadPoolExecutor(max_workers=6) as ex:
        for part in ex.map(lambda x: x[0](x[1]), asks):
            found += part
    if found and all(m is None for m in found):
        raise ConnectionError("Pas de connexion internet : impossible de chercher les remixes.")
    by: dict[tuple, object] = {}
    for m in found:
        if m is None or not m.title or m.duration and not 60 < m.duration < 16 * 60 or _NOT.search(f"{m.title} {m.album}") or not same_song(t.artist, base, m.artist, m.title):
            continue
        k = signature(m.title)
        o = by.get(k)
        if o is None or (bool(m.preview), m.source == "Deezer", bool(m.thumb), m.duration) > (bool(o.preview), o.source == "Deezer", bool(o.thumb), o.duration):
            by[k] = m
    out = []
    for m in by.values():
        kind = versions.detect(m.title)
        uid, near = mine_of(m.title, m.duration, mine)
        out.append({"title": m.title, "artist": m.artist, "kind": kind, "who": who_of(m.title, t.artist), "dur": int(m.duration), "year": m.year, "cover": m.thumb,
                    "preview": m.preview, "link": m.link, "source": m.source, "uid": uid, "near": near})
    out.sort(key=lambda x: (ORDER.index(x["kind"]) if x["kind"] in ORDER else 9, norm(x["who"] or x["title"]), -x["dur"]))
    return out[:80]


def lookup(artist: str, title: str, deezer) -> dict | None:
    """Pochette, extrait et lien d'un titre (pour une playlist importée)."""
    ms = [m for m in deezer.candidates(artist, title, 0) if m.score >= ACCEPT - 0.1]
    m = max(ms, key=lambda m: m.score, default=None)
    return {"a": m.artist, "t": m.title, "d": int(m.duration), "c": m.thumb, "p": m.preview, "l": m.link} if m else None
