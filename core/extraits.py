"""Extraits à écouter. Les adresses d'extraits de Deezer ne vivent qu'un quart d'heure : on en redemande une
fraîche à chaque écoute, à partir du numéro du morceau. S'il n'y en a pas, on essaie Apple Music."""
from __future__ import annotations

import os
import re
import tempfile
import threading
import time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import quote, urlparse

KEEP = 40                       # derniers extraits gardés en mémoire (~0,5 Mo chacun)…
ROOM = 60_000_000               # … sans dépasser 60 Mo (Audius donne le morceau entier)
_HOSTS = re.compile(r"(?:^|\.)(?:dzcdn\.net|deezer\.com|itunes\.apple\.com|mzstatic\.com|aaplimg\.com|audius\.co)$")


def link(source: str, id, artist: str = "", title: str = "", dur: float = 0) -> str:          # noqa: A002
    """Adresse locale, valable tout le temps, d'un extrait."""
    return f"/extrait/{source}/{quote(str(id), safe='')}?a={quote(artist or '')}&t={quote(title or '')}&d={int(dur or 0)}" if id else ""


def allowed(url: str) -> bool:
    u = urlparse(url or "")
    return u.scheme == "https" and bool(_HOSTS.search(u.hostname or ""))


class Extraits:
    """`enricher()` : renvoie l'Enricher (client internet partagé)."""

    def __init__(self, enricher):
        self.enricher = enricher
        self.lock = threading.Lock()
        self.kept: OrderedDict[str, tuple[bytes, str, float]] = OrderedDict()
        self.waves: OrderedDict[str, bytes] = OrderedDict()

    def get(self, source: str, id: str, artist: str = "", title: str = "", dur: float = 0) -> tuple[bytes, str] | None:   # noqa: A002
        """(son, type) ou None s'il n'existe aucun extrait."""
        key = f"{source}:{id}"
        with self.lock:
            hit = self.kept.get(key)
            if hit:
                self.kept.move_to_end(key)
                return hit[0], hit[1]
        for url in self._urls(source, id, artist, title, dur):
            if not allowed(url):
                continue
            data = self.enricher().http.get_bytes(url, 40_000_000 if source == "audius" else 6_000_000)
            if data and len(data) > 8000 and self._sound(data):
                kind = "audio/mp4" if data[4:8] == b"ftyp" else "audio/mpeg"
                with self.lock:
                    self.kept[key] = (data, kind, time.time())
                    while len(self.kept) > KEEP or len(self.kept) > 1 and sum(len(v[0]) for v in self.kept.values()) > ROOM:
                        self.kept.popitem(last=False)
                return data, kind
        return None

    def wave(self, source: str, id: str, artist: str = "", title: str = "", dur: float = 0) -> bytes | None:       # noqa: A002
        """Forme d'onde d'un extrait, dans les mêmes couleurs que tes morceaux."""
        key = f"{source}:{id}"
        with self.lock:
            if key in self.waves:
                return self.waves[key]
        got = self.get(source, id, artist, title, dur)
        if not got:
            return None
        from . import analysis, waves
        fd, name = tempfile.mkstemp(suffix=".m4a" if got[1] == "audio/mp4" else ".mp3", prefix="extrait-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(got[0])
            raw = waves.from_audio(*analysis.decode(Path(name)))
        except analysis.AnalysisError:
            return None
        finally:
            try:
                os.unlink(name)
            except OSError:
                pass
        with self.lock:
            self.waves[key] = raw
            while len(self.waves) > 60:
                self.waves.popitem(last=False)
        return raw

    @staticmethod
    def _sound(b: bytes) -> bool:
        return b[:3] == b"ID3" or b[4:8] == b"ftyp" or (b[0] == 0xFF and b[1] & 0xE0 == 0xE0)

    def _urls(self, source: str, id: str, artist: str, title: str, dur: float):          # noqa: A002
        enr = self.enricher()
        if source == "apple":                              # (l'adresse elle-même : celles d'Apple ne périment pas)
            yield id
        if source == "audius":
            if re.fullmatch(r"\w{2,16}", id):
                yield f"https://api.audius.co/v1/tracks/{id}/stream?app_name=MusicSorter"
            return
        if source == "deezer" and id.isdigit():
            js = enr.http.get_json(f"{enr.deezer.BASE}/track/{id}", use_cache=False, now=True)
            if isinstance(js, dict) and js.get("preview"):
                yield str(js["preview"])
            if isinstance(js, dict) and not title:
                artist, title = str((js.get("artist") or {}).get("name") or ""), str(js.get("title") or "")
                dur = float(js.get("duration") or 0)
            alt = js.get("alternative") if isinstance(js, dict) else None                 # le même titre, disponible ici
            if isinstance(alt, dict) and alt.get("preview"):
                yield str(alt["preview"])
        if title:
            m = enr._try("iTunes", enr.itunes.search, artist, title, dur)
            if m is not None and m.preview:
                yield m.preview
