"""Ce que tu écoutes vraiment : combien de fois, combien de temps, et quand. Noté pour le morceau lui-même (artiste + titre
+ version), comme les étoiles : ça reste quand le fichier est renommé ou rangé ailleurs. Rien ne sort de ton PC."""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

from .config import data_dir
from .marks import key_of

_lock = threading.RLock()
_store: "Plays | None" = None


class Plays:
    def __init__(self, path: Path):
        self.path = path
        self.since = time.time()
        self.tracks: dict[str, dict] = {}                 # clé -> {"n": écoutes, "s": secondes, "t": dernière, "m": {"2026-12": écoutes}, "a", "b"}
        self.days: dict[str, int] = {}                    # « 2026-12-31 » -> secondes écoutées
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            self.since = float(d.get("depuis") or self.since)
            self.tracks = {k: v for k, v in (d.get("morceaux") or {}).items() if isinstance(v, dict)}
            self.days = {k: int(v) for k, v in (d.get("jours") or {}).items()}
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        self._timer: threading.Timer | None = None

    def save(self) -> None:
        with _lock:
            tmp = self.path.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps({"depuis": round(self.since), "morceaux": self.tracks, "jours": self.days}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                os.replace(tmp, self.path)
            except OSError:
                pass

    def save_soon(self) -> None:
        with _lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(2.0, self.save)
            self._timer.daemon = True
            self._timer.start()

    def of(self, artist: str, title: str) -> tuple[int, float]:
        """(nombre d'écoutes, date de la dernière)"""
        e = self.tracks.get(key_of(artist, title))
        return (int(e.get("n") or 0), float(e.get("t") or 0)) if e else (0, 0.0)

    def note(self, artist: str, title: str, seconds: float = 0, count: bool = False, now: float | None = None) -> bool:
        """Ajoute des secondes d'écoute ; `count` : une écoute de plus (au moins 30 secondes, ou la moitié du morceau)."""
        k = key_of(artist, title)
        sec = max(0, min(3600, round(float(seconds or 0))))
        if not k or not (sec or count):
            return False
        now = time.time() if now is None else now
        d = datetime.fromtimestamp(now)
        with _lock:
            e = self.tracks.setdefault(k, {"a": artist, "b": title})
            e["s"] = int(e.get("s") or 0) + sec
            self.days[d.strftime("%Y-%m-%d")] = self.days.get(d.strftime("%Y-%m-%d"), 0) + sec
            if count:
                e["n"], e["t"] = int(e.get("n") or 0) + 1, round(now)
                m = e.setdefault("m", {})
                m[d.strftime("%Y-%m")] = int(m.get(d.strftime("%Y-%m")) or 0) + 1
        self.save_soon()
        return True

    def seen(self, artist: str, title: str) -> bool:
        """« Je le connais » : il ne revient plus dans les oubliés, sans compter une écoute."""
        k = key_of(artist, title)
        if not k:
            return False
        with _lock:
            self.tracks.setdefault(k, {"a": artist, "b": title})["t"] = round(time.time())
        self.save_soon()
        return True

    def in_year(self, year: int) -> dict[str, int]:
        """clé -> écoutes de l'année."""
        out = {}
        for k, e in self.tracks.items():
            n = sum(int(v) for m, v in (e.get("m") or {}).items() if m.startswith(f"{year}-"))
            if n:
                out[k] = n
        return out


def get() -> Plays:
    global _store
    p = data_dir() / "ecoutes.json"
    with _lock:
        if _store is None or _store.path != p:
            _store = Plays(p)
        return _store
