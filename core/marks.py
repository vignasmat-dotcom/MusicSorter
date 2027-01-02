"""Tes étoiles, tes étiquettes (« ouverture », « peak time »…) et tes notes. Elles sont retenues pour le
morceau lui-même (artiste + titre + version), pas pour un fichier : elles restent quand le fichier
est renommé, déplacé, remplacé par une meilleure version, ou analysé sur un autre PC."""
from __future__ import annotations

import json
import os
import threading
import time
from functools import lru_cache
from pathlib import Path

from .config import data_dir
from .textutil import norm_keep_version

NOTE = 400                                       # lettres au plus dans une note
_lock = threading.RLock()
_store: "Marks | None" = None


@lru_cache(maxsize=60000)
def key_of(artist: str, title: str) -> str:
    k = f"{norm_keep_version(artist or '')}|{norm_keep_version(title or '')}"
    return "" if k.startswith("|") and len(k) < 4 or k.endswith("|") else k


class Marks:
    def __init__(self, path: Path):
        self.path = path
        self.data: dict[str, dict] = {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.data = {k: v for k, v in raw.get("marques", {}).items() if isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            pass
        self._timer: threading.Timer | None = None

    def save(self) -> None:
        with _lock:
            tmp = self.path.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps({"marques": self.data}, ensure_ascii=False, separators=(",", ":")),
                               encoding="utf-8")
                os.replace(tmp, self.path)
            except OSError:
                pass

    def save_soon(self) -> None:
        """Écrit une seule fois après une rafale de changements."""
        with _lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(0.8, self.save)
            self._timer.daemon = True
            self._timer.start()

    def get(self, artist: str, title: str) -> tuple[int, list[str]]:
        e = self.data.get(key_of(artist, title)) or {}
        return int(e.get("r") or 0), list(e.get("l") or [])

    def has(self, artist: str, title: str) -> bool:
        e = self.data.get(key_of(artist, title))
        return bool(e) and ("r" in e or "l" in e)                # (« préférée » seule ne dit rien des étoiles)

    def set(self, artist: str, title: str, rating: int | None = None, labels: list | None = None) -> bool:
        k = key_of(artist, title)
        if not k:
            return False
        with _lock:
            e = dict(self.data.get(k) or {})
            if rating is not None:
                e["r"] = max(0, min(5, int(rating)))
            if labels is not None:
                e["l"] = clean(labels)
            e["t"] = round(time.time(), 1)
            e["n"] = f"{artist} - {title}".strip(" -")
            self.data[k] = e                       # (0 étoile et sans étiquette : gardé, pour la synchro)
        self.save_soon()
        return True

    def preferred(self, artist: str, title: str) -> bool:
        """Ta version préférée de ce titre (quand il existe en plusieurs versions)."""
        return bool((self.data.get(key_of(artist, title)) or {}).get("p"))

    def prefer(self, artist: str, title: str, on: bool = True) -> bool:
        k = key_of(artist, title)
        if not k:
            return False
        with _lock:
            e = dict(self.data.get(k) or {})
            if bool(e.get("p")) == on:
                return False
            e["p"], e["t"] = on, round(time.time(), 1)
            e.setdefault("n", f"{artist} - {title}".strip(" -"))
            self.data[k] = e
        self.save_soon()
        return True

    def mood(self, artist: str, title: str) -> str:
        """L'ambiance que tu as choisie pour ce morceau ("" : aucune)."""
        return str((self.data.get(key_of(artist, title)) or {}).get("m") or "")

    def moods(self) -> dict[str, str]:
        """Toutes les ambiances choisies à la main."""
        return {k: e["m"] for k, e in self.data.items() if e.get("m")}

    def set_mood(self, artist: str, title: str, mood: str) -> bool:
        k = key_of(artist, title)
        if not k:
            return False
        with _lock:
            e = dict(self.data.get(k) or {})
            if str(e.get("m") or "") == mood:
                return False
            e["m"], e["t"] = mood, round(time.time(), 1)
            e.setdefault("n", f"{artist} - {title}".strip(" -"))
            self.data[k] = e
        self.save_soon()
        return True

    def note(self, artist: str, title: str) -> str:
        """Ce que tu as écrit sur ce morceau."""
        return str((self.data.get(key_of(artist, title)) or {}).get("o") or "")

    def set_note(self, artist: str, title: str, text: str) -> bool:
        k, text = key_of(artist, title), " ".join(str(text or "").split())[:NOTE]
        if not k:
            return False
        with _lock:
            e = dict(self.data.get(k) or {})
            if str(e.get("o") or "") == text:
                return False
            e["o"], e["t"] = text, round(time.time(), 1)
            e.setdefault("n", f"{artist} - {title}".strip(" -"))
            self.data[k] = e
        self.save_soon()
        return True

    def follow(self, was: str, now: str) -> None:
        """Le titre ou l'artiste vient d'être corrigé : ta note et ton ambiance suivent (l'ancien nom garde les siennes, pour un autre fichier)."""
        with _lock:
            old, new = self.data.get(was) or {}, self.data.get(now) or {}
            keep = {x: old[x] for x in ("o", "m") if old.get(x) and not new.get(x)}
            if not now or not keep:
                return
            self.data[now] = {**new, **keep, "t": round(time.time(), 1), "n": new.get("n") or old.get("n") or ""}
        self.save_soon()

    def flash(self) -> dict[str, str]:
        """Tes décisions au tri éclair : clé -> « g » (gardé) ou « x » (mis de côté, à archiver)."""
        return {k: e["e"] for k, e in self.data.items() if e.get("e")}

    def set_flash(self, artist: str, title: str, v: str) -> bool:
        k = key_of(artist, title)
        if not k:
            return False
        with _lock:
            e = dict(self.data.get(k) or {})
            if str(e.get("e") or "") == v:
                return False
            e["e"], e["t"] = v, round(time.time(), 1)
            e.setdefault("n", f"{artist} - {title}".strip(" -"))
            self.data[k] = e
        self.save_soon()
        return True

    def merge(self, other: dict) -> int:
        """Fusionne les marques d'un autre PC : la modification la plus récente gagne. Ce qu'elle ne dit pas reste (une note écrite là-bas
        survit à des étoiles mises ici plus tard)."""
        n = 0
        with _lock:
            for k, v in (other or {}).items():
                if not isinstance(v, dict):
                    continue
                mine = self.data.get(k) or {}
                new = {**mine, **v} if float(v.get("t") or 0) > float(mine.get("t") or 0) else {**v, **mine}
                if new != mine:
                    self.data[k] = new
                    n += 1
        if n:
            self.save()
        return n

    def labels(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for e in self.data.values():
            for x in e.get("l") or []:
                out[x] = out.get(x, 0) + 1
        return out


def clean(labels) -> list[str]:
    out: list[str] = []
    for x in labels or []:
        x = " ".join(str(x).replace(";", " ").replace("#", " ").split())[:40]
        if x and x.lower() not in {o.lower() for o in out}:
            out.append(x)
    return out[:12]


def get() -> Marks:
    global _store
    p = data_dir() / "marques.json"
    with _lock:
        if _store is None or _store.path != p:
            _store = Marks(p)
        return _store


def load(t) -> None:
    """Remet tes étoiles et étiquettes sur un morceau (celles du fichier servent à défaut)."""
    m = get()
    if m.has(t.artist, t.title):
        r, labels = m.get(t.artist, t.title)
        t.rating, t.labels = r or (t.rating if "rekordbox" in t.sources else 0), labels
    elif t.rating or t.labels:                    # déjà notés dans le fichier : on les reprend
        t.labels = clean(t.labels)
