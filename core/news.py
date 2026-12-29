"""Nouveautés de tes artistes : les dernières sorties (Deezer) des artistes de ta bibliothèque, avec
30 secondes d'extrait. Peu de requêtes : les artistes sont reconnus une fois pour toutes, et chacun
n'est revérifié qu'au bout de quelques heures."""
from __future__ import annotations

import json
import os
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from . import artists as A, extraits
from .config import data_dir
from .textutil import norm

BASE = "https://api.deezer.com"
FRESH = 12 * 3600                  # un artiste est revérifié au plus toutes les 12 h
_lock = threading.RLock()


def _path() -> Path:
    return data_dir() / "nouveautes.json"


def _load() -> dict:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    p = _path()
    tmp = p.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def library_artists(rows: list[dict], limit: int = 250) -> list[tuple[str, int]]:
    """Artistes de ta bibliothèque, des plus présents aux moins présents. Tes étoiles comptent."""
    c: Counter = Counter()
    shown: dict[str, Counter] = {}
    for r in rows:
        main = r.get("main_artist") or ""
        names = A.split(r.get("artist") or "") or [main]
        for n in names[:3]:
            k = A.key(n)
            if len(k) < 2 or k in ("various artists", "unknown", "artiste inconnu", "inconnu"):
                continue
            c[k] += 2 + (2 if A.key(main) == k else 0) + int(r.get("rating") or 0)
            shown.setdefault(k, Counter())[n] += 1
    return [(shown[k].most_common(1)[0][0], w) for k, w in c.most_common(limit)]


class News:
    """Interroge Deezer. `http` : client partagé (débit limité, cache, arrêt)."""

    def __init__(self, http):
        self.http = http
        self.db = _load()
        self.db.setdefault("artistes", {})
        self.db.setdefault("vus", [])

    def _artist_id(self, name: str) -> int:
        k = A.key(name)
        e = self.db["artistes"].get(k) or {}
        if "id" in e:
            return int(e["id"] or 0)
        js = self.http.get_json(f"{BASE}/search/artist", {"q": name, "limit": 6})
        if js is None:
            raise ConnectionError("hors ligne")
        best = 0
        same = [a for a in js.get("data") or [] if A.key(a.get("name") or "") == k]
        if same:                                          # homonymes : le plus suivi
            best = max(same, key=lambda a: int(a.get("nb_fan") or 0)).get("id") or 0
        with _lock:
            self.db["artistes"][k] = {"id": best, "nom": name}
        return int(best)

    def releases(self, name: str, force: bool = False) -> list[dict]:
        """Sorties d'un artiste, de la plus récente à la plus ancienne."""
        k = A.key(name)
        aid = self._artist_id(name)
        if not aid:
            return []
        e = self.db["artistes"][k]
        if not force and time.time() - float(e.get("t") or 0) < FRESH:
            return e.get("sorties") or []
        js = self.http.get_json(f"{BASE}/artist/{aid}/albums", {"limit": 100}, use_cache=False)
        if js is None:
            raise ConnectionError("hors ligne")
        out = []
        for al in js.get("data") or []:
            d = str(al.get("release_date") or "")
            if len(d) == 10 and d > "1950":
                out.append({"id": al.get("id"), "titre": al.get("title") or "", "date": d, "type": al.get("record_type") or "",
                            "pochette": al.get("cover_big") or al.get("cover_medium") or "", "grande": al.get("cover_xl") or "",
                            "lien": al.get("link") or f"https://www.deezer.com/album/{al.get('id')}"})
        out.sort(key=lambda a: a["date"], reverse=True)
        with _lock:
            e.update(t=time.time(), sorties=out[:12])
        return out[:12]

    def check(self, names: list[tuple[str, int]], days: int = 60, progress=lambda i, n: None, stop=None,
              force: bool = False) -> list[dict]:
        """Nouveautés des N derniers jours pour ces artistes, les plus récentes d'abord."""
        done = [0]

        def one(item):
            name, w = item
            if stop is not None and stop.is_set():
                return []
            try:
                r = [(x, name, w) for x in self.releases(name, force)]
            except ConnectionError:
                r = None
            with _lock:
                done[0] += 1
                progress(done[0], len(names))
            return r
        progress(0, len(names))
        with ThreadPoolExecutor(max_workers=6) as ex:
            found = list(ex.map(one, names))
        _save(self.db)
        if names and all(f is None for f in found):
            raise ConnectionError("Pas de connexion internet : impossible de chercher les nouveautés.")
        return self.recent([x for f in found if f for x in f], days)

    def cached(self, names: list[tuple[str, int]], days: int = 60) -> list[dict]:
        """Dernier résultat connu, sans internet."""
        items = []
        for name, w in names:
            for x in (self.db["artistes"].get(A.key(name)) or {}).get("sorties") or []:
                items.append((x, name, w))
        return self.recent(items, days)

    def last(self) -> float:
        """Date de la dernière vérification."""
        return max((float(e.get("t") or 0) for e in self.db["artistes"].values()), default=0.0)

    def recent(self, items: list[tuple[dict, str, int]], days: int) -> list[dict]:
        since = (date.today() - timedelta(days=days)).isoformat()
        seen = set(self.db["vus"])
        out: dict = {}
        for x, name, w in items:
            if x["date"] < since:
                continue
            k = (norm(x["titre"]), x["date"])              # même sortie chez plusieurs artistes
            e = out.get(k)
            if e:
                if name not in e["artistes"]:
                    e["artistes"].append(name)
                e["poids"] += w
            else:
                out[k] = {**x, "artistes": [name], "poids": w, "vu": x["id"] in seen, "avenir": x["date"] > date.today().isoformat()}
        return sorted(out.values(), key=lambda e: (e["date"], e["poids"]), reverse=True)

    def tracks(self, album_id: int) -> list[dict]:
        """Morceaux d'une sortie, avec leur extrait de 30 s."""
        js = self.http.get_json(f"{BASE}/album/{int(album_id)}/tracks", {"limit": 50}, use_cache=False)
        out = []
        for t in (js or {}).get("data") or []:
            out.append({"id": t.get("id"), "titre": t.get("title") or "", "artiste": (t.get("artist") or {}).get("name") or "",
                        "duree": int(t.get("duration") or 0), "extrait": extraits.link("deezer", t.get("id"), (t.get("artist") or {}).get("name") or "", t.get("title") or "",
                                                               t.get("duration") or 0), "muet": not t.get("preview"), "lien": t.get("link") or ""})
        return out

    def mark_seen(self, ids: list) -> None:
        with _lock:
            s = set(self.db["vus"]) | {i for i in ids if i}
            self.db["vus"] = sorted(s, key=str)[-4000:]
        _save(self.db)
