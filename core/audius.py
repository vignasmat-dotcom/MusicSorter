"""Audius : site de musique libre d'accès (API publique et gratuite), riche en bootlegs et en jeunes producteurs.
Chaque morceau y porte un style précis, des mots-clés, une pochette carrée, et s'écoute en entier."""
from __future__ import annotations

import re

from . import genres as G, identity
from .textutil import clean_title


class Audius:
    BASE = "https://api.audius.co/v1"
    APP = "MusicSorter"

    def __init__(self, http, mapper=None):
        self.http = http
        self.mapper = mapper

    def tracks(self, q: str) -> list[dict]:
        q = " ".join((q or "").split())[:100]
        if not q:
            return []
        cache, key = getattr(self.http, "cache", None), "audius:" + q.lower()
        hit = cache.get(key) if cache is not None else None
        if isinstance(hit, dict):
            return hit.get("v") or []
        js = self.http.get_json(f"{self.BASE}/tracks/search", {"query": q, "limit": 10, "app_name": self.APP}, use_cache=False)
        if not isinstance(js, dict):
            return []
        out = []
        for x in js.get("data") or []:
            if not isinstance(x, dict) or not x.get("id") or x.get("is_delete") or x.get("is_unlisted"):
                continue
            art = x.get("artwork") if isinstance(x.get("artwork"), dict) else {}
            out.append({"id": str(x["id"]), "title": str(x.get("title") or ""), "by": str((x.get("user") or {}).get("name") or ""),
                        "dur": int(x.get("duration") or 0), "genre": str(x.get("genre") or ""), "tags": str(x.get("tags") or "")[:200],
                        "bpm": float(x.get("bpm") or 0), "isrc": str(x.get("isrc") or ""), "big": str(art.get("1000x1000") or ""),
                        "small": str(art.get("150x150") or ""), "link": str(x.get("permalink") or ""), "play": bool(x.get("is_streamable", True))})
        if cache is not None:
            cache.put(key, {"v": out})                                     # (le strict utile : la réponse complète est énorme)
        return out

    def match(self, x: dict, sc: float, same: bool, artist: str, title: str):
        from .online import Match
        m = Match("Audius", title=title, artist=artist, duration=float(x["dur"]), score=sc)
        m.approx, m.soft, m.detailed = not same, True, True
        m.ids, m.isrc, m.bpm = {"audius": x["id"]}, x["isrc"] if same else "", x["bpm"]
        m.thumb, m.cover_urls = x["small"], [x["big"]] if x["big"] else []
        m.link = "https://audius.co" + x["link"] if x["link"].startswith("/") else ""
        m.preview = f"/extrait/audius/{x['id']}" if x["play"] else ""
        m.genres = [x["genre"]] if x["genre"] else []
        if self.mapper is not None:
            st = self.mapper.canonical(x["genre"]) if x["genre"] else None
            if st:
                m.styles.append((st, G.W_AUDIUS * (0.4 if self.mapper.is_generic(st) else 1.0), False))
            for tag in {self.mapper.exact_style(t) for t in x["tags"].split(",")} - {None, st}:
                m.styles.append((tag, G.W_AUDIUS * 0.5, False))
        return m

    def _fits(self, x: dict, artist: str, title: str, dur: float) -> tuple[float, bool, str, str]:
        from .online import match_fit
        main = clean_title(x["title"])
        sp = re.split(r"\s+[-–—]\s+", main, maxsplit=1)
        reads = [(sp[0], sp[1])] if len(sp) == 2 and not identity._only_version(sp[1]) else []
        best = (0.0, False, "", "")
        for a, t in [*reads, (x["by"], main)]:
            sc, same = match_fit(artist, title, dur, a, t, x["dur"])
            if sc > best[0]:
                best = (sc, same, a, t)
        return best

    def search(self, artist: str, title: str, duration: float, keep: list | None = None):
        from .online import ACCEPT, _search_text
        best = None
        for x in self.tracks(_search_text(artist, title)):
            sc, same, a, t = self._fits(x, artist, title, duration)
            if keep is not None and sc >= 0.35:
                keep.append(self.match(x, sc, same, a or x["by"], t or x["title"]))
            if sc >= ACCEPT - (0 if same else 0.1) and (best is None or (same, sc) > (best[1], best[0])):
                best = (sc, same, x, a, t)
        return self.match(best[2], best[0], best[1], best[3], best[4]) if best else None

    def candidates(self, artist: str, title: str, duration: float) -> list:
        keep: list = []
        self.search(artist, title, duration, keep)
        return keep

    def anything(self, q: str, duration: float = 0) -> list:
        out = []
        for i, x in enumerate(self.tracks(q)):
            sp = re.split(r"\s+[-–—]\s+", clean_title(x["title"]), maxsplit=1)
            a, t = sp if len(sp) == 2 else (x["by"], sp[0])
            out.append(self.match(x, 0.6 - 0.02 * i + (0.2 if duration and abs(duration - x["dur"]) <= 3 else 0), True, a, t))
        return out
