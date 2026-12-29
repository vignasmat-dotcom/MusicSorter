"""Recherche des informations en ligne : Deezer, iTunes, MusicBrainz (+ Cover Art Archive), YouTube, Audius,
AcoustID (empreinte audio) et Last.fm. Aucun de ces services n'exige de compte, sauf AcoustID et
Last.fm (clés gratuites, facultatives)."""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import covers
from .config import APP_DIR, Settings
from . import genres as G
from .genres import GenreMapper
from .http import HttpClient
from .model import Track
from . import artists as A, extraits, identity
from .audius import Audius
from .pubs import release_rank
from .spotify import Spotify
from .textutil import clean_title, norm, similarity, strip_accents
from .youtube import YouTube

ACCEPT = 0.75          # score minimum pour accepter un résultat

# Noms d'artiste qui ne désignent personne : on ne cherche pas « le style de l'artiste » avec
_JUNK_ARTISTS = {"", "unknown", "unknown artist", "artiste inconnu", "inconnu", "various", "various artists",
                 "va", "v a", "artistes divers", "divers", "dj", "track", "piste", "none", "null",
                 "sans artiste", "artist", "artiste", "youtube", "soundcloud"}


def real_artist(a: str) -> str:
    """L'artiste, ou "" s'il s'agit d'un nom générique (« Unknown Artist », « Various »...)."""
    a = (a or "").strip()
    return "" if norm(a) in _JUNK_ARTISTS or re.fullmatch(r"[\W\d_]*", a) else a


def _d(x) -> dict:
    return x if isinstance(x, dict) else {}


def _items(js, key: str) -> list[dict]:
    """Liste d'objets d'une réponse JSON, en ignorant tout ce qui n'a pas la forme attendue."""
    v = _d(js).get(key)
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _s(x) -> str:
    return x if isinstance(x, str) else ("" if x is None else str(x))
_MIXINFO = re.compile(r"[\(\[][^\)\]]*\b(?:mix|remix|edit|rework|bootleg|dub|version|vip|flip)\b", re.I)
_BAD_VERSIONS = ("karaoke", "instrumental", "originally performed", "tribute", "made famous",
                 "in the style of", "8-bit", "8 bit", "lullaby", "berceuse", "piano version",
                 "cover version", "workout", "kidz bop", "sped up", "slowed")


@dataclass
class Match:
    source: str
    title: str = ""
    artist: str = ""
    album: str = ""
    albumartist: str = ""
    year: str = ""
    tracknumber: int = 0
    tracktotal: int = 0
    discnumber: int = 0
    disctotal: int = 0
    duration: float = 0.0
    genres: list[str] = field(default_factory=list)
    styles: list[tuple[str, float, bool]] = field(default_factory=list)   # (nom, poids, fiable)
    bpm: float = 0.0
    isrc: str = ""
    label: str = ""
    cover_urls: list[str] = field(default_factory=list)
    score: float = 0.0
    ids: dict = field(default_factory=dict)
    thumb: str = ""             # petite pochette (pour la liste des autres résultats)
    preview: str = ""           # extrait de 30 s
    link: str = ""              # page du morceau (Deezer, Apple Music…)
    used: bool = False          # résultat retenu par l'analyse
    detailed: bool = False      # année, style, label… déjà demandés
    approx: bool = False        # même titre et artiste, mais pas la même version (remix, bootleg)
    soft: bool = False          # titre écrit par un internaute : complète, mais ne remplace pas le tien
    video: str = ""             # identifiant de la vidéo YouTube


def artist_similarity(q: str, c: str) -> float:
    """Ressemblance entre deux crédits : un artiste en commun suffit (« A » dans « A & B »)."""
    kq, kc = A.keys_of(q) or [A.key(q)], A.keys_of(c) or [A.key(c)]
    if A.key(q) == A.key(c) or set(kq) & set(kc):
        return 1.0
    nq, nc = norm(q), norm(c)
    if nq and nc and len(min(nq, nc, key=len)) >= 4 and \
            (re.search(rf"\b{re.escape(nq)}\b", nc) or re.search(rf"\b{re.escape(nc)}\b", nq)):
        return 0.92
    return max((similarity(x, y) for x in kq[:4] for y in kc[:4]), default=0.0)


def match_fit(q_artist: str, q_title: str, q_dur: float,
              c_artist: str, c_title: str, c_dur: float) -> tuple[float, bool]:
    """(probabilité 0..1+, même version ?). Un remix, un bootleg ou un mashup n'est pas le
    morceau d'origine : sa pochette peut servir, pas son style ni son album."""
    vc = identity.version(c_title)

    def one(qa, qt):
        vq = identity.version(qt)
        same = identity.same_version(vq, vc)
        ts = similarity(vq["base"], vc["base"])
        if qa:
            ars = artist_similarity(qa, c_artist)
            if ars < 0.7 and vq["credit"]:            # « X (Louie Crick Remix) » classé chez le remixeur
                rx = artist_similarity(identity.remixer(qt) or "?", c_artist)
                ars = max(ars, rx if rx >= 0.9 and same else 0.0)
                if same and ts >= 0.9 and artist_similarity(identity.remixer(qt) or "?", qa) >= 0.9:
                    ars = max(ars, 0.9)               # « Banging Record (Point Blanc Remix) » par Point Blanc : l'original est d'un autre
            if ars < 0.6 or ts < 0.6:
                return 0.0, False
            sc = 0.5 * ts + 0.4 * ars
        else:
            if ts < 0.95 or not (q_dur and c_dur and abs(q_dur - c_dur) <= 2):
                return 0.0, False
            sc = 0.7 * ts
        if q_dur and c_dur:
            d = abs(q_dur - c_dur)
            sc += 0.1 if d <= 3 else 0.05 if d <= 10 else (-0.1 if d > 45 else 0.0)
        else:
            sc += 0.04
        if not same:
            sc -= 0.12 if vq["credit"] else 0.2          # version demandée absente / remix non demandé
        return sc, same and ts >= 0.8

    best = one(q_artist, q_title)
    if q_artist:
        sc, same = one(q_title, q_artist)               # « Titre - Artiste »
        if sc - 0.05 > best[0]:
            best = (sc - 0.05, same)
    sc, same = best
    asked = f"{q_title} {q_artist}".lower()
    got = f"{c_title} {c_artist}".lower()
    for w in _BAD_VERSIONS:
        if w in got and w not in asked:
            sc -= 0.3
    return sc, same


def match_score(q_artist: str, q_title: str, q_dur: float,
                c_artist: str, c_title: str, c_dur: float) -> float:
    return match_fit(q_artist, q_title, q_dur, c_artist, c_title, c_dur)[0]


def _search_text(artist: str, title: str) -> str:
    """Texte de recherche court : artiste principal, titre sans « (Extended Mix) », remixeur."""
    v = identity.version(title)
    rx = identity.remixer(title) if v["credit"] else ""
    names = A.split(artist)
    who = names[0] if names else artist
    if rx and norm(rx) == norm(who):                   # « Black Dress (Anyma Remix) » par Anyma : une fois suffit
        rx = ""
    return " ".join(f"{who} {v['base'] or title} {rx}".split())


# ======================================================================================
class Deezer:
    BASE = "https://api.deezer.com"

    def __init__(self, http: HttpClient, cover_size: int = 1000, style_in=None):
        self.http = http
        self.cover_size = cover_size
        self.style_in = style_in               # texte -> style précis (GenreMapper.keyword_style)

    LIMIT = 25

    def _query(self, q: str) -> list[dict]:
        return _items(self.http.get_json(f"{self.BASE}/search", {"q": q, "limit": self.LIMIT}), "data")

    def search(self, artist: str, title: str, duration: float, keep: list | None = None,
               detail: bool = True) -> Match | None:
        """Le morceau (même version), sinon le morceau d'origine (`approx`). Une seule requête
        dans la plupart des cas. `keep` reçoit tous les autres résultats plausibles. `detail=False` :
        sans la requête de l'album (année, label… : voir details)."""
        full = f"{artist} {clean_title(title)}".strip()
        v = identity.version(title)
        queries = [_search_text(artist, title), full]
        if v["credit"]:
            queries.append(_search_text(artist, v["base"]))      # le morceau d'origine, pour la pochette
        best = approx = None
        seen: dict = {}
        crowded = True
        for i, q in enumerate(dict.fromkeys(q for q in queries if q)):
            if q == full and i and not crowded:
                continue                          # mots en plus = encore moins de résultats
            found = self._query(q)
            crowded = len(found) >= self.LIMIT
            for it in found:
                if it.get("id") in seen:
                    continue
                try:
                    sc, same = match_fit(artist, title, duration, _s(_d(it.get("artist")).get("name")),
                                         _s(it.get("title")), float(it.get("duration") or 0))
                except (KeyError, TypeError, ValueError):
                    continue
                seen[it.get("id")] = (sc, same, it)
                if same and (best is None or sc > best[0]):
                    best = (sc, it)
                elif not same and (approx is None or sc > approx[0]):
                    approx = (sc, it)
            if best and best[0] >= ACCEPT:
                break
        if keep is not None:
            near = [(max(sc, 0.5 * similarity(v["base"], identity.version(_s(it.get("title")))["base"])), same, it)
                    for sc, same, it in seen.values()]
            for sc, same, it in sorted(near, key=lambda x: -x[0]):
                if sc >= 0.35 and len(keep) < 25:
                    m = self._from_item(it, sc)
                    m.approx = not same
                    keep.append(m)
        if best and best[0] >= ACCEPT:
            # Le même enregistrement existe en single, sur un album, sur dix compilations : on prend sa
            # vraie sortie (vrai album, vraie pochette, vraie année)
            twins = [(release_rank(_s(_d(it.get("album")).get("title")), v["base"]), -sc, i, it)
                     for i, (sc, same, it) in enumerate(seen.values()) if same and sc >= max(ACCEPT, best[0] - 0.06)]
            if twins:
                _rank, neg, _i, it = min(twins, key=lambda x: x[:3])
                best = (-neg, it)
            m = self._from_item(*reversed(best))
            m.styles += self._compilation_styles(m, [x for x in seen.values() if x[1] and x[0] >= ACCEPT])
            return self.details(m) if detail else m
        if approx and approx[0] >= ACCEPT - 0.15:
            m = self._from_item(*reversed(approx))
            m.approx = True
            return m
        return None

    def _compilation_styles(self, m: Match, items: list) -> list[tuple[str, float, bool]]:
        """Le même morceau figure souvent sur des compilations nommées par style (« Tech House
        Essentials ») : un indice précis, sans requête de plus."""
        if self.style_in is None:
            return []
        votes: dict[str, int] = {}
        own = norm(m.title)
        for _sc, _same, it in items:
            album = _s(_d(it.get("album")).get("title"))
            if not album or similarity(album, m.title) >= 0.6 or norm(album) in own:
                continue
            st = self.style_in(album)
            if st and norm(st) not in own:
                votes[st] = votes.get(st, 0) + 1
        return [(st, G.W_COMPILATION * min(n, 3) ** 0.5, True) for st, n in votes.items()]

    def _from_item(self, it: dict, sc: float) -> Match:
        """Résultat de recherche Deezer -> Match (sans requête de plus)."""
        al = _d(it.get("album"))
        m = Match("Deezer", title=_s(it.get("title")), artist=_s(_d(it.get("artist")).get("name")),
                  album=_s(al.get("title")), duration=float(it.get("duration") or 0), score=sc)
        m.ids = {"deezer_track": it.get("id"), "deezer_album": al.get("id")}
        m.thumb = _s(al.get("cover_medium") or al.get("cover_small"))
        # l'adresse donnée ici périme en 15 minutes ; et sans extrait sur Deezer, on ira voir Apple Music puis YouTube
        m.preview = extraits.link("deezer", it.get("id"), m.artist, m.title, m.duration)
        m.link = _s(it.get("link")) or (f"https://www.deezer.com/track/{it.get('id')}" if it.get("id") else "")
        if al.get("md5_image") and al.get("cover_xl"):
            m.cover_urls.append(self._big(_s(al.get("cover_xl"))))
        return m

    def _big(self, cover: str) -> str:
        if self.cover_size > 1000:
            cover = cover.replace("1000x1000", f"{min(self.cover_size, 1800)}x{min(self.cover_size, 1800)}")
        return cover

    def details(self, m: Match) -> Match:
        """Année, n° de piste, style de l'album, label… (une requête : l'album contient tout)."""
        if m.detailed:
            return m
        m.detailed = True
        tid, album_id = m.ids.get("deezer_track"), m.ids.get("deezer_album")
        if not album_id:
            return m
        al = self.http.get_json(f"{self.BASE}/album/{album_id}")
        if not isinstance(al, dict) or al.get("error"):
            return m
        names = [g.get("name", "") for g in _items(al.get("genres"), "data") if g.get("name")]
        m.genres = names or m.genres
        if not m.approx:
            # Beaucoup de genres pour un même album = indication floue (« Electro, House, Dance, Disco »)
            if len(names) > 1:
                names = [g for g in names if g.lower() not in ("disco", "pop", "alternative", "rock")] or names
            w = G.W_DEEZER * (0.6 if len(names) >= 3 else 1.0)
            m.styles += [(g, w, True) for g in names]
        m.label = _s(al.get("label"))
        st = A.knowledge()["labels"].get(norm(m.label)) if m.label else None
        if st and not m.approx:
            m.styles.append((st, G.W_LABEL, True))
        m.albumartist = _s(_d(al.get("artist")).get("name"))
        m.tracktotal = int(al.get("nb_tracks") or 0)
        m.year = _s(al.get("release_date"))[:4]
        for i, tr in enumerate(_items(al.get("tracks"), "data"), 1):
            if tr.get("id") == tid:
                m.tracknumber = i
                break
        if al.get("md5_image") and al.get("cover_xl"):
            m.cover_urls = [self._big(_s(al["cover_xl"]))]
        if m.year == "0000":
            m.year = ""
        return m

    def candidates(self, artist: str, title: str, duration: float) -> list[Match]:
        """Tous les résultats plausibles (y compris les morceaux du même titre chez d'autres
        artistes), sans requête de détail : pour choisir soi-même le bon."""
        base = identity.version(title)["base"]
        queries = [_search_text(artist, title), base or title]
        out: dict = {}
        for q in dict.fromkeys(q for q in queries if q):
            for it in self._query(q):
                if it.get("id") in out:
                    continue
                try:
                    sc = match_score(artist, title, duration, _s(_d(it.get("artist")).get("name")),
                                     _s(it.get("title")), float(it.get("duration") or 0))
                    sc = max(sc, 0.5 * similarity(title, _s(it.get("title"))))
                    out[it.get("id")] = self._from_item(it, sc)
                except (KeyError, TypeError, ValueError):
                    continue
        return list(out.values())

    def anything(self, q: str, duration: float = 0) -> list[Match]:
        """Recherche libre, dans l'ordre de Deezer."""
        out = []
        for i, it in enumerate(self._query(q)):
            close = bool(duration and abs(duration - float(it.get("duration") or 0)) <= 3)
            out.append(self._from_item(it, 0.7 - 0.015 * i + (0.2 if close else 0)))
        return out

    def artist_genres(self, artist: str) -> list[tuple[str, float, bool]]:
        """Genres des albums les plus écoutés de l'artiste (dernier recours, souvent général)."""
        js = self.http.get_json(f"{self.BASE}/search/artist", {"q": artist, "limit": 5})
        best = None
        for a in _items(js, "data"):
            sc = similarity(artist, _s(a.get("name")))
            if sc >= 0.85 and (best is None or sc > best[0]):
                best = (sc, a)
        if not best:
            return []
        top = self.http.get_json(f"{self.BASE}/artist/{best[1]['id']}/top", {"limit": 5})
        album_ids = []
        for tr in _items(top, "data"):
            aid = _d(tr.get("album")).get("id")
            if aid and aid not in album_ids:
                album_ids.append(aid)
        out = []
        for aid in album_ids[:3]:
            al = self.http.get_json(f"{self.BASE}/album/{aid}")
            if isinstance(al, dict) and not al.get("error"):
                out += [(g["name"], G.W_DEEZER * 0.6, True)
                        for g in (al.get("genres") or {}).get("data", []) if g.get("name")]
        return out


# ======================================================================================
class ITunes:
    URL = "https://itunes.apple.com/search"

    def __init__(self, http: HttpClient, country: str = "US", cover_size: int = 1000):
        self.http = http
        self.country = country or "US"
        self.cover_size = cover_size

    def search(self, artist: str, title: str, duration: float) -> Match | None:
        js = self.http.get_json(self.URL, {"term": _search_text(artist, title), "media": "music",
                                           "entity": "song", "limit": 15, "country": self.country})
        best = None
        for it in _items(js, "results"):
            if it.get("kind") not in (None, "song"):
                continue
            sc, same = match_fit(artist, title, duration, it.get("artistName", ""),
                                 it.get("trackName", ""), (it.get("trackTimeMillis") or 0) / 1000)
            if best is None or (same, sc) > (best[1], best[0]):
                best = (sc, same, it)
        if not best or best[0] < ACCEPT - (0 if best[1] else 0.15):
            return None
        sc, same, it = best
        m = self._from_item(it, sc)
        m.approx = not same
        if m.approx:
            m.styles = []
        return m

    def _from_item(self, it: dict, sc: float) -> Match:
        album = re.sub(r"\s+-\s+(Single|EP)$", "", it.get("collectionName", "") or "")
        m = Match("iTunes", title=it.get("trackName", ""), artist=it.get("artistName", ""),
                  album=album, albumartist=it.get("collectionArtistName") or "",
                  year=(it.get("releaseDate") or "")[:4],
                  tracknumber=int(it.get("trackNumber") or 0), tracktotal=int(it.get("trackCount") or 0),
                  discnumber=int(it.get("discNumber") or 0), disctotal=int(it.get("discCount") or 0),
                  duration=(it.get("trackTimeMillis") or 0) / 1000, score=sc)
        m.detailed = True
        m.ids = {"itunes_track": it.get("trackId")}
        m.preview = _s(it.get("previewUrl"))
        m.link = _s(it.get("trackViewUrl"))
        if it.get("primaryGenreName"):
            m.genres = [it["primaryGenreName"]]
            m.styles = [(it["primaryGenreName"], G.W_ITUNES, True)]
        art = it.get("artworkUrl100") or ""
        if art:
            s = self.cover_size
            m.thumb = art
            m.cover_urls.append(re.sub(r"/\d+x\d+(bb)?\.(jpg|png)$", f"/{s}x{s}bb.jpg", art))
        return m

    def candidates(self, artist: str, title: str, duration: float) -> list[Match]:
        out: dict = {}
        for term in dict.fromkeys(x for x in (_search_text(artist, title),) if x):
            js = self.http.get_json(self.URL, {"term": term, "media": "music", "entity": "song",
                                               "limit": 25, "country": self.country})
            for it in _items(js, "results"):
                if it.get("kind") not in (None, "song") or it.get("trackId") in out:
                    continue
                try:
                    sc = match_score(artist, title, duration, it.get("artistName", ""),
                                     it.get("trackName", ""), (it.get("trackTimeMillis") or 0) / 1000)
                    sc = max(sc, 0.5 * similarity(title, it.get("trackName", "")))
                    out[it.get("trackId")] = self._from_item(it, sc)
                except (KeyError, TypeError, ValueError):
                    continue
        return list(out.values())


# ======================================================================================
def _lucene(s: str) -> str:
    return re.sub(r'([+\-&|!(){}\[\]^"~*?:\\/])', r"\\\1", s)


class MusicBrainz:
    BASE = "https://musicbrainz.org/ws/2"

    def __init__(self, http: HttpClient, cover_size: int = 1000, style_in=None):
        self.http = http
        self.cover_size = cover_size
        self.style_in = style_in

    @staticmethod
    def _credit(ac: list) -> str:
        return "".join((c.get("name") or (c.get("artist") or {}).get("name", "")) + c.get("joinphrase", "")
                       for c in ac or []).strip()

    @staticmethod
    def _pick_release(releases: list) -> dict | None:
        if not releases:
            return None

        def key(r):
            rg = r.get("release-group") or {}
            return (r.get("status", "Official") != "Official",
                    rg.get("primary-type") != "Album",
                    bool(rg.get("secondary-types")),
                    r.get("date") or "9999")
        return sorted(releases, key=key)[0]

    def search(self, artist: str, title: str, duration: float) -> Match | None:
        q = f'recording:"{_lucene(title)}"'
        if artist:
            q += f' AND artist:"{_lucene(artist)}"'
        js = self.http.get_json(f"{self.BASE}/recording", {"query": q, "fmt": "json", "limit": 10})
        best = None
        for r in _items(js, "recordings"):
            sc, same = match_fit(artist, title, duration, self._credit(r.get("artist-credit")),
                                 r.get("title", ""), (r.get("length") or 0) / 1000)
            if same and (best is None or sc > best[0]):
                best = (sc, r)
        if not best or best[0] < ACCEPT:
            return None
        return self._from_recording(best[1], best[0])

    def _from_recording(self, r: dict, score: float) -> Match:
        m = Match("MusicBrainz", title=r.get("title", ""), artist=self._credit(r.get("artist-credit")),
                  duration=(r.get("length") or 0) / 1000, score=score)
        m.year = (r.get("first-release-date") or "")[:4]
        m.ids["mb_recording"] = r.get("id")
        credits = r.get("artist-credit") or []
        if credits and (credits[0].get("artist") or {}).get("id"):
            m.ids["mb_artist"] = credits[0]["artist"]["id"]
        rel = self._pick_release(r.get("releases") or [])
        if rel:
            m.album = rel.get("title", "")
            m.ids["mb_release"] = rel.get("id")
            rg = rel.get("release-group") or {}
            if rg.get("id"):
                m.ids["mb_releasegroup"] = rg["id"]
            m.albumartist = self._credit(rel.get("artist-credit")) or ""
            if not m.year:
                m.year = (rel.get("date") or "")[:4]
        self._set_styles(m, r, G.W_MB_RECORDING)
        return m

    @staticmethod
    def _weighted(obj: dict, weight: float) -> list[tuple[str, float, bool]]:
        """Genres MusicBrainz (liste contrôlée : fiables) ou, à défaut, tags libres (non fiables),
        pondérés par le nombre de votes de la communauté."""
        items = [g for g in obj.get("genres") or [] if g.get("name")]
        trusted = True
        if not items:
            items = [g for g in obj.get("tags") or [] if g.get("name") and int(g.get("count") or 0) > 0]
            trusted = False
        if not items:
            return []
        top = max(int(g.get("count") or 1) for g in items) or 1

        def w(g):
            c = int(g.get("count") or 1)
            # part relative des voix × fiabilité absolue (1 voix = 2/3, 2 voix et plus = pleine)
            return weight * max(0.2, c / top) * min(1.0, (c + 1) / 3)
        return [(g["name"], w(g), trusted) for g in items]

    def _set_styles(self, m: Match, obj: dict, weight: float) -> None:
        st = self._weighted(obj, weight)
        if st:
            m.styles = st
            m.genres = [n for n, _, _ in st]

    def enrich(self, m: Match) -> None:
        """Complète genres/ISRC via des recherches détaillées (1 requête/s : utilisé avec parcimonie)."""
        rid = m.ids.get("mb_recording")
        if rid:
            js = self.http.get_json(f"{self.BASE}/recording/{rid}",
                                    {"inc": "genres+tags+isrcs+artists+releases", "fmt": "json"})
            if isinstance(js, dict) and js.get("id"):
                self._set_styles(m, js, G.W_MB_RECORDING)
                if js.get("isrcs"):
                    m.isrc = js["isrcs"][0]
                if not m.artist:
                    m.artist = self._credit(js.get("artist-credit"))
                credits = js.get("artist-credit") or []
                if credits and (credits[0].get("artist") or {}).get("id"):
                    m.ids.setdefault("mb_artist", credits[0]["artist"]["id"])
                if not m.year:
                    m.year = (js.get("first-release-date") or "")[:4]
                if not m.album:
                    rel = self._pick_release(js.get("releases") or [])
                    if rel:
                        m.album = rel.get("title", "")
                        m.ids.setdefault("mb_release", rel.get("id"))
        if (not m.styles or not any(t for _, _, t in m.styles)) and m.ids.get("mb_artist"):
            # Pas de style pour le morceau : style de l'artiste (moins précis, poids plus faible)
            js = self.http.get_json(f"{self.BASE}/artist/{m.ids['mb_artist']}",
                                    {"inc": "genres+tags", "fmt": "json"})
            if isinstance(js, dict):
                st = self._weighted(js, G.W_MB_ARTIST)
                if st:
                    m.styles = m.styles + st
                    m.genres = [n for n, _, _ in m.styles]

    BATCH = 12

    def artists_batch(self, names: list[str]) -> dict[str, list[tuple[str, float, bool]]]:
        """Styles de plusieurs artistes en UNE requête (MusicBrainz n'en permet qu'une par seconde) :
        {clé de l'artiste: [(style, poids, fiable)]}. Les artistes absents valent []."""
        out: dict[str, list] = {}
        cache = getattr(self.http, "cache", None)
        ask = []
        for n in names:
            k = A.key(n)
            if not k or k in out:
                continue
            hit = cache.get("mb-artiste:" + k) if cache is not None else None
            if isinstance(hit, dict):
                out[k] = [(x[0], float(x[1]), bool(x[2])) for x in hit.get("styles") or []]
            else:
                out[k] = []
                ask.append((k, n))
        for i in range(0, len(ask), self.BATCH):
            part = ask[i:i + self.BATCH]
            q = " OR ".join(f'artist:"{_lucene(n)}"' for _, n in part)
            js = self.http.get_json(f"{self.BASE}/artist", {"query": q, "fmt": "json", "limit": 100}, use_cache=False)
            if not isinstance(js, dict):
                continue                                   # service indisponible : on réessaiera une autre fois
            found: dict[str, tuple[float, list]] = {}
            for a in _items(js, "artists"):
                k = A.key(_s(a.get("name")))
                names_k = {k} | {A.key(_s(x.get("name"))) for x in _items(a, "aliases")}
                hit = next((kk for kk, _n in part if kk in names_k), None)
                if hit is None:
                    continue
                st = self._weighted(a, G.W_MB_ARTIST)
                music = sum(1 for n_, _w, _t in st if self.style_in is None or self.style_in(n_))
                rank = float(a.get("score") or 0) + 25 * min(music, 4)      # l'homonyme qui fait de la musique
                if st and (hit not in found or rank > found[hit][0]):
                    found[hit] = (rank, st)
            for k, _n in part:
                out[k] = found[k][1] if k in found else []
                if cache is not None:
                    cache.put("mb-artiste:" + k, {"styles": [list(x) for x in out[k]]})
        return out

    def recordings_batch(self, items: list[tuple[str, str]]) -> dict[int, list[tuple[str, float, bool]]]:
        """Styles de plusieurs morceaux (artiste, titre) en une requête : {indice: styles}."""
        parts = []
        for artist, title in items:
            base = identity.version(title)["base"] or title
            who = (A.split(artist) or [artist])[0]
            parts.append(f'(recording:"{_lucene(base)}" AND artist:"{_lucene(who)}")')
        js = self.http.get_json(f"{self.BASE}/recording", {"query": " OR ".join(parts), "fmt": "json", "limit": 100})
        out: dict[int, list] = {}
        for r in _items(js, "recordings"):
            st = self._weighted(r, G.W_MB_RECORDING)
            if not st:
                continue
            for i, (artist, title) in enumerate(items):
                sc, same = match_fit(artist, title, 0, self._credit(r.get("artist-credit")), _s(r.get("title")), 0)
                if same and sc >= ACCEPT and (i not in out or sum(w for _, w, _ in st) > sum(w for _, w, _ in out[i])):
                    out[i] = st
        return out

    def artist_styles(self, artist: str) -> list[tuple[str, float, bool]]:
        js = self.http.get_json(f"{self.BASE}/artist", {"query": f'artist:"{_lucene(artist)}"',
                                                         "fmt": "json", "limit": 5})
        best = None
        for a in _items(js, "artists"):
            sc = similarity(artist, _s(a.get("name")))
            if sc >= 0.9 and int(a.get("score") or 0) >= 85 and (best is None or sc > best[0]):
                best = (sc, a)
        if not best:
            return []
        js = self.http.get_json(f"{self.BASE}/artist/{best[1]['id']}", {"inc": "genres+tags", "fmt": "json"})
        return self._weighted(js, G.W_MB_ARTIST) if isinstance(js, dict) else []

    def cover_urls(self, m: Match) -> list[str]:
        size = "1200" if self.cover_size > 500 else "500"
        urls = []
        if m.ids.get("mb_releasegroup"):
            urls.append(f"https://coverartarchive.org/release-group/{m.ids['mb_releasegroup']}/front-{size}")
        if m.ids.get("mb_release"):
            urls.append(f"https://coverartarchive.org/release/{m.ids['mb_release']}/front-{size}")
        return urls


# ======================================================================================
def find_fpcalc() -> str | None:
    exe = "fpcalc.exe" if sys.platform.startswith("win") else "fpcalc"
    local = APP_DIR / "bin" / exe
    if local.exists():
        return str(local)
    return shutil.which("fpcalc")


class AcoustID:
    URL = "https://api.acoustid.org/v2/lookup"

    def __init__(self, http: HttpClient, key: str):
        self.http = http
        self.key = (key or "").strip()
        self.fpcalc = find_fpcalc()

    @property
    def available(self) -> bool:
        return bool(self.key and self.fpcalc)

    def lookup(self, path: Path) -> Match | None:
        if not self.available:
            return None
        kwargs = {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}
        try:
            out = subprocess.run([self.fpcalc, "-json", str(path)], capture_output=True,
                                 text=True, timeout=90, **kwargs)
            data = json.loads(out.stdout)
            fp, dur = data["fingerprint"], int(round(float(data["duration"])))
        except Exception:
            return None
        js = self.http.post_json(self.URL, {"client": self.key, "duration": dur, "fingerprint": fp,
                                            "meta": "recordings releasegroups compress",
                                            "format": "json"})
        if not js or js.get("status") != "ok":
            return None
        for res in sorted(js.get("results") or [], key=lambda r: -float(r.get("score") or 0)):
            if float(res.get("score") or 0) < 0.8:
                break
            for rec in res.get("recordings") or []:
                if not rec.get("title"):
                    continue
                artist = "".join(a.get("name", "") + a.get("joinphrase", "")
                                 for a in rec.get("artists") or []).strip()
                m = Match("AcoustID", title=rec["title"], artist=artist,
                          duration=float(rec.get("duration") or 0), score=float(res["score"]))
                m.ids["mb_recording"] = rec.get("id")
                rgs = rec.get("releasegroups") or []
                rgs = sorted(rgs, key=lambda g: (g.get("type") != "Album", bool(g.get("secondarytypes"))))
                if rgs:
                    m.album = rgs[0].get("title", "")
                    m.ids["mb_releasegroup"] = rgs[0].get("id")
                return m
        return None


# ======================================================================================
class LastFM:
    URL = "https://ws.audioscrobbler.com/2.0/"

    def __init__(self, http: HttpClient, key: str):
        self.http = http
        self.key = (key or "").strip()

    @property
    def available(self) -> bool:
        return bool(self.key)

    def _tags(self, params: dict) -> list[tuple[str, int]]:
        js = self.http.get_json(self.URL, {**params, "api_key": self.key, "format": "json",
                                           "autocorrect": 1})
        if not isinstance(js, dict) or "error" in js:
            return []
        tags = (js.get("toptags") or {}).get("tag") or []
        if isinstance(tags, dict):
            tags = [tags]
        return [(t["name"], int(t.get("count") or 0)) for t in tags
                if t.get("name") and int(t.get("count") or 0) >= 10][:10]

    def top_tags(self, artist: str, title: str) -> list[tuple[str, float, bool]]:
        """Tags du morceau (ou, à défaut, de l'artiste), pondérés ; jamais « fiables » :
        un tag inconnu de styles.json (« seen live »...) ne crée pas de dossier."""
        if not self.available or not artist:
            return []
        tags = self._tags({"method": "track.gettoptags", "artist": artist, "track": title})
        if tags:
            return [(n, G.W_LASTFM_TRACK * c / 100, False) for n, c in tags]
        tags = self._tags({"method": "artist.gettoptags", "artist": artist})
        return [(n, G.W_LASTFM_ARTIST * c / 100, False) for n, c in tags]


    def artist_tags(self, artist: str) -> list[tuple[str, float, bool]]:
        if not self.available or not artist:
            return []
        return [(n, G.W_LASTFM_ARTIST * c / 100, False)
                for n, c in self._tags({"method": "artist.gettoptags", "artist": artist})]


# ======================================================================================
class Wikidata:
    """Genres des artistes connus sur Wikidata (gratuit, sans clé)."""
    API = "https://www.wikidata.org/w/api.php"
    MUSIC = ("dj", "disc jockey", "producer", "musician", "singer", "rapper", "band", "duo", "group",
             "composer", "music", "songwriter", "musical", "trio", "artist")

    def __init__(self, http: HttpClient):
        self.http = http

    def artist_genres(self, artist: str) -> list[tuple[str, float, bool]]:
        artist = real_artist(artist)
        if not artist:
            return []
        js = self.http.get_json(self.API, {"action": "wbsearchentities", "search": artist, "language": "en",
                                           "type": "item", "limit": 7, "format": "json"})
        qid = None
        for e in _items(js, "search"):
            desc = _s(e.get("description")).lower()
            if similarity(artist, _s(e.get("label"))) >= 0.9 and any(w in desc for w in self.MUSIC):
                qid = _s(e.get("id"))
                break
        if not qid:
            return []
        js = self.http.get_json(self.API, {"action": "wbgetentities", "ids": qid, "props": "claims",
                                           "format": "json"})
        claims = _d(_d(_d(_d(js).get("entities")).get(qid)).get("claims"))
        ids = []
        for c in claims.get("P136") or []:
            v = _d(_d(_d(_d(c).get("mainsnak")).get("datavalue")).get("value")).get("id")
            if isinstance(v, str) and v not in ids:
                ids.append(v)
        if not ids:
            return []
        js = self.http.get_json(self.API, {"action": "wbgetentities", "ids": "|".join(ids[:12]),
                                           "props": "labels", "languages": "en", "format": "json"})
        out = []
        for ent in _d(_d(js).get("entities")).values():
            lab = _s(_d(_d(_d(ent).get("labels")).get("en")).get("value"))
            if lab:
                out.append((lab, G.W_WIKIDATA, False))   # seuls les genres connus de styles.json comptent
        return out


# ======================================================================================
class Discogs:
    """Discogs : les « styles » des sorties (Tech House, Hard Techno, Deep House...).
    Un jeton personnel gratuit (discogs.com › Paramètres › Développeurs) est conseillé."""
    URL = "https://api.discogs.com/database/search"

    def __init__(self, http: HttpClient, token: str = "", cover_size: int = 1000):
        self.http = http
        self.token = (token or "").strip()
        self.disabled = False
        self.cover_size = cover_size

    @property
    def available(self) -> bool:
        return bool(self.token) and not self.disabled

    def _query(self, params: dict):
        headers = {"Authorization": f"Discogs token={self.token}"} if self.token else None
        status, js = self.http.get_json_status(self.URL, params, headers=headers)
        if status in (401, 403):
            self.disabled = True       # pas de jeton (ou jeton refusé) : on n'insiste pas
            return None
        return js

    def search(self, artist: str, title: str) -> Match | None:
        artist = real_artist(artist)
        if self.disabled or not title or not artist:
            return None
        base = {"type": "release", "per_page": 15}
        js = self._query({**base, "track": title, **({"artist": artist} if artist else {})})
        results = _items(js, "results")
        if not results and artist and not self.disabled:
            js = self._query({**base, "q": f"{artist} {title}"})
            results = _items(js, "results")
        matched = []
        for r in results:
            r_artist = _s(r.get("title")).partition(" - ")[0]
            if artist:
                na, nr = norm(artist), norm(r_artist)
                if similarity(artist, r_artist) < 0.6 and not (na and nr and (na in nr or nr in na)):
                    continue
            matched.append(r)
        matched = matched[:8]
        if not matched:
            return None
        counts: dict[str, int] = {}
        for r in matched:
            for st in {x for x in (r.get("style") or []) if isinstance(x, str)}:
                counts[st] = counts.get(st, 0) + 1
        m = Match("Discogs", score=0.8)      # trouvé par artiste + titre
        m.styles = [(st, G.W_DISCOGS * c / len(matched), True) for st, c in counts.items()]
        fams = {g for r in matched for g in (r.get("genre") or []) if isinstance(g, str)}
        m.styles += [(g, 0.5, True) for g in fams]
        m.genres = [n for n, _, _ in m.styles]
        for r in matched[:3]:
            img = _s(r.get("cover_image"))
            if img and not img.endswith(".gif") and "spacer" not in img:
                m.cover_urls.append(img)
        return m

    def artist_styles(self, artist: str) -> list[tuple[str, float, bool]]:
        """Styles les plus fréquents parmi toutes les sorties de l'artiste : très fiable pour les
        producteurs de musique électronique, qui restent en général dans un même style."""
        artist = real_artist(artist)
        if self.disabled or not artist:
            return []
        js = self._query({"type": "release", "artist": artist, "per_page": 50})
        rel = []
        for r in _items(js, "results"):
            r_artist = _s(r.get("title")).partition(" - ")[0]
            na, nr = norm(artist), norm(r_artist)
            if similarity(artist, r_artist) >= 0.75 or (na and nr and (na in nr or nr in na)):
                rel.append(r)
        if not rel:
            return []
        counts: dict[str, int] = {}
        for r in rel:
            for st in {x for x in (r.get("style") or []) if isinstance(x, str)}:
                counts[st] = counts.get(st, 0) + 1
        n = len(rel)
        return [(st, G.W_DISCOGS_ARTIST * c / n, True) for st, c in counts.items() if c / n >= 0.15]


# ======================================================================================
def artist_variants(artist: str, strict: bool = False) -> list[str]:
    """« A feat. B », « A & B », « A x B » -> [« A feat. B », « A »].
    strict : ne coupe pas sur « & » (« Above & Beyond » est un seul artiste)."""
    out = [artist] if artist else []
    seps = r"feat\.?|ft\.?|featuring|x|vs\.?|avec|with" + ("" if strict else "|&")
    main = re.split(r"\s+(?:" + seps + r")\s+|\s*,\s*", artist or "", flags=re.I)[0].strip()
    if main and main.lower() != (artist or "").lower():
        out.append(main)
    return out


def title_variants(title: str) -> list[str]:
    """« Titre (Extended Mix) [feat. X] » -> [original, « Titre »]."""
    out = [title] if title else []
    t2 = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", title or "")
    t2 = re.sub(r"\s+(?:feat\.?|ft\.?|featuring)\s+.*$", "", t2, flags=re.I)
    t2 = re.sub(r"\s+-\s+.*\b(?:mix|edit|version|remix|remaster(?:ed)?)\s*$", "", t2, flags=re.I)
    t2 = re.sub(r"\s{2,}", " ", t2).strip(" -")
    if t2 and t2.lower() != (title or "").lower():
        out.append(t2)
    return out


def prepare_identity(t: Track, clean: bool = True) -> None:
    identity.prepare(t, clean)


class Enricher:
    """Identifie un morceau et complète ses attributs à partir des services en ligne."""

    def __init__(self, settings: Settings, mapper: GenreMapper, http: HttpClient | None = None):
        self.s = settings
        self.mapper = mapper
        self.http = http or HttpClient(settings.contact_email)
        self.deezer = Deezer(self.http, settings.cover_size, mapper.keyword_style)
        self.itunes = ITunes(self.http, settings.itunes_country, settings.cover_size)
        self.mb = MusicBrainz(self.http, settings.cover_size, mapper.canonical)
        self.acoustid = AcoustID(self.http, settings.acoustid_key)
        self.lastfm = LastFM(self.http, settings.lastfm_key)
        self.discogs = Discogs(self.http, settings.discogs_token, settings.cover_size)
        self.wikidata = Wikidata(self.http)
        self.youtube = YouTube(self.http, mapper)
        self.audius = Audius(self.http, mapper)
        self.spotify = Spotify(self.http, settings.spotify_id, settings.spotify_secret, settings.itunes_country if settings.itunes_country != "US" else "FR")

    # ----------------------------------------------------------------------------------
    def prepare_identity(self, t: Track) -> None:
        prepare_identity(t, self.s.clean_titles)

    @property
    def http_offline(self) -> bool:
        return bool(getattr(self.http, "offline", False))

    @staticmethod
    def _try(label: str, fn, *args, default=None):
        """Un service en panne ou une réponse inattendue n'arrête pas les autres recherches."""
        try:
            return fn(*args)
        except Exception as e:
            from .errlog import log_error
            log_error(f"{label} {args!r}"[:300], e)
            return default

    def _known_styles(self, t: Track, matches: list[Match]) -> list[tuple[str, float, bool]]:
        c: list[tuple[str, float, bool]] = []
        if t.existing.get("rb_genre"):
            c.append((t.existing["rb_genre"], G.W_REKORDBOX, True))
        if t.existing.get("genre"):
            c.append((t.existing["genre"], G.W_FILE_TAG_LOW if self.s.prefer_online_genre else G.W_FILE_TAG, True))
        c += list(getattr(t, "_hint_styles", []) or [])
        c += [x for m in matches for x in m.styles]
        return c

    def _need_style(self, t: Track, matches: list[Match]) -> bool:
        """Faut-il chercher plus loin ? Oui tant que le style est inconnu, général, trop large
        ou ne repose que sur un indice faible (ex. une seule voix sur MusicBrainz)."""
        return self.mapper.needs_more_weighted(self._known_styles(t, matches))

    def style_is_clear(self, t: Track) -> bool:
        """Style déjà clair sans internet : précis dans le fichier, ou artiste connu."""
        c = self.mapper.canonical(t.existing.get("rb_genre") or t.existing.get("genre") or "")
        if c and not self.mapper.is_generic(c) and G.norm_genre(t.existing.get("genre") or "") not in G.BROAD_TAGS:
            return True
        names = [A.key(n) for n in self.style_artists(t)]
        if any(k in A.knowledge()["epoques"] for k in names):
            return False                                  # a changé de style : il faut l'année
        return any(self.mapper.artist_styles(k) for k in names)

    def complete(self, t: Track) -> bool:
        """Détails laissés pour plus tard (année, label, n° de piste). True si quelque chose est venu."""
        if not getattr(t, "_pending", False):
            return False
        t._pending = False                                               # type: ignore[attr-defined]
        for m in getattr(t, "_matches", []) or []:
            if m.source == "Deezer" and not m.detailed:
                self._try("Deezer", self.deezer.details, m)
        if not t.edited:
            self.apply(t, t._matches)                                    # type: ignore[attr-defined]
        return True

    def enrich(self, t: Track) -> list[Match]:
        """Recherche rapide (Deezer : une à deux requêtes) : bon titre, album, année, pochette.
        Les recherches lentes (styles, pochettes manquantes) sont faites par lots dans refine()."""
        s = self.s
        matches: list[Match] = []
        q_artist, q_title = t.artist, t.title

        # 1) Empreinte audio : quand on ne connaît pas vraiment le morceau
        if self.acoustid.available and ("title" in t.from_filename or not t.artist):
            m = self._try("AcoustID", self.acoustid.lookup, t.path)
            if m:
                matches.append(m)
                q_artist, q_title = m.artist or q_artist, m.title or q_title

        if not q_title:
            return matches

        # 2) Deezer : bon morceau, pochette HD, album, année, label, genre
        cands: list[Match] = []
        if s.use_deezer:
            full = not self.style_is_clear(t)
            dz = self._try("Deezer", self.deezer.search, q_artist, q_title, t.duration, cands, full)
            if dz:
                matches.append(dz)
                t._pending = not dz.detailed and not dz.approx           # type: ignore[attr-defined]
        t._cands = cands                                                 # type: ignore[attr-defined]

        # 3) Discogs (avec ton jeton) : les styles précis des sorties
        if self.discogs.available and s.use_discogs and self._need_style(t, matches):
            best = next((m for m in matches if m.artist and not m.approx), None)
            dg = self._try("Discogs", self.discogs.search, best.artist if best else q_artist,
                           clean_title(best.title if best else q_title))
            if dg:
                matches.append(dg)

        t._matches = matches                                             # type: ignore[attr-defined]
        self.apply(t, matches)
        return matches

    # ----------------------------------------------------------------------------------
    def style_artists(self, t: Track) -> list[str]:
        """Artistes dont le style habituel dit quelque chose du morceau : le remixeur s'il y en a un
        (un remix de Coldplay n'est pas du rock), sinon les artistes crédités."""
        rx = identity.remixer(t.title) if identity.version(t.title)["credit"] else ""
        names = A.split(rx) if rx else A.split(real_artist(t.artist))
        return [n for n in names if real_artist(n) and len(A.key(n)) > 1][:3]

    def refine(self, tracks: list[Track], vague, on_change=lambda t: None, progress=lambda i, n: None,
               itunes_budget: int = 60) -> int:
        """Recherches lentes, par lots, pour les morceaux au style encore flou ou sans pochette :
        MusicBrainz (12 artistes ou 8 morceaux par requête), puis iTunes au compte-gouttes.
        `vague(t)` dit si le style est encore à trouver. Renvoie le nombre de morceaux améliorés."""
        s, stop = self.s, self.http.stop if hasattr(self.http, "stop") else None

        def stopped() -> bool:
            return bool(stop is not None and stop.is_set())

        def add(t: Track, m: Match) -> None:
            t._matches = list(getattr(t, "_matches", []) or []) + [m]    # type: ignore[attr-defined]
            self.apply(t, t._matches)
            touched.add(id(t))
            on_change(t)
        touched: set[int] = set()
        # 0) Année, label, n° de piste des morceaux déjà bien classés
        later = [t for t in tracks if getattr(t, "_pending", False)]
        if later and not stopped():
            progress(0, len(later))
            with ThreadPoolExecutor(max_workers=8) as ex:
                for i, (t, ok) in enumerate(zip(later, ex.map(lambda t: not stopped() and self.complete(t), later)), 1):
                    if ok:
                        on_change(t)
                    if i % 5 == 0:
                        progress(i, len(later))
        todo = [t for t in tracks if vague(t)]
        no_match = [t for t in tracks if not any(m.title for m in getattr(t, "_matches", []) or [])]
        by_artist: dict[str, list[Track]] = {}
        if s.use_musicbrainz:
            shown: dict[str, str] = {}
            for t in todo:
                for n in self.style_artists(t):
                    by_artist.setdefault(A.key(n), []).append(t)
                    shown.setdefault(A.key(n), n)
        n_art = -(-len(by_artist) // MusicBrainz.BATCH)
        more = [t for t in tracks if self._wants_more(t, vague)] if s.use_youtube or s.use_audius else []
        total = n_art + -(-len(todo) // 8) + min(len(no_match), itunes_budget) + len(more)
        step = 0
        progress(0, max(1, total))
        # 1) style habituel des artistes
        names = [shown[k] for k in by_artist] if by_artist else []
        for i in range(0, len(names), MusicBrainz.BATCH):
            if stopped():
                return len(touched)
            got = self._try("MusicBrainz", self.mb.artists_batch, names[i:i + MusicBrainz.BATCH], default={}) or {}
            for k, st in got.items():
                if st:
                    for t in by_artist.get(k, []):
                        add(t, Match(f"style de l'artiste ({shown.get(k, k)})", styles=st, genres=[n for n, _, _ in st]))
            step += 1
            progress(step, max(1, total))
        # 2) style des morceaux eux-mêmes
        todo = [t for t in todo if vague(t) and t.artist and t.title]
        if s.use_musicbrainz:
            for i in range(0, len(todo), 8):
                if stopped():
                    return len(touched)
                part = todo[i:i + 8]
                got = self._try("MusicBrainz", self.mb.recordings_batch, [(t.artist, t.title) for t in part], default={}) or {}
                for j, st in got.items():
                    add(part[j], Match("MusicBrainz", styles=st, genres=[n for n, _, _ in st]))
                step += 1
                progress(step, max(1, total))
        # 3) YouTube, puis Audius : bootlegs, mashups, vieux titres, versions de pools
        for i in range(0, len(more), 12):
            if stopped():
                return len(touched)
            part = more[i:i + 12]
            with ThreadPoolExecutor(max_workers=4) as ex:
                for t, m in zip(part, ex.map(lambda t: None if stopped() else self.wider(t), part)):
                    if m is not None:
                        add(t, m)
                        if s.fetch_covers and not t.cover_file:
                            self._try("Pochette", self.fetch_cover, t)
                            on_change(t)
                    step += 1
            progress(step, max(1, total))
        # 4) iTunes (~18 requêtes par minute) : ce qui reste introuvable
        no_match = [t for t in no_match if not any(m.title for m in getattr(t, "_matches", []) or [])]
        total -= max(0, total - step - min(len(no_match), itunes_budget))
        if s.use_itunes:
            for t in no_match[:itunes_budget]:
                if stopped():
                    return len(touched)
                it = self._try("iTunes", self.itunes.search, t.artist, t.title, t.duration)
                if it:
                    add(t, it)
                    if s.fetch_covers and not t.cover_file:
                        self._try("Pochette", self.fetch_cover, t)
                        on_change(t)
                step += 1
                progress(step, max(1, total))
        progress(max(1, total), max(1, total))
        return len(touched)

    # ----------------------------------------------------------------------------------
    def _wants_more(self, t: Track, vague) -> bool:
        """Deezer n'a rien donné de sûr, ou le style reste flou, ou il manque la pochette."""
        ms = getattr(t, "_matches", []) or []
        if any(m.source in ("YouTube", "Audius") for m in ms):
            return False
        if not any(m.title and not m.approx for m in ms) or vague(t):
            return True
        return bool(self.s.fetch_covers and not t.cover_file and not t.has_cover)

    def _hint(self, t: Track) -> str:
        """Style du dossier d'où vient le morceau : aide à chercher un titre seul (« Heroine » + jumpstyle)."""
        st = getattr(t, "_folder_style", "") or ""
        return st if st and not self.mapper.is_generic(st) else ""

    def wider(self, t: Track) -> Match | None:
        """Le morceau ailleurs que dans les magasins. None si rien d'assez sûr."""
        artist, title = real_artist(t.artist), t.title or t.path.stem
        near = None
        if self.s.use_youtube and self.youtube.available:
            m = self._try("YouTube", self.youtube.search, artist, title, t.duration, None, self._hint(t))
            if m is not None and not m.approx:
                return m
            near = m
        if self.s.use_audius and artist:
            m = self._try("Audius", self.audius.search, artist, title, t.duration)
            if m is not None and (not m.approx or near is None):
                return m
        if near is not None and any(x.title for x in getattr(t, "_matches", []) or []):
            return None                                                    # déjà un morceau proche : rien de mieux
        return near

    def deep_search(self, t: Track, log=None) -> bool:
        """Recherche approfondie pour un style inconnu ou trop vague :
        1) variantes du titre/de l'artiste (sans « (Extended Mix) », « feat. », artiste principal...)
        2) style de l'artiste : ses autres sorties sur Discogs, MusicBrainz, Last.fm, puis Deezer.
        Renvoie True si de nouvelles pistes de style ont été trouvées."""
        s = self.s
        matches: list[Match] = list(getattr(t, "_matches", []) or [])
        n_before = sum(len(m.styles) for m in matches)
        have_ident = any(m.source in ("Deezer", "iTunes", "MusicBrainz", "AcoustID") for m in matches)
        artists = artist_variants(real_artist(t.artist))
        titles = title_variants(t.title)
        tried = {(t.artist.lower(), t.title.lower())}

        def need() -> bool:
            return self._need_style(t, matches)

        # 1) Le morceau lui-même, avec d'autres formulations
        for a in artists or [""]:
            for ti in titles:
                if (a.lower(), ti.lower()) in tried or not need():
                    continue
                tried.add((a.lower(), ti.lower()))
                if s.use_deezer and not have_ident:
                    dz = self._try("Deezer", self.deezer.search, a, ti, t.duration)
                    if dz:
                        matches.append(dz)
                        have_ident = True
                if s.use_discogs and self.discogs.available:
                    dg = self._try("Discogs", self.discogs.search, a, ti)
                    if dg:
                        matches.append(dg)
                if s.use_musicbrainz and need():
                    mb = self._try("MusicBrainz", self.mb.search, a, ti, t.duration)
                    if mb:
                        self._try("MusicBrainz", self.mb.enrich, mb)
                        mb.cover_urls = self.mb.cover_urls(mb)
                        matches.append(mb)
                        have_ident = True

        # (YouTube et Audius : même si le style est connu, quand le morceau n'a pas été trouvé)
        if not any(m.source in ("YouTube", "Audius") for m in matches) and \
                (need() or not any(m.title and not m.approx for m in matches)):
            more = self.wider(t)
            if more is not None:
                matches.append(more)

        # 2) Le style de l'artiste
        for a in artist_variants(real_artist(t.artist), strict=True):
            if not need():
                break
            artist_styles: list[tuple[str, float, bool]] = []
            if s.use_discogs and self.discogs.available:
                artist_styles += self._try("Discogs", self.discogs.artist_styles, a, default=[])
            if s.use_musicbrainz:
                artist_styles += self._try("MusicBrainz", self.mb.artist_styles, a, default=[])
            artist_styles += self._try("Wikidata", self.wikidata.artist_genres, a, default=[])
            if self.lastfm.available:
                artist_styles += self._try("Last.fm", self.lastfm.artist_tags, a, default=[])
            if not artist_styles and s.use_deezer:
                artist_styles += self._try("Deezer", self.deezer.artist_genres, a, default=[])
            if artist_styles:
                matches.append(Match(f"style de l'artiste ({a})", styles=artist_styles,
                                     genres=[n for n, _, _ in artist_styles]))

        # 3) iTunes donne souvent « House », « Techno »... plus précis que « Electro » (Deezer)
        if s.use_itunes and need() and not any(m.source == "iTunes" for m in matches):
            for a in (artists or [""])[:1]:
                for ti in titles[-1:]:
                    it = self._try("iTunes", self.itunes.search, a, ti, t.duration)
                    if it:
                        matches.append(it)

        t._matches = matches                                             # type: ignore[attr-defined]
        self.apply(t, matches)
        return sum(len(m.styles) for m in matches) > n_before

    @staticmethod
    def _credit(mine: str, found: str) -> str:
        """Garde tous les artistes crédités (« Timmy Trumpet & Savage ») même si le site ne donne
        que le principal, avec son écriture officielle."""
        found = A.tidy(found)
        if not mine or not found:
            return found or mine
        names = A.split(mine)
        kf = A.key(found)
        if len(names) > 1 and any(A.key(n) == kf for n in names):
            return re.sub("|".join(re.escape(n) for n in names if A.key(n) == kf), lambda _m: found, mine, count=1)
        return found

    # ----------------------------------------------------------------------------------
    def apply(self, t: Track, matches: list[Match]) -> None:
        s = self.s
        exact = [m for m in matches if m.title and not m.approx]
        ident = [m for m in matches if m.title]
        t._approx = bool(ident) and not exact                            # type: ignore[attr-defined]
        if ident:
            t.match_score = max(m.score for m in (exact or ident))
        for m in matches:
            t.add_source(m.source)

        done: set[str] = set()     # le 1er résultat (le plus fiable) qui fournit un champ l'emporte

        def fill(field_name: str, value, identity: bool = False, extra: tuple = ()):
            if not value or field_name in done:
                return
            current = getattr(t, field_name)
            # Ne pas perdre la version (« Extended Mix ») ni les invités (« feat. ») déjà connus
            if identity and current and field_name == "title" and _MIXINFO.search(current) \
                    and not _MIXINFO.search(value):
                done.add(field_name)
                return
            if identity and current and field_name == "artist" and isinstance(value, str) \
                    and isinstance(current, str):
                low_v, low_c = strip_accents(value).lower().strip(), strip_accents(current).lower().strip()
            else:
                low_v = low_c = ""
            if low_v and low_v in low_c and low_v != low_c:
                done.add(field_name)
                return
            replace = (not current) or s.overwrite_tags or (identity and field_name in t.from_filename) \
                or field_name in getattr(t, "_weak", ())                 # (année d'un pack, pas du morceau)
            done.add(field_name)
            if replace:
                setattr(t, field_name, value)
                t.from_filename.discard(field_name)
                for f_name, f_value in extra:
                    if f_value:
                        setattr(t, f_name, f_value)

        # Nom de fichier « Titre - Artiste (Remix) » : internet donne l'artiste et le titre dans
        # l'autre sens. On remet les deux à l'endroit en gardant la version (« (Remix) »).
        if ident and {"artist", "title"} <= t.from_filename and t.artist and t.title:
            m = ident[0]
            mix = _MIXINFO.search(t.title)
            mix_txt = t.title[mix.start():].strip() if mix else ""
            base_title = (t.title[:mix.start()] if mix else t.title).strip(" -")
            if m.artist and m.title and artist_similarity(base_title, m.artist) >= 0.9 \
                    and similarity(t.artist, identity.version(m.title)["base"]) >= 0.85:
                new_title = identity.version(m.title)["base"] if m.approx else \
                    clean_title(m.title) if s.clean_titles else m.title
                if mix_txt and not re.search(r"remix|bootleg|edit|\bmix\b|rework|flip|hardstyle", new_title, re.I):
                    new_title = f"{new_title} {mix_txt}"
                t.artist, t.title = self._credit(base_title, m.artist), new_title
                t.from_filename.discard("artist")
                t.from_filename.discard("title")
                done.update(("artist", "title"))
        for m in exact:
            if not m.soft or not t.artist:                 # (titre d'une vidéo : seulement si le fichier ne dit pas de qui il est)
                if not m.ids.get("chaine"):
                    fill("artist", self._credit(t.artist, m.artist), identity=True)
                fill("title", clean_title(m.title) if s.clean_titles else m.title, identity=True)
            fill("album", m.album)
            fill("albumartist", m.albumartist)
            if m.year and m.year.isdigit() and m.year != "0000":
                fill("year", m.year)
            fill("tracknumber", m.tracknumber, extra=(("tracktotal", m.tracktotal),))
            fill("discnumber", m.discnumber, extra=(("disctotal", m.disctotal),))
            fill("isrc", m.isrc)
            fill("label", m.label)
        # BPM de Deezer : gardé en réserve, utilisé si l'analyse locale est désactivée ou échoue
        t._online_bpm = next((m.bpm for m in matches if m.bpm), 0.0)   # type: ignore[attr-defined]
        t._online_styles = [x for m in matches if not m.approx for x in m.styles]   # type: ignore[attr-defined]
        # Deezer donne l'artiste principal seul ; Apple écrit tout le monde (« A & B » n'est alors pas forcément un duo)
        main = next((m.artist for m in exact if m.artist and (m.source == "Deezer" or m.source == "iTunes" and len(A.split(m.artist)) == 1)), "")
        if main:                                 # artiste principal officiel (dossiers par artiste)
            t.main_artist = A.primary(t.artist, main)
        t._cover_urls = [u for m in matches for u in m.cover_urls]       # type: ignore[attr-defined]
        # (adresse, fiabilité de la correspondance, source) : les pochettes des résultats les plus
        # sûrs sont essayées en premier
        prio = {"Deezer": 0, "iTunes": 1, "MusicBrainz": 2, "AcoustID": 2, "Discogs": 3, "Audius": 4}
        cands = [(u, m.score, m.source) for m in matches for u in m.cover_urls]
        t._cover_cands = sorted(cands, key=lambda c: (c[2] == "YouTube", -round(c[1], 1), prio.get(c[2], 9)))  # type: ignore

    # ----------------------------------------------------------------------------------
    # Autres résultats : pour choisir soi-même quand l'analyse a pris un homonyme
    # ----------------------------------------------------------------------------------
    @staticmethod
    def _same(a: Match, b: Match) -> bool:
        if a.source == b.source and a.ids and b.ids:
            ka, kb = (next((x.ids[k] for k in ("deezer_track", "itunes_track", "youtube", "audius") if x.ids.get(k)), None) for x in (a, b))
            if ka and ka == kb:
                return True
        # même titre, même album, même durée : un seul choix à l'écran
        return a.source == b.source and norm(a.title) == norm(b.title) and norm(a.artist) == norm(b.artist) and \
            norm(a.album) == norm(b.album) and abs((a.duration or 0) - (b.duration or 0)) <= 2

    def alternatives(self, t: Track, limit: int = 40, q: str = "") -> list[Match]:
        """Les résultats retenus par l'analyse (marqués `used`) et les autres candidats de tous les sites,
        du plus probable au moins probable. `q` : chercher ce texte-là à la place."""
        artist, title = real_artist(t.artist), clean_title(t.title or t.path.stem)
        used = [m for m in getattr(t, "_matches", []) or [] if m.title]
        cands: list[Match] = [] if q else list(getattr(t, "_cands", None) or [])
        s, dur, jobs = self.s, t.duration, []
        if q:
            sp = re.split(r"\s+[-–—]\s+", q, maxsplit=1)
            qa, qt = sp if len(sp) == 2 else ("", q)
        if s.use_deezer and (q or len(cands) < 5):
            jobs.append(("Deezer", self.deezer.anything, q, dur) if q else ("Deezer", self.deezer.candidates, artist, title, dur))
        if s.use_itunes:
            jobs.append(("iTunes", self.itunes.candidates, qa, qt, dur) if q else ("iTunes", self.itunes.candidates, artist, title, dur))
        if s.use_youtube:
            jobs.append(("YouTube", self.youtube.anything, q, dur) if q else ("YouTube", self.youtube.candidates, artist, title, dur, self._hint(t)))
        if s.use_audius:
            jobs.append(("Audius", self.audius.anything, q, dur) if q else ("Audius", self.audius.candidates, artist, title, dur))
        if s.use_spotify and self.spotify.available:
            jobs.append(("Spotify", self.spotify.anything, q, dur) if q else ("Spotify", self.spotify.candidates, artist, title, dur))
        apart: list[Match] = []                                            # Spotify veut ses résultats à part, avec son nom
        if jobs:                                                           # tous les sites en même temps
            with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
                for j, found in zip(jobs, ex.map(lambda j: self._try(j[0], j[1], *j[2:], default=[]) or [], jobs)):
                    if j[0] == "Spotify":
                        apart = found
                    else:
                        cands += found
        out: list[Match] = []
        for m in used:
            m.used = True
            if not q:
                out.append(m)
        for c in cands:
            hit = next((u for u in used if self._same(u, c)), None)
            if hit is not None:
                if not hit.thumb:
                    hit.thumb, hit.preview, hit.link = c.thumb, c.preview, c.link
                if not q or any(o is hit for o in out):
                    continue
                c = hit                                                    # (recherche libre : à sa place dans la liste)
            if q:
                c.score = max(c.score, 0.9 * similarity(norm(q), norm(f"{c.artist} {c.title}")))
            if not any(self._same(c, o) for o in out if not o.used or c.used):
                out.append(c)
        dur = t.duration or 0

        def key(m: Match):
            close = bool(dur and m.duration and abs(dur - m.duration) <= 3)
            return (not m.used and not q, -(round(m.score, 2) + (0.15 if close else 0)))
        out.sort(key=key)
        return out[:limit] + apart

    def twin(self, m: Match) -> Match | None:
        """Le même enregistrement que ce résultat Spotify, sur un site dont on peut reprendre les infos."""
        if m.isrc:
            it = self._try("Deezer", lambda u: self.http.get_json(u, use_cache=False, now=True), f"{self.deezer.BASE}/track/isrc:{m.isrc}")
            if isinstance(it, dict) and it.get("id") and not it.get("error"):
                return self.deezer._from_item(it, 1.0)
        found = []
        for name, site in (("Deezer", self.deezer), ("iTunes", self.itunes)):
            found += self._try(name, site.candidates, m.artist, m.title, m.duration, default=[]) or []
        found = [x for x in found if not x.approx and x.score >= ACCEPT]
        return max(found, key=lambda x: x.score, default=None)

    def style_of(self, m: Match) -> str:
        """Le style (de ta liste) qu'indique ce résultat, sinon son genre tel quel."""
        names = [n for n, _, _ in m.styles] or list(m.genres)
        for n in names:
            c = self.mapper.canonical(n)
            if c:
                return c
        return names[0] if names else ""

    def details(self, m: Match) -> Match:
        if m.source == "Deezer" and not m.detailed:
            self._try("Deezer", self.deezer.details, m)
        elif m.source == "YouTube" and not m.detailed:
            self._try("YouTube", self.youtube.details, m)
        return m

    def cover_bytes(self, url: str) -> bytes | None:
        """Image d'une pochette ; celle d'une vidéo est recadrée au carré."""
        data = self._try("Pochette", self.http.get_bytes, url)
        return covers.square(data) if data and "i.ytimg.com/" in url else data

    def use_match(self, t: Track, m: Match, parts: set[str]) -> list[str]:
        """Reprend ce que l'utilisateur a choisi dans un résultat : "cover", "album" (album,
        année, n°, label, ISRC), "style", "identity" (titre et artiste). Renvoie ce qui a changé."""
        self.details(m)
        done = []
        if "identity" in parts:
            if m.artist and m.artist != t.artist:
                t.artist = m.artist
                done.append("artiste")
            title = clean_title(m.title) if self.s.clean_titles else m.title
            if title and title != t.title:
                t.title = title
                done.append("titre")
            t.from_filename.discard("artist")
            t.from_filename.discard("title")
        if "album" in parts:
            for f in ("album", "albumartist", "label", "isrc"):
                v = getattr(m, f)
                if v and v != getattr(t, f):
                    setattr(t, f, v)
                    done.append({"album": "album", "albumartist": "artiste de l'album",
                                 "label": "label", "isrc": "ISRC"}[f])
            if m.year and m.year.isdigit() and m.year != t.year:
                t.year = m.year
                done.append("année")
            if m.tracknumber:
                t.tracknumber, t.tracktotal = m.tracknumber, m.tracktotal or t.tracktotal
            if m.discnumber:
                t.discnumber, t.disctotal = m.discnumber, m.disctotal or t.disctotal
        if "style" in parts:
            g = self.style_of(m)
            precise = t.genre and t.genre != self.s.unknown_genre and not self.mapper.is_generic(t.genre)
            # « Électro » de Deezer ne remplace pas « Hard Techno » (déjà plus précis), mais bien
            # « Pop » venu d'un homonyme
            keep = precise and self.mapper.is_generic(g) and g in ("Électro", "Dance", "EDM") \
                and self.mapper.bpm_range(t.genre) is not None
            if g and g != t.genre and parts != {"style"} and keep:
                done.append(f"style gardé ({t.genre}, plus précis que {g})")
            elif g and g != t.genre:
                t.genre, t.genre_raw = g, ", ".join(m.genres) or g
                t._style_locked = True                                       # type: ignore[attr-defined]
                done.append(f"style ({g})")
        if "cover" in parts:
            why = "pas de pochette"
            for url in m.cover_urls:
                data = self.cover_bytes(url)
                if not data:
                    why = "téléchargement impossible"
                    continue
                why = covers.check(data)
                if why:
                    continue
                path = covers.store(data, self.s.cover_size)
                if path:
                    t.cover_file = path
                    t.cover_source = f"{m.source} (choisie) ({url})"
                    t._cover_embedded = False                                 # type: ignore[attr-defined]
                    done.append("pochette")
                    break
            else:
                done.append(f"pochette refusée : {why}")
        if done:
            t.add_source(f"{m.source} (choisi)")
            t.edited = True
            for u in getattr(t, "_matches", []) or []:
                u.used = False
            m.used = True
            if m not in (getattr(t, "_matches", None) or []):
                t._matches = [m] + list(getattr(t, "_matches", []) or [])    # type: ignore[attr-defined]
        return done

    # ----------------------------------------------------------------------------------
    def fetch_cover(self, t: Track) -> bool:
        """Télécharge et VÉRIFIE la pochette : bon morceau (correspondance sûre), image valide,
        au moins 300 px, carrée, pas une image vide. La première qui passe est gardée."""
        if t.cover_file or (t.has_cover and not self.s.replace_existing_cover):
            return False
        cands = getattr(t, "_cover_cands", None)
        if cands is None:
            cands = [(u, ACCEPT, "?") for u in getattr(t, "_cover_urls", []) or []]
        refused = []
        for url, score, source in cands:
            if not isinstance(url, str) or not url.startswith("http"):
                continue
            if score < ACCEPT:
                refused.append(f"{source} : morceau incertain")
                continue
            if source == "YouTube" and t.has_cover and "cover" not in (getattr(t, "_ads", None) or {}):
                continue                                         # l'image d'une vidéo ne remplace jamais une vraie pochette
            data = self.cover_bytes(url)
            if not data:
                continue
            why = covers.check(data)
            if why:
                refused.append(f"{source} : {why}")
                continue
            path = covers.store(data, self.s.cover_size)
            if path:
                t.cover_file = path
                t.cover_source = f"{source} ({url})"
                return True
        if refused:
            t._cover_refused = refused                               # type: ignore[attr-defined]
        return False
