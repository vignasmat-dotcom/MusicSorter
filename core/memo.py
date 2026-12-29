"""Mémoire des analyses : un morceau déjà écouté n'est jamais réécouté, même renommé, déplacé ou
avec d'autres tags. La clé vient du SON du fichier, pas de son nom ni de ses tags."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path

from .config import data_dir

ANALYSIS_VERSION = 6                 # à augmenter quand les algorithmes d'écoute changent
KEEP = 60000
_LOCK = threading.Lock()
_CONN: sqlite3.Connection | None = None
_CONN_PATH = ""
_KEYS: dict[tuple, str] = {}


def _db() -> sqlite3.Connection:
    global _CONN, _CONN_PATH
    p = str(data_dir() / "analyses.db")
    if _CONN is None or _CONN_PATH != p:
        c = sqlite3.connect(p, check_same_thread=False, timeout=30)
        try:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
        except sqlite3.DatabaseError:
            pass
        c.execute("CREATE TABLE IF NOT EXISTS memo (k TEXT PRIMARY KEY, ts REAL, v TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS tailles (k TEXT, n INT, PRIMARY KEY (k, n))")
        c.commit()
        _CONN, _CONN_PATH = c, p
    return _CONN


def _audio_offset(f, head: bytes, size: int) -> int:
    """Où commence le son (après les tags, qui peuvent changer de taille)."""
    if head[:3] == b"ID3":
        n = (head[6] & 127) << 21 | (head[7] & 127) << 14 | (head[8] & 127) << 7 | (head[9] & 127)
        return n + 10
    if head[4:8] == b"ftyp":                              # MP4 / M4A : on cherche la zone « mdat »
        pos = 0
        for _ in range(64):
            f.seek(pos)
            h = f.read(16)
            if len(h) < 8:
                break
            n, kind = int.from_bytes(h[:4], "big"), h[4:8]
            if n == 1:
                n = int.from_bytes(h[8:16], "big")
            if kind == b"mdat":
                return pos + 16
            if n < 8:
                break
            pos += n
    return 0


def _audio_bytes(f, head: bytes, size: int, start: int) -> int:
    """Nombre d'octets de son, sans les tags ni la pochette (0 : inconnu)."""
    if head[:4] == b"fLaC":
        pos = 4
        for _ in range(128):
            f.seek(pos)
            h = f.read(4)
            if len(h) < 4:
                return 0
            pos += 4 + int.from_bytes(h[1:4], "big")
            if h[0] & 128:                                # dernier bloc d'infos : le son commence ici
                return max(0, size - pos)
        return 0
    kind = (b"data", "little") if head[:4] == b"RIFF" else (b"SSND", "big") if head[:4] == b"FORM" else None
    if kind or head[4:8] == b"ftyp":
        pos = 12 if kind else 0
        for _ in range(64):
            f.seek(pos)
            h = f.read(16)
            if len(h) < 8:
                return 0
            if kind:
                n = int.from_bytes(h[4:8], kind[1])
                if h[:4] == kind[0]:
                    return max(0, min(n, size - pos - 8))
                pos += 8 + n + (n & 1)
                continue
            n = int.from_bytes(h[:4], "big")
            n = int.from_bytes(h[8:16], "big") if n == 1 else n or size - pos
            if h[4:8] == b"mdat":
                return max(0, min(n, size - pos) - 16)
            if n < 8:
                return 0
            pos += n
        return 0
    return max(0, size - start)


def _apart(k: str, size: int) -> str:
    """Un téléchargement interrompu commence comme le fichier entier : même empreinte, mais plus court.
    Il a droit à sa propre clé, sinon l'un prendrait l'analyse de l'autre."""
    try:
        with _LOCK:
            c = _db()
            known = [r[0] for r in c.execute("SELECT n FROM tailles WHERE k=? ORDER BY rowid", (k,))]
            if not known:                                 # analysé par une ancienne version, et coupé ? on ne s'y fie pas
                old = c.execute("SELECT v FROM memo WHERE k=?", (k,)).fetchone()
                if old and '"coupé : ' in old[0]:
                    c.execute("INSERT OR IGNORE INTO tailles VALUES (?,0)", (k,))
                    known = [0]
            near = next((n for n in known if abs(n - size) <= max(64_000, 0.015 * n)), None)
            if near is None:
                c.execute("INSERT OR IGNORE INTO tailles VALUES (?,?)", (k, size))
                c.commit()
        return k if not known or near == known[0] else f"{k}-{near or size}"
    except (sqlite3.DatabaseError, OSError):
        return k


def audio_key(path) -> str:
    """Empreinte rapide (64 Ko lus) du son d'un fichier. Vide si le fichier est illisible."""
    p = Path(path)
    try:
        st = p.stat()
        ck = (str(p), st.st_size, int(st.st_mtime))
        hit = _KEYS.get(ck)
        if hit:
            return hit
        with open(p, "rb") as f:
            head = f.read(64)
            h, start = hashlib.sha1(), 0
            if head[:4] == b"fLaC" and any(head[26:42]):
                h.update(head[26:42])                     # empreinte du son inscrite par FLAC lui-même
            elif head[:4] == b"OggS":
                f.seek(max(0, st.st_size - 200_000))
                h.update(f.read(65536))
            else:
                start = _audio_offset(f, head, st.st_size)
                f.seek(start + min(120_000, max(0, st.st_size - start) // 3))
                h.update(f.read(65536))
            n = 0 if head[:4] == b"OggS" else _audio_bytes(f, head, st.st_size, start)       # (Ogg : la fin est déjà dans l'empreinte)
        k = h.hexdigest()[:22]
        k = _apart(k, n) if n else k
        if len(_KEYS) > 50000:
            _KEYS.clear()
        _KEYS[ck] = k
        return k
    except (OSError, IndexError):
        return ""


def get(k: str) -> dict:
    if not k:
        return {}
    try:
        with _LOCK:
            row = _db().execute("SELECT v FROM memo WHERE k=?", (k,)).fetchone()
        v = json.loads(row[0]) if row else {}
        return v if v.get("v") == ANALYSIS_VERSION else {}
    except (sqlite3.DatabaseError, ValueError, OSError):
        return {}


def put(k: str, **values) -> None:
    """Ajoute des résultats à ce qui est déjà connu de ce son."""
    if not k:
        return
    cur = get(k)
    cur.update({n: v for n, v in values.items() if v is not None})
    cur["v"] = ANALYSIS_VERSION
    try:
        with _LOCK:
            c = _db()
            c.execute("INSERT OR REPLACE INTO memo VALUES (?,?,?)",
                      (k, time.time(), json.dumps(cur, ensure_ascii=False, separators=(",", ":"))))
            c.commit()
    except (sqlite3.DatabaseError, OSError, TypeError, ValueError):
        pass


def prune() -> None:
    try:
        with _LOCK:
            c = _db()
            c.execute("DELETE FROM memo WHERE k NOT IN (SELECT k FROM memo ORDER BY ts DESC LIMIT ?)", (KEEP,))
            c.execute("DELETE FROM tailles WHERE k NOT IN (SELECT substr(k, 1, 22) FROM memo)")
            c.commit()
    except (sqlite3.DatabaseError, OSError):
        pass


def close() -> None:
    global _CONN
    with _LOCK:
        if _CONN is not None:
            _CONN.close()
            _CONN = None
