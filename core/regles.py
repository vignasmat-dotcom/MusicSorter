"""Tes règles de rangement : « si le label est Drumcode, c'est de la Techno », « si le nom contient
mariage, range dans Soirées/Mariage ». Elles passent avant tout ce que MusicSorter devine, mais jamais
avant un style que tu as choisi toi-même sur un morceau.

Lues de haut en bas : la première qui convient décide du style ; la première qui convient décide du
dossier. Les étiquettes s'ajoutent."""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path

from . import artists as A
from . import learn, smart, versions, voix
from .config import data_dir
from .organizer import main_artist
from .textutil import norm, safe_component

_lock = threading.RLock()
_cache: tuple = (None, None, [])

FIELDS = {**{k: v for k, v in smart.FIELDS.items() if k != "added"}, "path": ("Dossier ou nom du fichier", "text")}
ACTIONS = {"style": "Style", "folder": "Dossier", "label": "Étiquette", "skip": "Ne pas ranger"}


# ======================================================================================
# Enregistrement
# ======================================================================================
def _path() -> Path:
    return data_dir() / "regles.json"


def load_all(deleted: bool = False) -> list[dict]:
    """Règles dans leur ordre (relues seulement si le fichier a changé)."""
    global _cache
    p = _path()
    try:
        stamp = p.stat().st_mtime_ns
    except OSError:
        return []
    with _lock:
        if _cache[0] != str(p) or _cache[1] != stamp:
            try:
                items = json.loads(p.read_text(encoding="utf-8")).get("regles", [])
            except (OSError, ValueError, AttributeError):
                items = []
            items = [r for r in items if isinstance(r, dict) and r.get("id")]
            items.sort(key=lambda r: smart._num(r.get("n")))
            _cache = (str(p), stamp, items)
        return [r for r in _cache[2] if deleted or not r.get("deleted")]


def _save(items: list[dict]) -> None:
    global _cache
    p = _path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"regles": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    _cache = (None, None, [])


def clean_folder(text: str) -> str:
    """« Soirées / Mariage » -> « Soirées/Mariage », sans caractère interdit ni « .. »."""
    parts = [safe_component(x.strip()) for x in str(text or "").replace("\\", "/").split("/")]
    return "/".join(x for x in parts if x and x.strip(". _"))


def tidy(rule: dict) -> dict:
    """Règle vérifiée, prête à servir."""
    then = rule.get("then") if rule.get("then") in ACTIONS else "style"
    to = str(rule.get("to") or "").strip()
    return {"id": str(rule.get("id") or uuid.uuid4().hex[:10]), "on": bool(rule.get("on", True)),
            "match": "any" if rule.get("match") == "any" else "all",
            "if": [c for c in rule.get("if") or [] if isinstance(c, dict) and c.get("f") in FIELDS],
            "then": then, "to": "" if then == "skip" else clean_folder(to) if then == "folder" else to[:80], "n": smart._num(rule.get("n"))}


def complete(rule: dict) -> bool:
    """Une règle sans condition rangerait tout au même endroit ; sans résultat, elle ne ferait rien."""
    def filled(c: dict) -> bool:
        v = c.get("v")
        return bool([x for x in v if x not in (None, "")]) if isinstance(v, list) else v not in (None, "")
    return bool(rule.get("if")) and all(filled(c) for c in rule["if"]) and (rule["then"] == "skip" or bool(rule["to"]))


def save(rule: dict) -> dict:
    with _lock:
        items = load_all(True)
        r = tidy(rule)
        old = next((x for x in items if x["id"] == r["id"]), None)
        if old is None:
            r["n"] = max([smart._num(x.get("n")) for x in items], default=0) + 1
        elif not r["n"]:
            r["n"] = old.get("n") or 0
        r["t"] = round(time.time(), 1)
        _save([x for x in items if x["id"] != r["id"]] + [r])
        return r


def delete(rid: str) -> None:
    with _lock:
        items = load_all(True)
        for r in items:
            if r["id"] == rid:
                r.update(deleted=True, t=round(time.time(), 1))
        _save(items)


def reorder(ids: list[str]) -> None:
    with _lock:
        items, at = load_all(True), {x: i for i, x in enumerate(ids or [], 1)}
        for r in items:
            if r["id"] in at and r.get("n") != at[r["id"]]:
                r.update(n=at[r["id"]], t=round(time.time(), 1))
        _save(items)


def merge(others: list[dict]) -> int:
    """Règles d'un autre PC : la version la plus récente gagne."""
    with _lock:
        mine = {r["id"]: r for r in load_all(True)}
        n = 0
        for r in others or []:
            if isinstance(r, dict) and r.get("id") and smart._num(r.get("t")) > smart._num((mine.get(r["id"]) or {}).get("t")):
                mine[r["id"]] = {**tidy(r), "t": r["t"], **({"deleted": True} if r.get("deleted") else {})}
                n += 1
        if n:
            _save(list(mine.values()))
        return n


# ======================================================================================
# Application
# ======================================================================================
def row_of(t) -> dict:
    """Morceau vu par les conditions (les mêmes que celles des playlists intelligentes)."""
    names = list(dict.fromkeys([main_artist(t), *A.split(t.artist or "")]))
    r = getattr(t, "_ruled", None) or {}
    genre = r["was"][0] if r.get("style") and r["style"] == t.genre and r.get("was") else t.genre     # avant ta règle
    return {"genre": genre, "main_artist": names, "bpm": t.bpm, "energy": t.energy, "camelot": t.camelot, "rating": t.rating,
            "mood": t.mood, "voice_kind": voix.of_track(t), "kick": t.kick, "labels": list(t.labels), "version": versions.of_track(t), "year": t.year, "duration": t.duration,
            "verdict": (t.quality_info or {}).get("verdict", ""), "title": t.title, "artist": t.artist, "album": t.album,
            "comment": t.comment, "label": t.label, "mix": t.mix, "path": str(getattr(t, "_origin", "") or t.path)}


def _fits(rule: dict, row: dict) -> bool:
    def one(c: dict) -> bool:
        if c.get("f") == "path":
            hay, words = norm(row["path"]), norm(str(c.get("v") or "")).split()
            return all(w in hay for w in words) == (c.get("op") != "hasnot")
        return smart.match_rule(c, row)
    return (any if rule.get("match") == "any" else all)(one(c) for c in rule["if"])


def decide(t, rules: list[dict] | None = None, style: bool = True) -> dict:
    """Ce que tes règles disent de ce morceau : {"style", "folder", "labels", "skip", "by": {action: règle}}."""
    rules = [r for r in (load_all() if rules is None else rules) if r.get("on", True) and complete(r)]
    out: dict = {"by": {}}
    if not rules:
        return out
    row = row_of(t)
    if style:
        r = next((r for r in rules if r["then"] == "style" and _fits(r, row)), None)
        if r:
            out["style"], out["by"]["style"] = r["to"], r["id"]
            row["genre"] = r["to"]                                   # les autres règles voient le nouveau style
    for r in rules:
        kind = r["then"]
        if kind == "style" or kind in ("folder", "skip") and kind in out or not _fits(r, row):
            continue
        if kind == "label":
            out.setdefault("labels", []).append(r["to"])
        else:
            out[kind] = r["to"] if kind == "folder" else True
        out["by"].setdefault(kind, r["id"])
    return out


def chosen_by_hand(t) -> bool:
    """Style corrigé à la main sur ce morceau : aucune règle n'y touche."""
    return bool(getattr(t, "_style_locked", False)) or "ta correction" in t.sources \
        or bool(t.genre) and learn.get().track_style(t.artist, t.title) == t.genre


def apply(t, rules: list[dict] | None = None) -> None:
    """Applique tes règles. Rejouable à volonté : l'effet de la fois d'avant est d'abord défait."""
    old = getattr(t, "_ruled", None) or {}
    if old.get("style") and t.genre == old["style"] and not chosen_by_hand(t):
        t.genre, t.genre_raw = old["was"]
    if old.get("added"):
        t.labels = [x for x in t.labels if x not in old["added"]]
    if old.get("skipped") and t.excluded:
        t.excluded = False
    d = decide(t, rules, style=not chosen_by_hand(t))
    t.sources = [x for x in t.sources if x != "ta règle"]
    if d.get("style") and d["style"] != t.genre:
        d["was"] = (t.genre, t.genre_raw)
        t.genre = t.genre_raw = d["style"]
    elif d.get("style"):
        d["was"] = (t.genre, t.genre_raw)
    if d.get("labels"):
        have = {x.lower() for x in t.labels} | (getattr(t, "_label_no", None) or set())      # (retirées à la main)
        d["added"] = [x for x in dict.fromkeys(d["labels"]) if x.lower() not in have]
        t.labels = list(t.labels) + d["added"]
    if d.get("skip") and not t.excluded and not getattr(t, "_excl_user", False) and not getattr(t, "_from_library", False):
        t.excluded = d["skipped"] = True
    if d["by"]:
        t.add_source("ta règle")
    t._ruled = d

