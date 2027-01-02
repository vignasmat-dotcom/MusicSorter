"""Versions longues manquantes : tes morceaux courts (radio edit, clip, version album) dont une version
Extended existe en ligne. Une à deux requêtes Deezer par morceau, retenues pendant des semaines."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import artists as A
from . import extraits, identity, versions
from .config import data_dir
from .online import ACCEPT, match_fit
from .textutil import norm

SHORT = 285                   # au-delà de 4 min 45, un morceau est déjà en version longue
GAIN = 40                     # secondes de plus au minimum
AGAIN = 45 * 86400            # un morceau sans version longue est revérifié après 45 jours
_LONG = re.compile(r"\b(?:extended|club\s+mix|original\s+(?:club\s+)?(?:mix|version)|full\s+(?:length|version)|long\s+version|12\s*(?:\"|''|inch))", re.I)
_NOT = re.compile(r"\b(?:live|a\s?capp?ella|instrumental|karaoke|slowed|sped|nightcore|8d|cover|tribute|megamix|mixed|continuous|commentary)\b", re.I)
_lock = threading.RLock()


def _path():
    return data_dir() / "versions-longues.json"


def _load() -> dict:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            return {}
        for e in (d.get("morceaux") or {}).values():           # avant la 6.4 : adresses d'extraits périmées
            r = e.get("r") if isinstance(e, dict) else None
            if isinstance(r, dict) and str(r.get("preview") or "").startswith("http"):
                m = re.search(r"/track/(\d+)", str(r.get("link") or ""))
                r["preview"] = extraits.link("deezer", m and m.group(1), r.get("artist") or "", r.get("title") or "", r.get("dur") or 0)
        return d
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    tmp = _path().with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, _path())
    except OSError:
        pass


def key_of(t) -> str:
    """Même morceau, quelle que soit la version (mais un remix n'est pas l'original)."""
    v = identity.version(t.title)
    names = A.split(t.artist or "")
    return f"{A.key(names[0]) if names else norm(t.artist)}|{norm(v['base'])}|{' '.join(sorted(v['credit']))}"


def is_short(t) -> bool:
    return 75 < (t.duration or 0) <= SHORT and bool(t.artist and t.title) and not _LONG.search(t.title.replace("Original Mix", "")) \
        and versions.of_track(t) in ("Original", "Radio Edit", "Remix")


class Finder:
    """`deezer` : client partagé (débit limité, cache, arrêt)."""

    def __init__(self, deezer):
        self.deezer = deezer
        self.db = _load()
        self.db.setdefault("morceaux", {})
        self.db.setdefault("non", [])

    def search(self, t) -> dict | None:
        """La meilleure version longue de ce morceau, ou None. ConnectionError sans internet."""
        v = identity.version(t.title)
        rx = identity.remixer(t.title) if v["credit"] else ""
        names = A.split(t.artist)
        who = " ".join(f"{names[0] if names else t.artist} {v['base'] or t.title} {rx}".split())
        best = None
        for q in (f"{who} extended", who):
            js = self.deezer.http.get_json(f"{self.deezer.BASE}/search", {"q": q, "limit": 25})
            if js is None:
                raise ConnectionError("hors ligne")
            for it in js.get("data") or []:
                m = self.deezer._from_item(it, 0.0)
                if m.duration < t.duration + GAIN or m.duration > 15 * 60 or _NOT.search(m.title):
                    continue
                sc, same = match_fit(t.artist, t.title, 0, m.artist, m.title, 0)
                if not same or sc < ACCEPT:
                    continue
                named = bool(_LONG.search(m.title))
                rank = (named, sc, -abs(m.duration - 360))
                if best is None or rank > best[0]:
                    best = (rank, m)
            if best and best[0][0]:
                break                                     # une vraie « Extended Mix » : inutile de chercher plus
        if not best:
            return None
        m = best[1]
        return {"title": m.title, "artist": m.artist, "album": m.album, "dur": int(m.duration), "cover": m.thumb,
                "preview": m.preview, "link": m.link, "named": best[0][0]}

    def check(self, tracks: list, progress=lambda i, n: None, stop=None, on_found=lambda: None) -> None:
        now = time.time()
        todo, seen = [], set()
        for t in self.wanted(tracks):
            k = key_of(t)
            e = self.db["morceaux"].get(k)
            if k in seen or e and (e.get("r") or now - float(e.get("t") or 0) < AGAIN):
                continue
            seen.add(k)
            todo.append((k, t))
        done, off = [0], [0]
        progress(0, len(todo))

        def one(x):
            k, t = x
            if stop is not None and stop.is_set() or off[0] >= 8:
                return
            try:
                r = self.search(t)
            except ConnectionError:
                off[0] += 1
                return
            with _lock:
                self.db["morceaux"][k] = {"t": round(now), "r": r}
                done[0] += 1
                progress(done[0], len(todo))
            if r:
                on_found()
        with ThreadPoolExecutor(max_workers=6) as ex:
            list(ex.map(one, todo))
        _save(self.db)
        if off[0] >= 8 and not done[0]:
            raise ConnectionError("Pas de connexion internet : impossible de chercher les versions longues.")

    def wanted(self, tracks: list) -> list:
        """Morceaux courts dont tu n'as pas déjà une version nettement plus longue."""
        longest: dict[str, float] = {}
        for t in tracks:
            if t.artist and t.title:
                k = key_of(t)
                longest[k] = max(longest.get(k, 0.0), 1e9 if "extended" in t.title.lower() else t.duration or 0.0)
        skip = set(self.db["non"])
        return [t for t in tracks if is_short(t) and longest.get(key_of(t), 0) < (t.duration or 0) + GAIN and key_of(t) not in skip]

    def results(self, tracks: list, todo: list | None = None) -> tuple[list[dict], int]:
        """(versions longues trouvées, morceaux courts pas encore vérifiés). `todo` : self.wanted(tracks), s'il est déjà connu."""
        out, left, seen = [], 0, set()
        for t in self.wanted(tracks) if todo is None else todo:
            k = key_of(t)
            e = self.db["morceaux"].get(k)
            if k in seen:
                continue
            seen.add(k)
            if not e or not e.get("r") and time.time() - float(e.get("t") or 0) >= AGAIN:
                left += 1
            elif e.get("r"):
                out.append({"key": k, "uid": t.uid, "have": int(t.duration), "mine": t.title, "by": t.artist, "rating": t.rating, "long": e["r"]})
        out.sort(key=lambda x: (-x["rating"], not x["long"].get("named"), x["by"].lower(), x["mine"].lower()))
        return out, left

    def alone(self, tracks: list, todo: list | None = None, most: int = 200) -> list[int]:
        """Les morceaux courts déjà cherchés, sans version longue en ligne : tes préférés d'abord."""
        out, seen = [], set()
        for t in self.wanted(tracks) if todo is None else todo:
            k = key_of(t)
            e = self.db["morceaux"].get(k)
            if k not in seen and e and not e.get("r"):
                seen.add(k)
                out.append(t)
        return [t.uid for t in sorted(out, key=lambda t: (-t.rating, t.artist.lower(), t.title.lower()))[:most]]

    def hide(self, key: str, back: bool = False) -> None:
        with _lock:
            self.db["non"] = [k for k in self.db["non"] if k != key] + ([] if back else [key])
            _save(self.db)
