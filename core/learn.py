"""Mémoire des corrections de style faites à la main.

- par morceau : « Fisher - Losing It » corrigé en Tech House -> retrouvé tel quel la fois suivante ;
- par artiste : chaque correction compte comme une voix pour les autres morceaux de l'artiste.
Le tout est gardé dans corrections.json (dossier de données de MusicSorter).
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from .config import data_dir
from .textutil import norm

W_LEARNED_ARTIST = 4.0          # une correction pèse presque autant qu'un style choisi dans rekordbox
_MIX = re.compile(r"[\(\[][^\)\]]*(mix|edit|remaster|version|dub)[^\)\]]*[\)\]]", re.I)

_lock = threading.Lock()
_cache: "Corrections | None" = None
_cache_mtime: float | None = None
_seen: tuple = (None, 0.0)


def _path() -> Path:
    return data_dir() / "corrections.json"


def _artists(artist: str) -> list[str]:
    from .pipeline import artist_keys            # import tardif (évite une boucle d'imports)
    return artist_keys(artist)


def track_key(artist: str, title: str) -> str:
    return norm(artist or "") + "|" + norm(_MIX.sub("", title or ""))


class Corrections:
    def __init__(self, data: dict | None = None):
        data = data or {}
        self.tracks: dict[str, str] = dict(data.get("tracks") or {})
        self.artists: dict[str, dict[str, int]] = {k: dict(v) for k, v in (data.get("artists") or {}).items()}
        self.infos: dict[str, dict] = dict(data.get("infos") or {})      # clé -> {"a", "n", "t"} (synchro)

    # ------------------------------------------------------------------ lecture
    def track_style(self, artist: str, title: str) -> str | None:
        if not (artist and title):
            return None
        return self.tracks.get(track_key(artist, title))

    def artist_votes(self, artist: str) -> list[tuple[str, float, bool]]:
        out = []
        for a in _artists(artist):
            styles = self.artists.get(a)
            if not styles:
                continue
            total = sum(styles.values())
            for style, n in styles.items():
                share = n / total
                if share >= 0.3:
                    out.append((style, W_LEARNED_ARTIST * share * min(1.0, 0.5 + n / 4), True))
        return out

    def __len__(self) -> int:
        return len(self.tracks)

    # ------------------------------------------------------------------ écriture
    def record(self, artist: str, title: str, style: str, old_style: str = "", when: float = 0.0) -> None:
        style = (style or "").strip()
        if not style or not (artist or title):
            return
        key = track_key(artist, title)
        previous = self.tracks.get(key)
        self.tracks[key] = style
        self.infos[key] = {"a": artist, "n": title, "t": round(when or time.time(), 1)}
        for a in _artists(artist):
            d = self.artists.setdefault(a, {})
            if previous and previous != style and d.get(previous):
                d[previous] -= 1                       # la correction précédente est remplacée
                if d[previous] <= 0:
                    del d[previous]
            if previous != style:
                d[style] = d.get(style, 0) + 1

    def to_dict(self) -> dict:
        return {"tracks": self.tracks, "artists": self.artists, "infos": self.infos}

    def export(self) -> dict:
        """Pour la synchro : {clé: {"s": style, "t": date, "a": artiste, "n": titre}}."""
        return {k: {"s": st, **{"t": 0, "a": k.split("|")[0], "n": k.split("|")[-1]}, **(self.infos.get(k) or {})}
                for k, st in self.tracks.items()}

    def merge(self, others: dict) -> int:
        """Corrections d'un autre PC : la plus récente gagne."""
        n = 0
        with _lock:
            for k, e in (others or {}).items():
                if not isinstance(e, dict) or not e.get("s"):
                    continue
                mine = (self.infos.get(k) or {}).get("t") or 0
                if k in self.tracks and float(e.get("t") or 0) <= float(mine):
                    continue
                if self.tracks.get(k) != e["s"]:
                    n += 1
                self.record(str(e.get("a") or ""), str(e.get("n") or ""), str(e["s"]), when=float(e.get("t") or 0) or 1.0)
            if n:
                _save(self)
        return n


def get() -> Corrections:
    """Corrections enregistrées (relues si le fichier a changé)."""
    global _cache, _cache_mtime, _seen
    p, now = _path(), time.monotonic()
    with _lock:
        if _cache is not None and _seen[0] == p and now - _seen[1] < 0.2:      # (demandé pour chaque morceau : le fichier n'est pas relu si vite)
            return _cache
        _seen = (p, now)
        try:
            m = p.stat().st_mtime
        except OSError:
            m = None
        if _cache is None or m != _cache_mtime:
            data = {}
            if m is not None:
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    data = {}
            _cache, _cache_mtime = Corrections(data), m
        return _cache


def remember(artist: str, title: str, style: str, old_style: str = "") -> None:
    c = get()
    with _lock:
        c.record(artist, title, style, old_style)
        _save(c)


def forget_all() -> None:
    global _cache, _cache_mtime
    with _lock:
        try:
            _path().unlink()
        except OSError:
            pass
        _cache, _cache_mtime = Corrections(), None


def _save(c: Corrections) -> None:
    global _cache_mtime
    p = _path()
    try:
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(c.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)
        _cache_mtime = p.stat().st_mtime
    except OSError:
        pass
