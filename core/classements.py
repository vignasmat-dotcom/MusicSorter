"""Classements par style : ce qui tourne en ce moment en hardstyle, en tech house, en afro house…

Aucun site ne publie un vrai classement pour chaque style. On le fait donc ici, avec ce que Deezer laisse lire sans compte : les
playlists publiques dont le titre annonce le style. Un morceau monte s'il revient dans plusieurs d'entre elles, s'il y a été ajouté
récemment et s'il est beaucoup écouté. Pour quelques grands styles, les ventes d'Apple comptent aussi. Gardé une journée."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import extraits, versions
from .config import data_dir
from .errlog import log_error
from .genres import norm_genre
from .remixes import _NOT
from .textutil import norm

FRESH = 20 * 3600                                          # refait au plus une fois par jour…
MOVES = 6 * 86400                                          # …et comparé à celui d'il y a quelques jours : ↑ ↓ nouveau (au bout de six, on avance)
LISTS, TOP, KEEP = 9, 100, 40                              # playlists lues, morceaux gardés, styles gardés
APPLE = {"House": 1048, "Techno": 1050, "Trance": 1051, "Hardcore": 1047, "Drum & Bass": 1049, "UK Garage": 1046, "Dubstep": 100014, "Breaks & UK Bass": 1044, "Ambient": 1056,
         "Electronica": 1058, "Downtempo": 1057, "Industrial": 1061, "Dance Pop": 17, "Rap": 18, "R&B": 15, "Pop": 14, "Rock": 21, "Reggae": 24, "Metal": 1153, "Jazz": 11, "Blues": 2}
_GOOD = re.compile(r"\b(?:top|best of|best|hits?|charts?|100|50|20[23]\d|new|now|fresh|releases?|festival|club|anthems?|nouveaut\w*)\b")
_OLD = re.compile(r"\b(?:classics?|old\s*school|oldies|retro|throwback|early|199\d|200\d|201\d|80s|90s|2000s|mix|podcast|radio show|episodes?|live sets?|karaoke|workout|sleep|study|kids)\b")
_HOUSE = re.compile(r"deezer|editor|filtr|topsify|digster|playlist|records|music|festival", re.I)     # des comptes qui tiennent leurs listes à jour
_lock = threading.RLock()


class Offline(ConnectionError):
    """Message à montrer tel quel."""


# ======================================================================================
# Trouver les playlists d'un style
# ======================================================================================
def words(style: str, also: dict | None = None) -> list[str]:
    """Comment ce style se cherche : son nom, puis ses autres noms les plus courants."""
    out = [norm_genre(style)]
    for w in (also or {}).get(style) or []:
        w = norm_genre(w)
        if len(w) > 3 and w not in out and not w.endswith(" music"):
            out.append(w)
    return out[:4]


def _says(title: str, names: list[str], others: list[str]) -> bool:
    """Le titre de la playlist annonce ce style, et pas un autre plus précis (« Tech House » n'est pas « House »)."""
    t = f" {norm_genre(title)} "
    hit = next((w for w in names if f" {w} " in t), None)
    return hit is not None and not any(len(o) > len(hit) and hit in o and f" {o} " in t for o in others)


def _weight(p: dict, old: bool) -> float:
    t, who = norm(str(p.get("title") or "")), str((p.get("user") or p.get("creator") or {}).get("name") or "")
    return 1.0 + (0.5 if _GOOD.search(t) else 0) + (0.6 if _HOUSE.search(who) else 0) - (0.9 if not old and _OLD.search(t) else 0)


def playlists(style: str, names: list[str], others: list[str], deezer, stop=None) -> list[tuple[float, dict]]:
    """[(poids, playlist)], les plus utiles d'abord."""
    old, got, silent = bool(_OLD.search(norm(style))), {}, 0
    asks = [names[0], f"{names[0]} top", f"{names[0]} {time.strftime('%Y')}"] + names[1:3]
    for n, q in enumerate(asks):
        if stop is not None and stop.is_set():
            break
        js = deezer.http.get_json(f"{deezer.BASE}/search/playlist", {"q": q, "limit": 50}, use_cache=False)
        if js is None:
            silent += 1
            continue
        for i, p in enumerate(js.get("data") or []):
            if isinstance(p, dict) and p.get("id") and p["id"] not in got and 12 <= int(p.get("nb_tracks") or 0) <= 800 and _says(str(p.get("title") or ""), names, others):
                got[p["id"]] = (_weight(p, old) - 0.01 * i - 0.05 * n, p)
        if len(got) >= 3 * LISTS:
            break
    if silent and not got:
        raise Offline("Pas de connexion internet : impossible de faire ce classement.")
    return sorted(got.values(), key=lambda x: -x[0])[:LISTS]


# ======================================================================================
# Le classement
# ======================================================================================
def _age(t, now: float) -> float:
    """Un ajout récent compte plus : 1 ce mois-ci, 0,25 au bout de deux ans."""
    try:
        d = (now - float(t)) / 86400
    except (TypeError, ValueError):
        return 0.5
    return 1.0 if d < 45 else 0.8 if d < 120 else 0.55 if d < 270 else 0.38 if d < 540 else 0.25


def entry(t: dict) -> dict | None:
    """Un morceau de Deezer, comme on le garde. None s'il ne se joue pas (karaoké, interlude, mix de deux heures)."""
    a, title = str((t.get("artist") or {}).get("name") or ""), str(t.get("title") or "")
    d = int(t.get("duration") or 0)
    if not (t.get("id") and a and title) or d and not 75 <= d <= 900 or _NOT.search(title):
        return None
    al = t.get("album") or {}
    return {"id": int(t["id"]), "a": a, "t": title, "d": d, "c": str(al.get("cover_medium") or al.get("cover_small") or ""), "l": str(t.get("link") or f"https://www.deezer.com/track/{t['id']}"),
            "r": int(t.get("rank") or 0), "p": extraits.link("deezer", t["id"], a, title, d)}


def song(e: dict) -> str:
    """Le même titre du même artiste, quelle que soit la version : une seule ligne."""
    return versions.song_key(e["a"], e["t"]) or norm(f"{e['a']} {e['t']}")


def _apple(style: str, http, country: str) -> list[dict]:
    """Les ventes d'Apple pour ce style : [{a, t}], ou rien."""
    g = APPLE.get(style)
    if not g:
        return []
    js = http.get_json(f"https://itunes.apple.com/{country.lower()}/rss/topsongs/limit=60/genre={g}/json", use_cache=False)
    try:
        es = js["feed"]["entry"]
        return [{"a": str(e["im:artist"]["label"]), "t": str(e["im:name"]["label"])} for e in (es if isinstance(es, list) else [es])]
    except (TypeError, KeyError):
        return []


def build(style: str, names: list[str], others: list[str], deezer, country: str = "", stop=None, tell=lambda i, n: None) -> list[dict]:
    """Le classement du moment, du premier au dernier."""
    lists = playlists(style, names, others, deezer, stop)
    tell(1, len(lists) + 1)
    now, done = time.time(), [1]

    def read(x):
        w, p = x
        if stop is not None and stop.is_set():
            return w, []
        js = deezer.http.get_json(f"{deezer.BASE}/playlist/{p['id']}/tracks", {"limit": 200}, use_cache=False)
        done[0] += 1
        tell(done[0], len(lists) + 1)
        return w, (js or {}).get("data") or []
    by: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=5) as ex:
        for w, ts in ex.map(read, lists):
            seen = set()
            for t in ts:
                e = entry(t) if isinstance(t, dict) else None
                if e is None:
                    continue
                k = song(e)
                if k in seen:
                    continue
                seen.add(k)
                o = by.setdefault(k, {**e, "s": 0.0, "n": 0})
                o["s"] += max(0.1, w) * _age(t.get("time_add"), now)
                o["n"] += 1
                if e["r"] > o["r"]:
                    o.update(e)
    try:
        for i, x in enumerate(_apple(style, deezer.http, country)):
            o = by.get(song(x))
            if o is not None:
                o["s"] += 1.2 * (1 - i / 80)
                o["n"] += 1
    except Exception as e:                                                                        # noqa: BLE001
        log_error("Ventes d'Apple", e)
    out = sorted(by.values(), key=lambda o: (-(o["s"] + 1.6 * o["r"] / 1e6), -o["r"]))
    return [{k: v for k, v in o.items() if k != "s"} for o in out[:TOP]]


# ======================================================================================
# Mémoire : le dernier classement de chaque style, et celui d'avant
# ======================================================================================
def _path() -> Path:
    return data_dir() / "classements.json"


def load() -> dict:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        return {k: v for k, v in d.items() if isinstance(v, dict) and isinstance(v.get("items"), list)}
    except (OSError, ValueError, AttributeError):
        return {}


def keep(style: str, items: list[dict]) -> dict:
    """Range ce classement. L'ancien reste, pour dire ce qui monte et ce qui entre."""
    with _lock:
        d, now = load(), time.time()
        old = d.get(style) or {}
        was = old.get("was") or {}
        if old.get("items") and (not was or now - float(was.get("t") or 0) >= MOVES and now - float(old.get("t") or 0) >= 86400 / 2):
            was = {"t": old.get("t") or 0, "at": {song(e): i for i, e in enumerate(old["items"])}}
        d[style] = {"t": now, "items": items, "was": was}
        for k in sorted(d, key=lambda k: -float(d[k].get("t") or 0))[KEEP:]:
            del d[k]
        p = _path()
        tmp = p.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, p)
        except OSError as e:
            log_error("Classements", e)
        return d[style]


def moves(x: dict) -> list:
    """Pour chaque ligne : places gagnées (+) ou perdues (−), 0, ou None si le morceau vient d'entrer. [] tant qu'on n'a rien à comparer."""
    at = (x.get("was") or {}).get("at") or {}
    return [at[song(e)] - i if song(e) in at else None for i, e in enumerate(x["items"])] if at else []


def fresh(x: dict | None) -> bool:
    return bool(x) and time.time() - float(x.get("t") or 0) < FRESH
