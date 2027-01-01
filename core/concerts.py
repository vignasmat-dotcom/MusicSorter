"""Qui joue près de chez toi : concerts, soirées et festivals autour d'une ville que TU choisis, tes artistes en premier.
Source : l'API officielle de Ticketmaster, avec ta propre clé gratuite (5000 demandes par jour, on en fait une trentaine).
Les villes viennent d'Open-Meteo. Ne sortent de ton PC que la ville, le rayon et le nom des artistes que tu as le plus."""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import artists as A
from .config import data_dir
from .textutil import norm

TOWNS = "https://geocoding-api.open-meteo.com/v1/search"
EVENTS = "https://app.ticketmaster.com/discovery/v2/events.json"
ELECTRO = "KnvZfZ7vAvF"                    # genre « Dance/Electronic » chez Ticketmaster
FAR = 300                                  # tes artistes, on les cherche plus loin que le reste (km)
_lock = threading.RLock()
_EXTRA = re.compile(r"\b(parking|car\s*park|camping|shuttle|locker|upgrade|vip|hospitality|meet\s*(?:&|and)\s*greet|package|premium|busticket|navette|garage|comfort)\b", re.I)


class Refused(Exception):
    """La clé n'est pas acceptée, ou le quota du jour est passé."""


def _path() -> Path:
    return data_dir() / "concerts.json"


def _load() -> dict:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    tmp = _path().with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, _path())
    except OSError:
        pass


def km(a: float, b: float, c: float, d: float) -> float:
    """Distance à vol d'oiseau entre deux points (latitude, longitude)."""
    p, q = math.radians(a), math.radians(c)
    x = math.sin((q - p) / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(math.radians(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(min(1.0, x)))


def geohash(lat: float, lon: float, n: int = 8) -> str:
    """Un point écrit en quelques lettres : c'est ce que demande Ticketmaster."""
    lo, hi, out, bit, ch, even = [-90.0, -180.0], [90.0, 180.0], "", 0, 0, True
    while len(out) < n:
        i, v = (1, lon) if even else (0, lat)
        mid = (lo[i] + hi[i]) / 2
        ch = ch * 2 + (v >= mid)
        if v >= mid:
            lo[i] = mid
        else:
            hi[i] = mid
        even, bit = not even, bit + 1
        if bit == 5:
            out += "0123456789bcdefghjkmnpqrstuvwxyz"[ch]
            bit = ch = 0
    return out


def towns(http, q: str, lang: str = "fr") -> list[dict]:
    """Villes qui portent ce nom, les plus grandes d'abord."""
    q = " ".join((q or "").split())[:80]
    if len(q) < 2:
        return []
    js = http.get_json(TOWNS, {"name": q, "count": 8, "language": lang, "format": "json"}, now=True)
    if js is None:
        raise ConnectionError("hors ligne")
    return [{"name": r["name"], "region": r.get("admin2") or r.get("admin1") or "", "country": r.get("country") or "", "cc": r.get("country_code") or "",
             "lat": round(float(r["latitude"]), 4), "lon": round(float(r["longitude"]), 4)} for r in js.get("results") or [] if r.get("name") and r.get("latitude") is not None]


def _hour(v) -> str:
    if isinstance(v, dict):
        return f"{int(v.get('hourOfDay') or 0):02d}:{int(v.get('minuteOfHour') or 0):02d}"
    m = re.match(r"(\d{2}:\d{2})", str(v or ""))
    return m.group(1) if m else ""


def _image(e: dict) -> str:
    im = [i for i in e.get("images") or [] if str(i.get("url") or "").startswith("https://")]
    im.sort(key=lambda i: (i.get("ratio") != "16_9", bool(i.get("fallback")), abs(int(i.get("width") or 0) - 640)))
    return im[0]["url"] if im else ""


def read(e: dict, lat: float, lon: float, mine: dict[str, tuple[str, int]]) -> dict | None:
    """Une date de Ticketmaster, réduite à l'essentiel. `mine` : clé -> (nom, nombre de morceaux)."""
    d, emb = e.get("dates") or {}, e.get("_embedded") or {}
    start, day = d.get("start") or {}, (d.get("start") or {}).get("localDate") or ""
    if not day or not e.get("name") or (d.get("status") or {}).get("code") in ("canceled", "cancelled"):
        return None
    v = (emb.get("venues") or [{}])[0]
    loc = v.get("location") or {}
    try:
        far = round(km(lat, lon, float(loc["latitude"]), float(loc["longitude"])))
    except (KeyError, TypeError, ValueError):
        far = None
    names = []
    for a in emb.get("attractions") or []:
        n = " ".join(str(a.get("name") or "").split())
        if n and n not in names:
            names.append(n)
    hits = {}
    for n in [*names, *([] if names else [e["name"]])]:
        for k in [A.key(n), *A.keys_of(n)]:
            if k in mine:
                hits[k] = mine[k]
    cl = (e.get("classifications") or [{}])[0]
    url = str(e.get("url") or "")
    return {"id": str(e.get("id") or ""), "name": " ".join(e["name"].split()), "day": day, "hour": "" if start.get("timeTBA") or start.get("noSpecificTime") else _hour(start.get("localTime")),
            "end": (d.get("end") or {}).get("localDate") or "", "place": v.get("name") or "", "city": (v.get("city") or {}).get("name") or "", "cc": (v.get("country") or {}).get("countryCode") or "",
            "km": far, "img": _image(e), "url": url if url.startswith("https://") else "", "who": names[:40], "mine": [{"name": n, "n": c} for n, c in sorted(hits.values(), key=lambda x: -x[1])],
            "electro": (cl.get("genre") or {}).get("id") == ELECTRO, "genre": (cl.get("genre") or {}).get("name") or "", "moved": (d.get("status") or {}).get("code") in ("postponed", "rescheduled")}


def tidy(items: list[dict]) -> list[dict]:
    """Une soirée = une ligne : sans les parkings, campings et billets VIP vendus à part."""
    best: dict[tuple, dict] = {}
    for x in items:
        lead = A.key(x["who"][0]) if x["who"] else norm(_EXTRA.sub("", x["name"]))
        k, old = (x["day"], norm(x["place"]), lead), None
        old = best.get(k)
        rank = lambda y: (bool(_EXTRA.search(y["name"])), -len(y["who"]), len(y["name"]))      # noqa: E731
        if old is None or rank(x) < rank(old):
            if old:
                x["mine"] = x["mine"] or old["mine"]
            best[k] = x
    alone = {(x["day"], norm(x["place"])) for x in best.values() if not _EXTRA.search(x["name"])}
    out = [x for x in best.values() if not _EXTRA.search(x["name"]) or (x["day"], norm(x["place"])) not in alone]
    return sorted(out, key=lambda x: (x["day"], x["hour"] or "99", x["km"] if x["km"] is not None else 9999, x["name"]))


class Agenda:
    def __init__(self, http):
        self.http = http
        self.db = _load()

    @staticmethod
    def sig(town: list, radius: int) -> str:
        return "|".join(map(str, [*town, radius]))

    def cached(self, town: list, radius: int) -> dict:
        """Ce qu'on sait déjà, sans internet. Les dates passées s'en vont."""
        d = self.db if town and self.db.get("sig") == self.sig(town, radius) else {}
        today, seen = date.today().isoformat(), set(self.db.get("vus") or [])
        return {"items": [dict(x, vu=x["id"] in seen) for x in d.get("items") or [] if max(x["day"], x.get("end") or "") >= today], "last": d.get("at") or 0}

    def seen(self, ids: list) -> None:
        with _lock:
            self.db["vus"] = list(dict.fromkeys([*map(str, ids), *(self.db.get("vus") or [])]))[:3000]
            _save(self.db)

    def _ask(self, key: str, stop=None, **q) -> dict:
        if stop is not None and stop.is_set():
            return {}
        code, js = self.http.get_json_status(EVENTS, {"apikey": key, "segmentName": "Music", "locale": "*", "unit": "km", "sort": "date,asc", **q}, use_cache=False)
        if code in (401, 403):
            raise Refused("Ticketmaster refuse cette clé. Recopie la « Consumer Key » de ton appli, sans espace.")
        if code == 429:
            raise Refused("Ta clé Ticketmaster a atteint sa limite du jour. Réessaie demain.")
        if js is None:
            raise ConnectionError("Ticketmaster ne répond pas. Es-tu connecté à internet ?")
        return js

    def check(self, key: str, town: list, radius: int, names: list[tuple[str, int]], step=lambda i, n: None, stop=None) -> list[dict]:
        """`town` : [nom, région, pays, latitude, longitude]. `names` : tes artistes, les plus présents d'abord."""
        lat, lon = float(town[3]), float(town[4])
        mine = {A.key(n): (n, c) for n, c in names}
        now = datetime.now(timezone.utc)
        when = {"startDateTime": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "endDateTime": (now + timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")}
        here = {"geoPoint": geohash(lat, lon), **when}
        top, got, total = [n for n, _ in names[:30] if len(A.key(n)) > 2], {}, 35

        def add(js: dict, only: str = "") -> None:
            for e in (js.get("_embedded") or {}).get("events") or []:
                x = read(e, lat, lon, mine)
                if x and (not only or any(A.key(m["name"]) == only for m in x["mine"])):
                    got.setdefault(x["id"], x)
        for p in range(5):                                                  # (Ticketmaster s'arrête à mille)
            js = self._ask(key, stop, radius=int(radius), size=200, page=p, **here)
            add(js)
            step(p + 1, total)
            if p + 1 >= int((js.get("page") or {}).get("totalPages") or 0):
                break
        for i, n in enumerate(top):                                         # tes artistes, même un peu plus loin
            add(self._ask(key, stop, keyword=n, radius=max(FAR, int(radius)), size=30, **here), A.key(n))
            step(5 + i, total)
        items = tidy([x for x in got.values() if x["km"] is None or x["km"] <= radius or x["mine"]])
        if stop is None or not stop.is_set():
            with _lock:
                first = self.db.get("sig") != self.sig(town, radius)
                old = {x["id"] for x in self.db.get("items") or []}
                self.db.update(sig=self.sig(town, radius), at=time.time(), items=items)
                if first:                                                    # première recherche ici : rien n'est « nouveau »
                    self.db["vus"] = list(dict.fromkeys([*(x["id"] for x in items), *old, *(self.db.get("vus") or [])]))[:3000]
                _save(self.db)
        return items
