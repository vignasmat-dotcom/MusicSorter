"""Ton travail, gardé au fur et à mesure : la liste analysée, tes corrections, ce que tu as vérifié, ce qu'il reste
à écouter. Un fichier par travail, dans le dossier des réglages (jamais dans ta musique). Chaque morceau est écrit
à part : une coupure de courant fait perdre une seconde de travail, pas la liste. Une copie de secours sert si le
fichier s'abîme."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
import zlib
from dataclasses import fields
from pathlib import Path

from .config import data_dir
from .errlog import log_error
from .model import ST_DONE, ST_DUP_DONE, ST_DUPLICATE, ST_ERROR, ST_PENDING, ST_READY, ST_UNCHANGED, ST_WORKING, Track

KEEP = 15                                 # travaux gardés ; les plus vieux déjà finis partent d'abord
SKIP = {"_cands", "_alts", "_cover_cands", "_rel_memo", "_mood_memo"}      # se retrouvent tout seuls
_BLANK = Track(path=Path("x"))
_DEFAULT = {f.name: getattr(_BLANK, f.name) for f in fields(Track)}


# ======================================================================================
# Morceau <-> texte, sans rien perdre
# ======================================================================================
def _enc(v):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, Path):
        return {"§p": str(v)}
    if isinstance(v, tuple):
        return {"§t": [_enc(x) for x in v]}
    if isinstance(v, list):
        return [_enc(x) for x in v]
    if isinstance(v, (set, frozenset)):
        return {"§s": [_enc(x) for x in v]}
    if isinstance(v, dict):
        if all(isinstance(k, str) and not k.startswith("§") for k in v):
            return {k: _enc(x) for k, x in v.items()}
        return {"§d": [[_enc(k), _enc(x)] for k, x in v.items()]}
    if type(v).__name__ == "Match":
        return {"§m": {k: _enc(x) for k, x in vars(v).items() if x not in ("", 0, None, False) and x != []}}
    if hasattr(v, "item"):                                                 # nombre de numpy
        return v.item()
    raise TypeError(type(v).__name__)


_MATCH: list = []


def _match(x: dict):
    if not _MATCH:
        from .online import Match
        _MATCH[:] = [Match, {f.name for f in fields(Match)}]
    cls, known = _MATCH
    return cls(**{"source": "", **{a: _dec(b) for a, b in x.items() if a in known}})


def _dec(v):
    if v is None or isinstance(v, (str, int, float)):
        return v
    if isinstance(v, list):
        return [_dec(x) for x in v]
    if not isinstance(v, dict):
        return v
    if len(v) == 1:
        k, x = next(iter(v.items()))
        if k == "§p":
            return Path(x)
        if k == "§t":
            return tuple(_dec(y) for y in x)
        if k == "§s":
            return {_dec(y) for y in x}
        if k == "§d":
            return {_dec(a): _dec(b) for a, b in x}
        if k == "§m":
            return _match(x)
    return {k: _dec(x) for k, x in v.items()}


def pack(t: Track) -> bytes:
    out = {}
    for k, v in list(vars(t).items()):
        if k in SKIP or k in _DEFAULT and k != "path" and v == _DEFAULT[k]:
            continue
        try:
            out[k] = _enc(v)
        except (TypeError, RuntimeError):                                  # objet de passage : il se refera
            continue
    return zlib.compress(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 3)


def unpack(b: bytes) -> Track:
    d = {k: _dec(v) for k, v in json.loads(zlib.decompress(b)).items()}
    t = Track(path=d.pop("path"))
    for k, v in d.items():
        setattr(t, k, v)
    return t


def finished(t: Track) -> bool:
    return t.status not in (ST_PENDING, ST_WORKING)


def counts(tracks: list[Track]) -> dict:
    """Où en est ce travail, pour la liste des travaux."""
    out = {"n": len(tracks), "ready": 0, "doubt": 0, "done": 0, "error": 0, "seen": 0, "excl": 0}
    for t in tracks:
        if t.excluded:
            out["excl"] += 1
        elif t.status in (ST_DONE, ST_DUP_DONE):
            out["done"] += 1
        elif t.status == ST_ERROR:
            out["error"] += 1
        elif t.status in (ST_READY, ST_DUPLICATE, ST_UNCHANGED):
            out["ready"] += 1
            out["doubt"] += bool(t.doubt)
        out["seen"] += bool(t.edited)
    return out


# ======================================================================================
# Un travail = un fichier
# ======================================================================================
def folder() -> Path:
    d = data_dir() / "travaux"
    d.mkdir(parents=True, exist_ok=True)
    return d


class Work:
    def __init__(self, id: str = ""):                                      # noqa: A002
        self.id = id or f"{time.strftime('%Y%m%d-%H%M%S')}-{os.urandom(2).hex()}"
        self.path = folder() / f"{self.id}.db"
        self.lock = threading.RLock()
        self.seen: dict[int, int] = {}                                     # empreinte de ce qui est déjà écrit
        self.info: dict = {}
        self.c = sqlite3.connect(self.path, check_same_thread=False, timeout=20)
        try:
            self.c.execute("PRAGMA journal_mode=WAL")
            self.c.execute("PRAGMA synchronous=NORMAL")
            self.c.execute("CREATE TABLE IF NOT EXISTS morceaux (k INTEGER PRIMARY KEY, v BLOB)")
            self.c.execute("CREATE TABLE IF NOT EXISTS reste (p TEXT PRIMARY KEY)")
            self.c.execute("CREATE TABLE IF NOT EXISTS infos (k TEXT PRIMARY KEY, v TEXT)")
            self.c.commit()
            self.info = {k: json.loads(v) for k, v in self.c.execute("SELECT k, v FROM infos")}
        except BaseException:
            self.c.close()
            raise

    def save(self, tracks=(), gone=(), left: tuple = ((), ()), **info) -> int:
        """Écrit ce qui a changé, d'un bloc. `left` : fichiers (à écouter plus tard, écoutés)."""
        rows = []
        for t in tracks:
            b = pack(t)
            h = zlib.crc32(b)
            if self.seen.get(t.uid) != h:
                rows.append((t.uid, b))
                self.seen[t.uid] = h
        new = {k: v for k, v in info.items() if self.info.get(k) != v}
        if not (rows or gone or left[0] or left[1] or new):
            return 0
        with self.lock, self.c:
            self.c.executemany("INSERT OR REPLACE INTO morceaux VALUES (?,?)", rows)
            self.c.executemany("DELETE FROM morceaux WHERE k=?", [(g,) for g in gone])
            self.c.executemany("INSERT OR IGNORE INTO reste VALUES (?)", [(p,) for p in left[0]])
            self.c.executemany("DELETE FROM reste WHERE p=?", [(p,) for p in left[1]])
            new["saved"] = time.time()
            self.c.executemany("INSERT OR REPLACE INTO infos VALUES (?,?)", [(k, json.dumps(v, ensure_ascii=False)) for k, v in new.items()])
        for g in gone:
            self.seen.pop(g, None)
        self.info.update(new)
        return len(rows)

    def load(self) -> tuple[list[Track], list[str]]:
        """(morceaux, fichiers pas encore écoutés). Un morceau illisible est laissé de côté, pas toute la liste."""
        out, bad = [], 0
        with self.lock:
            rows = self.c.execute("SELECT k, v FROM morceaux ORDER BY k").fetchall()
            left = [r[0] for r in self.c.execute("SELECT p FROM reste")]
        for k, b in rows:
            try:
                t = unpack(b)
            except Exception:                                              # noqa: BLE001
                bad += 1
                continue
            t.uid = k
            self.seen[k] = zlib.crc32(b)
            out.append(t)
        if bad and not out:
            raise sqlite3.DatabaseError("aucun morceau lisible")
        return out, left

    def renumber(self, gone: list[int], shift: int) -> None:
        """Enlève des morceaux et décale les numéros des autres (ils servent déjà dans une autre liste)."""
        with self.lock, self.c:
            self.c.executemany("DELETE FROM morceaux WHERE k=?", [(g,) for g in gone])
            if shift:
                far = shift + 10 ** 9                                      # (en deux temps : jamais deux numéros pareils)
                self.c.execute("UPDATE morceaux SET k = k + ?", (far,))
                self.c.execute("UPDATE morceaux SET k = k - ?", (10 ** 9,))
        self.seen.clear()

    def backup(self) -> None:
        """Copie de secours, écrite à côté puis mise en place d'un coup."""
        tmp = self.path.with_suffix(".tmp")
        try:
            with self.lock:
                d = sqlite3.connect(tmp)
                try:
                    self.c.backup(d)
                finally:
                    d.close()
            os.replace(tmp, self.path.with_suffix(".secours"))
        except (OSError, sqlite3.Error) as e:
            log_error("Copie de secours du travail", e)

    def close(self) -> None:
        with self.lock:
            try:
                self.c.close()
            except sqlite3.Error:
                pass


def open_work(id: str) -> tuple["Work", list[Track], list[str], bool]:     # noqa: A002
    """(travail, morceaux, reste, repris de la copie de secours ?). Le fichier abîmé est mis de côté, jamais effacé."""
    if not re.fullmatch(r"[\w-]{4,60}", id or ""):
        raise ValueError("travail inconnu")
    p = folder() / f"{id}.db"
    try:
        if not p.exists():
            raise FileNotFoundError(p)
        w = Work(id)
        try:
            return (w, *w.load(), False)
        except BaseException:
            w.close()
            raise
    except (sqlite3.DatabaseError, FileNotFoundError) as e:
        spare = p.with_suffix(".secours")
        if not spare.exists():
            raise
        log_error(f"Travail {id} abîmé, copie de secours reprise", e)
        for s in ("", "-wal", "-shm"):
            q = Path(str(p) + s)
            if q.exists():
                os.replace(q, str(p) + f"{s}.abime")
        with open(spare, "rb") as a, open(p, "wb") as b:
            b.write(a.read())
        w = Work(id)
        return (w, *w.load(), True)


def works() -> list[dict]:
    """Les travaux gardés, le plus récent d'abord."""
    out = []
    for p in folder().glob("*.db"):
        try:
            c = sqlite3.connect(p.absolute().as_uri() + "?mode=ro", uri=True, timeout=5)
            try:
                d = {k: json.loads(v) for k, v in c.execute("SELECT k, v FROM infos")}
                left = c.execute("SELECT COUNT(*) FROM reste").fetchone()[0]
            finally:
                c.close()
        except (sqlite3.Error, ValueError):
            d, left = {"name": "Travail abîmé", "broken": True, "saved": p.stat().st_mtime}, 0
        if d.get("counts") or d.get("broken"):
            out.append({"id": p.stem, "name": d.get("name") or "", "source": d.get("source") or "", "saved": d.get("saved") or 0,
                        "left": left, "broken": bool(d.get("broken")), **(d.get("counts") or {"n": 0})})
    return sorted(out, key=lambda w: -w["saved"])


def delete(id: str) -> None:                                              # noqa: A002
    if re.fullmatch(r"[\w-]{4,60}", id or ""):
        for p in folder().glob(id + ".*"):
            try:
                p.unlink()
            except OSError:
                pass


def tidy(current: str = "") -> int:
    """Au-delà de quinze travaux, les plus vieux s'en vont : ceux qui sont finis d'abord."""
    ws = [w for w in works() if w["id"] != current]
    extra = len(ws) + bool(current) - KEEP
    for w in sorted(ws, key=lambda w: (bool(w.get("ready") or w["left"]), w["saved"]))[:max(0, extra)]:
        delete(w["id"])
    return max(0, extra)


# ---------------------------------------------------------------- lequel rouvrir au prochain lancement
def current(id: str | None = None) -> str:                                # noqa: A002
    f = folder() / "actuel"
    try:
        if id is None:
            return f.read_text(encoding="utf-8").strip()
        f.write_text(id, encoding="utf-8")
    except OSError:
        pass
    return id or ""
