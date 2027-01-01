"""Ce que tu as entendu quelque part, et les tracklists retrouvées dans des mix : deux petites listes gardées sur le PC."""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path

from .config import data_dir

MOST = {"entendus": 300, "tracklists": 120}
_lock = threading.RLock()
_kept: dict[str, "Shelf"] = {}


class Shelf:
    """Une liste d'objets, la plus récente en premier, écrite à chaque changement."""

    def __init__(self, name: str):
        self.name, self.path = name, data_dir() / f"{name}.json"
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.items = [x for x in d.get(name) or [] if isinstance(x, dict) and x.get("id")]
        except (OSError, ValueError, AttributeError):
            self.items = []

    def save(self) -> None:
        with _lock:
            tmp = self.path.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps({self.name: self.items}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                os.replace(tmp, self.path)
            except OSError:
                pass

    def put(self, x: dict) -> dict:
        with _lock:
            x.setdefault("id", uuid.uuid4().hex[:12])
            x.setdefault("t", round(time.time(), 1))
            self.items = ([x] + [y for y in self.items if y["id"] != x["id"]])[:MOST.get(self.name, 300)]
            self.save()
            return x

    def get(self, id: str) -> dict | None:                                  # noqa: A002
        return next((x for x in self.items if x["id"] == id), None)

    def drop(self, id: str) -> None:                                        # noqa: A002
        with _lock:
            self.items = [x for x in self.items if x["id"] != id]
            self.save()


def shelf(name: str) -> Shelf:
    with _lock:
        s = _kept.get(name)
        if s is None or s.path.parent != data_dir():
            s = _kept[name] = Shelf(name)
        return s


# ======================================================================================
# Une tracklist, en texte et en feuille CUE
# ======================================================================================
def clock(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def name_of(r: dict) -> str:
    """« Artiste - Titre » ; « ID - ID » pour un morceau sans nom, comme dans toutes les tracklists."""
    return f"{r['a']} - {r['b']}" if r.get("a") and r.get("b") else r.get("b") or r.get("a") or "ID - ID"


def text(rows: list[dict]) -> str:
    return "".join(f"{clock(r['s'])} {name_of(r)}\n" for r in rows)


def cue(rows: list[dict], file: Path, title: str) -> str:
    """Feuille CUE : les lecteurs et les logiciels de DJ y voient chaque morceau du mix."""
    q = lambda s: str(s or "").replace('"', "'")                                                                           # noqa: E731
    kind = {".mp3": "MP3", ".wav": "WAVE", ".aif": "AIFF", ".aiff": "AIFF"}.get(file.suffix.lower(), "WAVE")
    out = [f'TITLE "{q(title)}"', f'FILE "{q(file.name)}" {kind}']
    for i, r in enumerate(rows[:99]):
        f = int(round(max(0.0, r["s"] if i else 0.0) * 75))
        out += [f"  TRACK {i + 1:02d} AUDIO", f'    TITLE "{q(r.get("b") or "ID")}"', f'    PERFORMER "{q(r.get("a") or "ID")}"', f"    INDEX 01 {f // 4500:02d}:{f // 75 % 60:02d}:{f % 75:02d}"]
    return "\r\n".join(out) + "\r\n"
