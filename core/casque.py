"""L'égaliseur de ton casque : des corrections toutes faites pour des milliers de modèles.

Elles viennent d'AutoEq (Jaakko Pasanen, licence MIT, https://github.com/jaakkopasanen/AutoEq), qui les calcule d'après des mesures
publiées par oratory1990, crinacle, Rtings, Innerfidelity et d'autres. Une centaine de modèles sont livrés avec le logiciel ; les
autres, avec le catalogue entier, se téléchargent le jour où tu les cherches, et restent sur ton PC."""
from __future__ import annotations

import gzip
import json
import math
import re
import time
from pathlib import Path
from urllib.parse import quote, unquote

from .config import data_dir
from .textutil import strip_accents

SITE = "https://raw.githubusercontent.com/jaakkopasanen/AutoEq/master/results/"
PACK = Path(__file__).with_name("casques.json.gz")
OLD = 45 * 86400                                            # le catalogue se renouvelle de temps en temps
_LINE = re.compile(r"^- \[(?P<name>.+)\]\(\./(?P<path>.+)\) by (?P<by>.+?)\s*$")
_FILTER = re.compile(r"Filter\s*\d*\s*:\s*(ON|OFF)\s+([A-Z]+)(?:\s+\d+\s*dB)?\s+Fc\s+([\d.,]+)\s*Hz\s+Gain\s+([-+]?[\d.,]+)\s*dB(?:\s+(?:Q|BW\s*Oct)\s+([\d.,]+))?", re.I)
_KIND = {"PK": "PK", "PEQ": "PK", "LS": "LSC", "LSC": "LSC", "LSQ": "LSC", "HS": "HSC", "HSC": "HSC", "HSQ": "HSC"}


class NoProfile(Exception):
    """Message à montrer tel quel."""


def _dir() -> Path:
    d = data_dir() / "casques"
    d.mkdir(parents=True, exist_ok=True)
    return d


def parse(text: str) -> list[dict]:
    """Un fichier « ParametricEQ » (AutoEq, Squiglink, Equalizer APO) : [{t, f, g, q}], t parmi PK, LSC et HSC."""
    out = []
    for on, kind, f, g, q in _FILTER.findall(text or ""):
        t = _KIND.get(kind.upper())
        if on.upper() != "ON" or not t:
            continue
        try:
            f, g, q = (float(x.replace(",", ".")) for x in (f, g, q or "0.7"))
        except ValueError:
            continue
        if all(map(math.isfinite, (f, g, q))) and 10 <= f <= 24000 and abs(g) <= 30 and g:
            out.append({"t": t, "f": round(f, 1), "g": round(g, 2), "q": round(min(20.0, max(0.1, q)), 3)})
    return out[:24]


def read_index(text: str) -> list[list[str]]:
    """Le catalogue : [[nom, chemin, mesuré par]]. Un modèle mesuré plusieurs fois n'apparaît qu'une fois : sa meilleure mesure est
    la première de la liste."""
    out, seen = [], set()
    for line in text.splitlines():
        m = _LINE.match(line)
        if m and m["name"] not in seen:
            seen.add(m["name"])
            out.append([m["name"], unquote(m["path"]), m["by"].split(" on ")[0]])
    return out


def pack() -> dict:
    """Les modèles livrés : {nom: {"by", "bands", "dj"}}."""
    global _PACK
    if _PACK is None:
        try:
            _PACK = json.loads(gzip.decompress(PACK.read_bytes()).decode("utf-8"))
        except (OSError, ValueError):
            _PACK = {}
    return _PACK


_PACK: dict | None = None
_INDEX: tuple[float, list] = (0.0, [])


def index(get=None) -> list[list[str]]:
    """Le catalogue entier, du disque, ou d'internet avec `get(adresse) -> texte`. Vide s'il n'est pas là."""
    global _INDEX
    p = _dir() / "catalogue.json"
    try:
        at = p.stat().st_mtime
        if _INDEX[0] != at:
            _INDEX = (at, json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        at = 0.0
    if get is not None and (not at or time.time() - at > OLD):
        try:
            rows = read_index(get(SITE + "INDEX.md"))
            if len(rows) > 1000:
                tmp = p.with_suffix(".part")
                tmp.write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                tmp.replace(p)
                _INDEX = (p.stat().st_mtime, rows)
        except ConnectionError:
            if not at:
                raise
    return _INDEX[1] if _INDEX[0] else []


def _fold(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", strip_accents(s).lower()).split())


def search(q: str, rows: list, most: int = 60) -> list[dict]:
    """Les modèles qui portent tous les mots cherchés, les plus simples d'abord. « hd25 » trouve aussi « HD 25 »."""
    words = _fold(q).split()
    if not words:
        return []
    names = {n: ("", v["by"]) for n, v in pack().items()}
    names.update({n: (path, by) for n, path, by in rows if n not in names})
    out = []
    for n, (path, by) in names.items():
        f = _fold(n)
        tight = f.replace(" ", "")
        if all(w in f or w in tight for w in words):
            whole = sum(w in f.split() for w in words)
            out.append((bool(path), "(" in n, -whole, len(n), n, by))
    return [{"name": n, "by": by} for *_x, n, by in sorted(out)[:most]]


def profile(name: str, rows: list, get=None) -> dict:
    """{"name", "by", "bands"} d'un modèle : livré, déjà téléchargé, ou pris en ligne."""
    p = pack().get(name)
    if p:
        return {"name": name, "by": p["by"], "bands": p["bands"]}
    row = next((r for r in rows if r[0] == name), None)
    if row is None:
        raise NoProfile("Je ne trouve plus ce casque dans le catalogue.")
    f = _dir() / (re.sub(r"[^A-Za-z0-9]+", "_", row[1])[-120:] + ".json")
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if get is None:
        raise NoProfile("Ce casque n'est pas encore sur ton PC : il faut internet une fois.")
    bands = parse(get(SITE + quote(f"{row[1]}/{row[0]} ParametricEQ.txt")))
    if not bands:
        raise NoProfile("Ce modèle n'a pas de correction utilisable.")
    got = {"name": name, "by": row[2], "bands": bands}
    f.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
    return got


def popular() -> list[dict]:
    """Ce qu'on montre avant de chercher : les casques de DJ d'abord."""
    return [{"name": n, "by": v["by"], "dj": bool(v.get("dj"))} for n, v in sorted(pack().items(), key=lambda x: (not x[1].get("dj"), x[0].lower()))]
