"""Suivre un label : ses dernières sorties, même d'artistes que tu ne connais pas.

Deezer n'a pas de page par label. On passe donc par deux chemins : ses morceaux trouvés en cherchant le nom du label, et les artistes
qu'on y a déjà vus (chez toi ou en ligne), dont on regarde les nouveautés. Chaque sortie récente est ensuite vérifiée : son label est
écrit sur la fiche de l'album. Une fiche lue une fois est gardée pour toujours, les vérifications suivantes sont donc rapides."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from . import artists as A
from .config import data_dir
from .errlog import log_error
from .textutil import norm

FRESH = 12 * 3600                                          # un label est revérifié au plus toutes les 12 h
SPAN = 200                                                 # on garde les sorties des 200 derniers jours
CREW = 70                                                  # artistes regardés par label
MOST = 30                                                  # labels suivis au plus
_lock = threading.RLock()
_TAIL = re.compile(r"\s+(?:records?|recordings?|recs?|music|musics?|label|group|digital|bundles?|albums?|compilations?|entertainment|ltd|bv|b v|gmbh|inc|llc|uk|nl|usa?)$")
_NOT = {"", "unknown", "none", "n a", "na", "self released", "self release", "white label", "not on label", "independent", "promo", "various", "various artists", "cd", "web"}


class Offline(ConnectionError):
    """Message à montrer tel quel."""


def key(name: str) -> str:
    """« Spinnin' Records », « SPINNIN RECORDS (NL) » et « Spinnin' » sont le même label."""
    s = norm(re.sub(r"[\(\[].*?[\)\]]", " ", str(name or "")).replace("'", "").replace("’", ""))
    while s not in _NOT:
        t = _TAIL.sub("", s)
        if t == s or len(t) < 2:
            return s
        s = t
    return ""


def same(a: str, b: str) -> bool:
    """Un label co-édité compte aussi : « Dirty Workz / X-Bone »."""
    k = key(a)
    return bool(k) and any(key(p) == k for p in [b, *re.split(r"\s*(?:/|,|;|\||\bx\b|&)\s*", str(b or ""))])


def of_library(rows: list[dict], limit: int = 60) -> list[dict]:
    """Les labels de ta bibliothèque, des plus présents aux moins présents : [{name, n}]."""
    n: Counter = Counter()
    shown: dict[str, Counter] = {}
    for r in rows:
        lab = str(r.get("label") or "").strip()
        k = key(lab)
        if k and len(lab) < 60:
            n[k] += 1
            shown.setdefault(k, Counter())[lab] += 1
    return [{"name": shown[k].most_common(1)[0][0], "n": c} for k, c in n.most_common(limit)]


class Labels:
    def __init__(self, http, base: str = "https://api.deezer.com"):
        self.http, self.base = http, base
        self.db = self._load()

    # ------------------------------------------------------------------ mémoire
    @staticmethod
    def _path() -> Path:
        return data_dir() / "labels.json"

    def _load(self) -> dict:
        try:
            d = json.loads(self._path().read_text(encoding="utf-8"))
            d = d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            d = {}
        for k, v in (("labels", {}), ("albums", {}), ("vus", [])):
            if not isinstance(d.get(k), type(v)):
                d[k] = v
        return d

    def save(self) -> None:
        with _lock:
            since = (date.today() - timedelta(days=SPAN + 200)).isoformat()
            if len(self.db["albums"]) > 20000:             # (les vieilles fiches servent juste à ne pas redemander : les plus vieilles s'en vont)
                self.db["albums"] = {k: v for k, v in self.db["albums"].items() if v.get("date", "") >= since}
            p = self._path()
            tmp = p.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps(self.db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                os.replace(tmp, p)
            except OSError as e:
                log_error("Labels", e)

    # ------------------------------------------------------------------ une fiche d'album
    def _album(self, aid, hint: dict | None = None) -> dict | None:
        k = str(aid)
        e = self.db["albums"].get(k)
        if e is not None:
            return e
        al = self.http.get_json(f"{self.base}/album/{k}", use_cache=False)
        if not isinstance(al, dict):
            return None
        if al.get("error") or not al.get("title"):
            e = {"label": "", "date": ""}
        else:
            a = al.get("artist") or {}
            who = [c.get("name") for c in al.get("contributors") or [] if isinstance(c, dict) and c.get("name")] or [a.get("name") or ""]
            e = {"label": str(al.get("label") or ""), "date": str(al.get("release_date") or ""), "titre": str(al["title"]), "type": str(al.get("record_type") or ""), "n": int(al.get("nb_tracks") or 0),
                 "pochette": str(al.get("cover_big") or al.get("cover_medium") or ""), "grande": str(al.get("cover_xl") or ""), "lien": str(al.get("link") or f"https://www.deezer.com/album/{k}"),
                 "artistes": list(dict.fromkeys(str(x) for x in who if x))[:4], "aid": a.get("id") or 0}
        with _lock:
            self.db["albums"][k] = e
        return e

    # ------------------------------------------------------------------ un label
    def _look(self, name: str, crew: dict, stop, known: list, part=lambda ids: None) -> list | None:
        """Les numéros de ses sorties récentes, et les premières dès qu'on les a (`part`). None sans internet. `crew` : {numéro
        d'artiste: poids}, complété au passage. `known` : celles déjà trouvées, qui restent même si Deezer ne les redonne pas."""
        halt = lambda: stop is not None and stop.is_set()                                          # noqa: E731
        silent, albums = 0, {}
        asks = [(f"{self.base}/search", {"q": f'label:"{name}"', "limit": 100, "index": i}) for i in (0, 100, 200)] + [(f"{self.base}/search/album", {"q": f'label:"{name}"', "limit": 100})]
        for url, q in asks:
            if halt():
                return []
            js = self.http.get_json(url, q, use_cache=False)
            if js is None:
                silent += 1
                continue
            data = [x for x in js.get("data") or [] if isinstance(x, dict)]
            for x in data:
                al = x if url.endswith("/album") else x.get("album") or {}
                if al.get("id"):
                    albums[int(al["id"])] = albums.get(int(al["id"]), 0) + 1
                a = x.get("artist") or {}
                if a.get("id"):
                    crew[int(a["id"])] = crew.get(int(a["id"]), 0) + 1
            if url.endswith("/search") and len(data) < 100:
                asks[1:3] = []                             # (rien de plus à lire)
        if silent == len(asks):
            return None
        since = (date.today() - timedelta(days=SPAN)).isoformat()

        def good(ids) -> list[int]:
            A_ = self.db["albums"]
            return sorted((i for i in ids if (e := A_.get(str(i))) and e.get("date", "") >= since and same(name, e["label"])), key=lambda i: A_[str(i)]["date"], reverse=True)
        new = sorted(albums, reverse=True)[:60]            # les numéros de Deezer montent avec le temps : les plus grands sont les plus récents
        with ThreadPoolExecutor(max_workers=6) as ex:
            own = list(ex.map(lambda i: None if halt() else self._album(i), new))
            for e in own:
                if e and same(name, e["label"]) and e.get("aid"):
                    crew[int(e["aid"])] = crew.get(int(e["aid"]), 0) + 5
            part(good({*new, *known}))
            top = [a for a, _ in sorted(crew.items(), key=lambda x: -x[1])[:CREW]]

            def latest(a) -> list[int]:
                if halt():
                    return []
                js = self.http.get_json(f"{self.base}/artist/{a}/albums", {"limit": 50}, use_cache=False)
                return [int(x["id"]) for x in (js or {}).get("data") or [] if isinstance(x, dict) and x.get("id") and str(x.get("release_date") or "") >= since]
            more = {i for xs in ex.map(latest, top) for i in xs} - set(new)
            list(ex.map(lambda i: None if halt() else self._album(i), sorted(more, reverse=True)[:400]))
        return good({*new, *more, *known})

    def check(self, names: list[str], mine=lambda label: [], stop=None, tell=lambda i, n: None, force: bool = False, show=lambda: None) -> None:
        """Cherche les sorties de ces labels. `mine(label)` : les artistes de ta bibliothèque sortis chez lui. `show()` : il y a déjà
        quelque chose à montrer (un label regardé pour la première fois)."""
        bad = 0
        for i, name in enumerate(names):
            tell(i, len(names))
            if stop is not None and stop.is_set():
                break
            x = self.db["labels"].setdefault(key(name), {})
            if not force and time.time() - float(x.get("t") or 0) < FRESH:
                continue
            crew = {int(a): w for a, w in x.get("crew") or []}
            for a in mine(name)[:25]:
                js = self.http.get_json(f"{self.base}/search/artist", {"q": a, "limit": 6})
                hit = [y for y in (js or {}).get("data") or [] if A.key(y.get("name") or "") == A.key(a)]
                if hit:
                    best = int(max(hit, key=lambda y: int(y.get("nb_fan") or 0))["id"])
                    crew[best] = crew.get(best, 0) + 3

            def part(ids, x=x, name=name):
                if ids and not x.get("ids"):
                    x.update(name=name, ids=ids[:150])
                    show()
            ids = self._look(name, crew, stop, x.get("ids") or [], part)
            if ids is None:
                bad += 1
                continue
            if stop is not None and stop.is_set():
                break
            x.update(t=time.time(), name=name, ids=ids[:150], crew=[list(c) for c in sorted(crew.items(), key=lambda c: -c[1])[:CREW]])
            self.save()
        if bad and bad == len(names):
            raise Offline("Pas de connexion internet : impossible de regarder tes labels.")

    # ------------------------------------------------------------------ ce que la page montre
    def items(self, names: list[str], days: int = 60) -> list[dict]:
        """Sorties des N derniers jours, les plus récentes d'abord. Sans internet."""
        since, today, seen, out = (date.today() - timedelta(days=days)).isoformat(), date.today().isoformat(), set(self.db["vus"]), {}
        for name in names:
            for i in (self.db["labels"].get(key(name)) or {}).get("ids") or []:
                e = self.db["albums"].get(str(i))
                if not e or e["date"] < since:
                    continue
                k = (norm(e["titre"]), e["date"], tuple(A.key(a) for a in e["artistes"][:1]))
                if k not in out:
                    out[k] = {"id": i, "titre": e["titre"], "date": e["date"], "type": e["type"], "pochette": e["pochette"], "grande": e["grande"], "lien": e["lien"], "artistes": e["artistes"],
                              "label": name, "poids": e["n"], "vu": i in seen, "avenir": e["date"] > today}
        return sorted(out.values(), key=lambda e: (e["date"], e["poids"]), reverse=True)

    def last(self, names: list[str]) -> float:
        ts = [float((self.db["labels"].get(key(n)) or {}).get("t") or 0) for n in names]
        return min(ts) if ts else 0.0

    def seen(self, ids: list) -> None:
        with _lock:
            self.db["vus"] = [*dict.fromkeys([*self.db["vus"], *(int(i) for i in ids if i)])][-4000:]
        self.save()
