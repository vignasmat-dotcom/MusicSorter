"""Playlists intelligentes : tu donnes des règles (« Tech House, 124-128 BPM, énergie 7 et plus,
4 étoiles »), elles se remplissent et se mettent à jour toutes seules. Elles sont aussi écrites en
.m3u8 et dans rekordbox.xml."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from . import ecoutes, kick, versions, voix
from .config import ASIDE, PLAYLISTS_DIR, data_dir
from .textutil import norm, safe_component

_lock = threading.RLock()

# champ -> (nom affiché, type de règle)
FIELDS = {
    "genre": ("Style", "choice"),
    "main_artist": ("Artiste", "choice"),
    "bpm": ("BPM", "range"),
    "energy": ("Énergie", "range"),
    "mood": ("Ambiance", "choice"),
    "voice": ("Voix", "choice"),
    "kick": ("Kick", "choice"),
    "camelot": ("Tonalité", "keys"),
    "rating": ("Étoiles", "range"),
    "labels": ("Étiquettes", "choice"),
    "version": ("Version", "choice"),
    "year": ("Année", "range"),
    "added": ("Ajouté", "days"),
    "duration": ("Durée (min)", "range"),
    "quality": ("Qualité", "choice"),
    "plays": ("Écoutes", "range"),
    "text": ("Titre, artiste ou album", "text"),
    "label": ("Label", "choice"),
}
SORTS = {"artist": "Artiste", "bpm": "BPM", "camelot": "Tonalité", "energy": "Énergie", "rating": "Étoiles",
         "added": "Ajout récent", "title": "Titre", "random": "Au hasard"}

PRESETS = [
    {"name": "Peak time", "rules": [{"f": "energy", "op": "between", "v": [8, 10]}]},
    {"name": "Ouverture", "rules": [{"f": "energy", "op": "between", "v": [1, 5]}, {"f": "bpm", "op": "between", "v": [100, 125]}]},
    {"name": "Mes 4 et 5 étoiles", "rules": [{"f": "rating", "op": "between", "v": [4, 5]}]},
    {"name": "Nouveaux (30 jours)", "rules": [{"f": "added", "op": "days", "v": 30}], "sort": "added"},
    {"name": "Extended seulement", "rules": [{"f": "version", "op": "in", "v": ["Extended"]}]},
    {"name": "À racheter en vrai 320", "rules": [{"f": "quality", "op": "in", "v": ["gonflée", "faible", "abîmée"]}]},
    {"name": "Sans voix", "rules": [{"f": "voice", "op": "in", "v": ["Instrumental"]}]},
    {"name": "Kick saturé", "rules": [{"f": "kick", "op": "in", "v": ["Saturé"]}], "sort": "bpm"},
    {"name": "Planant", "rules": [{"f": "mood", "op": "in", "v": ["Planant"]}]},
    {"name": "Jamais écoutés", "rules": [{"f": "plays", "op": "between", "v": [0, 0]}], "sort": "added"},
    {"name": "Pas encore notés", "rules": [{"f": "rating", "op": "between", "v": [0, 0]}], "sort": "added"},
    {"name": "Dur (150 BPM et plus)", "rules": [{"f": "bpm", "op": "between", "v": [150, 220]}]},
]


def compatible_keys(cam: str) -> list[str]:
    """Tonalités qui se mixent avec 8A : 8A, 7A, 9A, 8B (et +2 pour monter en énergie)."""
    m = re.fullmatch(r"0?(\d{1,2})([ABab])", str(cam or "").strip())
    if not m:
        return []
    n, side = int(m.group(1)), m.group(2).upper()
    other = "B" if side == "A" else "A"
    return [f"{n}{side}", f"{(n - 2) % 12 + 1}{side}", f"{n % 12 + 1}{side}", f"{n}{other}"]


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _labels(row: dict) -> list[str]:
    v = row.get("labels")
    if isinstance(v, str):
        try:
            v = json.loads(v) if v.startswith("[") else [x.strip() for x in v.split(";") if x.strip()]
        except ValueError:
            v = []
    return list(v or [])


def value_of(row: dict, field: str):
    if field == "labels":
        return _labels(row)
    if field == "version":
        return row.get("version") or versions.detect(row.get("title") or "", row.get("mix") or "")
    if field == "voice":
        return voix.of_row(row)
    if field == "kick":
        return kick.kind(_num(row.get("kick")))
    if field == "plays":
        n = row.get("plays")
        return ecoutes.get().of(row.get("artist") or "", row.get("title") or "")[0] if n is None else n
    if field == "duration":
        return _num(row.get("duration")) / 60
    if field == "quality":
        v = row.get("verdict")
        if v is None:
            q = row.get("qinfo")
            try:
                v = (json.loads(q) if isinstance(q, str) and q else q or {}).get("verdict", "")
            except (ValueError, AttributeError):
                v = ""
        return v
    if field == "added":
        return row.get("added_at") or ""
    return row.get(field)


def match_rule(rule: dict, row: dict, now: datetime | None = None) -> bool:
    f, op, want = rule.get("f"), rule.get("op"), rule.get("v")
    have = value_of(row, f) if f != "text" else None
    if op in ("in", "not"):
        want = want if isinstance(want, list) else [want]
        if not want:
            return True
        wn = {norm(str(w)) for w in want}
        hv = {norm(str(h)) for h in (have if isinstance(have, list) else [have or ""])}
        return bool(wn & hv) == (op == "in")
    if op == "between":
        lo, hi = (list(want or []) + [None, None])[:2]
        x = _num(have)
        if not x and f not in ("rating", "energy", "plays"):
            return False
        return (lo in (None, "") or x >= _num(lo) - 1e-6) and (hi in (None, "") or x <= _num(hi) + (0.999 if f == "duration" else 1e-6))
    if op == "mix":
        return str(have or "") in compatible_keys(want if not isinstance(want, list) else (want or [""])[0])
    if op == "days":
        try:
            d = datetime.strptime(str(have)[:10], "%Y-%m-%d")
        except ValueError:
            return False
        return d >= (now or datetime.now()) - timedelta(days=_num(want) + 1)
    if op in ("has", "hasnot"):
        hay = norm(" ".join(str(row.get(k) or "") for k in ("title", "artist", "album", "comment", "label")))
        words = norm(str(want or "")).split()
        return all(w in hay for w in words) == (op == "has")
    return True


def select(playlist: dict, rows: list[dict]) -> list[dict]:
    """Morceaux d'une playlist, triés et limités."""
    rules = playlist.get("rules") or []
    test = any if playlist.get("match") == "any" else all
    now = datetime.now()
    out = [r for r in rows if not rules or test(match_rule(x, r, now) for x in rules)]
    how = playlist.get("sort") or "artist"
    if how == "random":
        import random
        random.Random(playlist.get("id") or "x").shuffle(out)
    else:
        def cam(r):
            m = re.fullmatch(r"(\d+)([AB])", str(r.get("camelot") or ""))
            return (int(m.group(1)), m.group(2)) if m else (99, "")
        keys = {
            "artist": lambda r: (norm(r.get("artist") or ""), norm(r.get("title") or "")),
            "title": lambda r: norm(r.get("title") or ""),
            "bpm": lambda r: (_num(r.get("bpm")) or 999, norm(r.get("artist") or "")),
            "camelot": lambda r: (cam(r), _num(r.get("bpm"))),
            "energy": lambda r: (_num(r.get("energy")), _num(r.get("bpm"))),
            "rating": lambda r: (-_num(r.get("rating")), norm(r.get("artist") or "")),
        }
        if how == "added":
            out.sort(key=lambda r: str(r.get("added_at") or ""), reverse=True)
        else:
            out.sort(key=keys.get(how, keys["artist"]))
    if playlist.get("unique"):                                   # une seule version par titre : ta préférée
        out = one_version(out)
    n = int(_num(playlist.get("limit")))
    return out[:n] if n > 0 else out


def one_version(rows: list[dict]) -> list[dict]:
    """Garde une seule version de chaque titre (celle que tu préfères), sans changer l'ordre."""
    from . import marks
    store, best = marks.get(), {}
    order = versions.FIRST["Extended"]
    for i, r in enumerate(rows):
        k = versions.song_key(r.get("artist") or "", r.get("title") or "")
        v = value_of(r, "version")
        w = (not store.preferred(r.get("artist") or "", r.get("title") or ""), -_num(r.get("rating")), order.index(v) if v in order else 9, i)
        if k and (k not in best or w < best[k][0]):
            best[k] = (w, i)
    keep = {i for _w, i in best.values()}
    return [r for i, r in enumerate(rows) if i in keep or not versions.song_key(r.get("artist") or "", r.get("title") or "")]


def describe(playlist: dict) -> str:
    """« Tech House · 124-128 BPM · énergie 7+ »."""
    parts = []
    for r in playlist.get("rules") or []:
        f, op, v = r.get("f"), r.get("op"), r.get("v")
        if op in ("in", "not"):
            txt = ", ".join(str(x) for x in (v if isinstance(v, list) else [v])[:3]) + ("…" if isinstance(v, list) and len(v) > 3 else "")
            parts.append(("sauf " if op == "not" else "") + txt)
        elif op == "between":
            lo, hi = (list(v or []) + ["", ""])[:2]
            unit = {"bpm": " BPM", "energy": "", "rating": " ★", "duration": " min"}.get(f, "")
            pre = "énergie " if f == "energy" else ""
            if f == "rating" and _num(hi) == 0:
                parts.append("sans étoile")
            elif f == "plays":
                parts.append("jamais écoutés" if _num(hi) == 0 else f"{lo or 0} à {hi} écoutes" if hi not in (None, "") else f"{lo} écoutes et plus")
            elif lo in (None, ""):
                parts.append(f"{pre}≤ {hi}{unit}")
            elif hi in (None, "") or (f in ("energy", "rating") and _num(hi) >= (10 if f == "energy" else 5)):
                parts.append(f"{pre}{lo}+{unit}")
            else:
                parts.append(f"{pre}{lo}-{hi}{unit}" if lo != hi else f"{pre}{lo}{unit}")
        elif op == "mix":
            parts.append(f"se mixe avec {v if not isinstance(v, list) else (v or [''])[0]}")
        elif op == "days":
            parts.append(f"ajoutés depuis {int(_num(v))} jours")
        elif op in ("has", "hasnot"):
            parts.append(("sans " if op == "hasnot" else "") + f"« {v} »")
    return (" ou " if playlist.get("match") == "any" else " · ").join(p for p in parts if p) or "toute la bibliothèque"


# ======================================================================================
# Enregistrement
# ======================================================================================
def _path() -> Path:
    return data_dir() / "playlists.json"


def load_all(deleted: bool = False) -> list[dict]:
    try:
        items = json.loads(_path().read_text(encoding="utf-8")).get("playlists", [])
    except (OSError, ValueError, AttributeError):
        items = []
    return [p for p in items if isinstance(p, dict) and p.get("id") and (deleted or not p.get("deleted"))]


def _save(items: list[dict]) -> None:
    p = _path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"playlists": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def save(playlist: dict) -> dict:
    """Crée ou met à jour une playlist (même `id`)."""
    with _lock:
        items = load_all(True)
        pl = {"id": playlist.get("id") or uuid.uuid4().hex[:10], "name": str(playlist.get("name") or "Playlist")[:80],
              "match": "any" if playlist.get("match") == "any" else "all",
              "rules": [r for r in playlist.get("rules") or [] if r.get("f") in FIELDS],
              "sort": playlist.get("sort") if playlist.get("sort") in SORTS else "artist",
              "limit": int(_num(playlist.get("limit"))), "unique": bool(playlist.get("unique")), "t": round(time.time(), 1)}
        items = [p for p in items if p["id"] != pl["id"]] + [pl]
        _save(items)
        return pl


def delete(pid: str) -> None:
    with _lock:
        items = load_all(True)
        for p in items:
            if p["id"] == pid:
                p.update(deleted=True, t=round(time.time(), 1))
        _save(items)


def merge(others: list[dict]) -> int:
    """Playlists d'un autre PC : la version la plus récente gagne."""
    with _lock:
        mine = {p["id"]: p for p in load_all(True)}
        n = 0
        for p in others or []:
            if isinstance(p, dict) and p.get("id") and _num(p.get("t")) > _num((mine.get(p["id"]) or {}).get("t")):
                mine[p["id"]] = p
                n += 1
        if n:
            _save(list(mine.values()))
        return n


def library_rows(rows: list[dict]) -> list[dict]:
    return [r for r in rows if not str(r.get("path") or "").startswith(ASIDE)]


def write_files(root: Path, rows: list[dict]) -> int:
    """Écrit les playlists intelligentes en .m3u8 dans la bibliothèque (rekordbox, VLC, clé USB…)."""
    root = Path(root)
    pdir = root / PLAYLISTS_DIR
    items = load_all()
    if not items and not pdir.exists():
        return 0
    pdir.mkdir(exist_ok=True)
    rows = library_rows(rows)
    done = set()
    for p in items:
        lines = ["#EXTM3U"]
        for r in select(p, rows):
            lines.append(f"#EXTINF:{int(_num(r.get('duration')))},{r.get('artist') or ''} - {r.get('title') or ''}")
            lines.append(os.path.relpath(root / r["path"], pdir))
        f = pdir / (safe_component(f"Playlist - {p['name']}") + ".m3u8")
        f.write_text("\n".join(lines) + "\n", encoding="utf-8")
        done.add(f.name)
    for old in pdir.glob("Playlist - *.m3u8"):
        if old.name not in done:
            old.unlink(missing_ok=True)
    return len(items)
