"""« Dans le même genre » : ce qui ressemble à un morceau, chez toi et en ligne.

Les noms viennent de Deezer : la radio de l'artiste, les artistes voisins, les playlists du style. C'est le son qui décide. Le réseau
qui reconnaît les styles (oreille.py) écoute trente secondes de chacun, en fait un portrait, et on garde ceux dont le portrait
ressemble le plus à celui de ton morceau. Le tempo et la tonalité sont entendus au passage. Tout le calcul se fait sur le PC."""
from __future__ import annotations

import os
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import analysis, artists as A, classements, identity, keys, oreille, tonalite
from .djtools import harmonic, tempo_match
from .textutil import norm

HEAR = 60                                                  # extraits écoutés au plus (~0,5 Mo chacun)
BARS = (0.18, 0.32, 0.46, 0.6)                             # ressemblance : de une à cinq barres
MANY = 400                                                 # morceaux de ta bibliothèque qui disent ce qu'est « la moyenne »


class Offline(ConnectionError):
    """Message à montrer tel quel."""


# ======================================================================================
# Comparer deux portraits
# ======================================================================================
def face(p: str) -> np.ndarray | None:
    r = oreille._read(p)
    return r[0] if r is not None else None


def middle(faces: list) -> np.ndarray:
    """Le portrait moyen. Comparés entre eux, tous les morceaux électro se ressemblent à 85 % : c'est l'écart à la moyenne qui parle."""
    fs = [f for f in faces if f is not None]
    return np.mean(fs, 0) if len(fs) >= 8 else np.zeros(oreille.DIM, np.float32)


def near(a: np.ndarray, b: np.ndarray, mid: np.ndarray) -> float:
    x, y = a - mid, b - mid
    return float(x @ y / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-9))


def bars(s: float) -> int:
    return 1 + sum(s >= b for b in BARS)


@lru_cache(maxsize=60000)
def base_of(title: str) -> str:
    """Le titre sans sa version : « Levels (Skrillex Remix) » et « Levels » sont le même."""
    return norm(identity.version(title)["base"] or title)


def at_home(t, lib: list, limit: int = 40) -> list[tuple[int, int]]:
    """Ceux de ta musique qui lui ressemblent : [(numéro, barres)]. Sans internet, tout de suite."""
    me = face(t.ear)
    if me is None:
        return []
    F = [(x, face(x.ear)) for x in lib if x is not t and x.uid != t.uid]
    F = [(x, f) for x, f in F if f is not None]
    if not F:
        return []
    M = np.array([f for _, f in F])
    mid = M.mean(0) if len(M) >= 8 else np.zeros(M.shape[1], np.float32)
    Z, z = M - mid, me - mid
    s = Z @ z / (np.linalg.norm(Z, axis=1) * np.linalg.norm(z) + 1e-9)
    same = base_of(t.title)
    out = []
    for i in np.argsort(-s):
        x = F[i][0]
        if base_of(x.title) == same or s[i] < BARS[0]:
            continue
        out.append((x.uid, bars(float(s[i]))))
        if len(out) >= limit:
            break
    return out


# ======================================================================================
# Trouver des noms
# ======================================================================================
def seeds(t) -> list[str]:
    """Qui donne le ton : le remixeur d'abord, puis les artistes."""
    rx = identity.remixer(t.title) if identity.version(t.title)["credit"] else ""
    out: list[str] = []
    for n in (A.split(rx) or [rx] if rx else []) + A.split(t.artist or ""):
        if len(A.key(n)) > 1 and A.key(n) not in [A.key(x) for x in out]:
            out.append(n)
    return out[:3]


def artist_id(name: str, deezer) -> int | None:
    """Son numéro chez Deezer (0 : inconnu ; None : pas de réponse). Entre homonymes, le plus suivi."""
    js = deezer.http.get_json(f"{deezer.BASE}/search/artist", {"q": name, "limit": 8})
    if js is None:
        return None
    same = [a for a in js.get("data") or [] if A.key(a.get("name") or "") == A.key(name)]
    return int(max(same, key=lambda a: int(a.get("nb_fan") or 0))["id"]) if same else 0


def names(t, deezer, chart: list[dict], have, stop=None) -> list[dict]:
    """Les candidats, les plus prometteurs d'abord. `chart` : le classement de son style ; `have(artiste, titre)` : tu l'as déjà."""
    get = lambda path, n: ((deezer.http.get_json(f"{deezer.BASE}{path}", {"limit": n}, use_cache=False) or {}).get("data") or []) if not (stop is not None and stop.is_set()) else []      # noqa: E731
    who = seeds(t)
    ids = [artist_id(n, deezer) for n in who]
    if who and all(i is None for i in ids):
        raise Offline("Pas de connexion internet : je ne peux chercher que dans ta musique.")
    ids = [i for i in ids if i]
    asks = [(f"/artist/{i}/radio", 40, 1.0) for i in ids] + [(f"/artist/{i}/top", 12, 0.9) for i in ids]
    with ThreadPoolExecutor(max_workers=6) as ex:
        kin = [x for xs in ex.map(lambda i: get(f"/artist/{i}/related", 12), ids) for x in xs]
        seen = set(ids)
        for x in kin:
            if x.get("id") and x["id"] not in seen and len(seen) < 22:
                seen.add(x["id"])
                asks.append((f"/artist/{x['id']}/top", 6, 0.8))
        found = list(ex.map(lambda a: (a[2], get(a[0], a[1])), asks))
    base, by = norm(identity.version(t.title)["base"] or t.title), {}

    def add(e: dict, w: float) -> None:
        if norm(identity.version(e["t"])["base"] or e["t"]) == base and base:                    # (ses propres remixes : voir « Tous les remixes »)
            return
        o = by.setdefault(classements.song(e), {**e, "w": 0.0})
        o["w"] += w + 0.25 * e["r"] / 1e6
    for w, xs in found:
        for i, x in enumerate(xs):
            e = classements.entry(x) if isinstance(x, dict) else None
            if e is not None:
                e["u"] = str(x.get("preview") or "")
                add(e, w * (1 - 0.3 * i / max(1, len(xs))))
    for i, e in enumerate(chart[:60]):
        add(dict(e), 0.85 * (1 - i / 150))
    out = [o for o in by.values() if not have(o["a"], o["t"])]
    out.sort(key=lambda o: -o["w"])
    few: dict[str, int] = {}                               # cinq titres par artiste : au-delà, ce n'est plus une découverte
    keep = []
    for o in out:
        k = A.key(A.split(o["a"])[0] if A.split(o["a"]) else o["a"])
        few[k] = few.get(k, 0) + 1
        if few[k] <= 5:
            keep.append(o)
    return keep[:HEAR]


# ======================================================================================
# Les écouter
# ======================================================================================
def listen(e: dict, deezer) -> dict | None:
    """Portrait, tempo et tonalité d'un morceau d'après son extrait. Retenu un mois."""
    http, k = deezer.http, f"son:deezer:{e['id']}:1"
    got = http.cache.get(k) if http.cache else None
    if isinstance(got, dict):
        return got or None
    b = http.get_bytes(e["u"], 3_000_000) if e.get("u") else None
    if not b:                                              # (l'adresse d'un extrait ne vit qu'un quart d'heure)
        js = http.get_json(f"{deezer.BASE}/track/{e['id']}", use_cache=False)
        b = http.get_bytes(js["preview"], 3_000_000) if isinstance(js, dict) and js.get("preview") else None
        if js is None:
            return None
    got = {}
    if b and len(b) > 8000:
        fd, name = tempfile.mkstemp(suffix=".mp3", prefix="extrait-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(b)
            y, sr = analysis.decode(Path(name))
            p = oreille.portrait(y, sr, 5)
            if p:
                pc, minor, sure = tonalite.listen(analysis.resample(y, sr, analysis.LOW_SR)) if tonalite.available() else (0, True, 0.0)
                got = {"p": p, "b": round(float(analysis.tempo(y, sr) or 0), 1), "k": keys.name(pc, minor) if sure >= 0.3 else "", "s": round(float(sure), 2)}
        except analysis.AnalysisError:
            pass
        finally:
            try:
                os.unlink(name)
            except OSError:
                pass
    if http.cache:
        http.cache.put(k, got)
    return got or None


def show(t, e: dict, s: float, heard: dict | None) -> dict:
    """Une ligne, comme la page l'attend."""
    h = heard or {}
    cam = ""
    if h.get("k"):
        k = keys.parse(h["k"])
        cam = keys.camelot(*k) if k else ""
    fits = bool(cam and t.camelot and harmonic(t.camelot, cam)[0] >= 0.75 and h.get("b") and t.bpm and tempo_match(t.bpm, h["b"])[0] > 0)
    return {"title": e["t"], "artist": e["a"], "dur": e["d"], "cover": e["c"], "preview": e["p"], "link": e["l"], "bpm": h.get("b") or 0, "key": h.get("k") or "", "cam": cam, "sure": h.get("s") or 0,
            "near": bars(s) if heard else 0, "fits": fits, "s": round(s, 3)}


def search(t, deezer, lib: list, chart: list[dict], have, stop=None, tell=lambda i, n, items: None) -> list[dict]:
    """Ceux que tu n'as pas, du plus proche au moins proche. `tell(i, n, lignes)` au fur et à mesure."""
    me = face(t.ear)
    todo = names(t, deezer, chart, have, stop)
    tell(0, len(todo), [])
    if me is None or not oreille.available():              # sans le réseau : dans l'ordre de Deezer, sans barres
        return [show(t, e, 0.0, None) for e in todo[:40]]
    pool = [f for f in (face(x.ear) for x in lib[:: max(1, len(lib) // MANY)]) if f is not None]
    got: list[tuple[dict, dict, np.ndarray]] = []
    lock, done = threading.Lock(), 0

    def rank() -> list[dict]:
        mid = middle(pool + [f for _, _, f in got]) if len(pool) < 30 else middle(pool)
        rows = []
        for e, h, f in got:
            s = near(me, f, mid)
            ok = bool(h["b"] and t.bpm and tempo_match(t.bpm, h["b"])[0] > 0)
            rows.append((s + (0.06 if ok else 0) + 0.03 * min(2.0, e["w"]), show(t, e, s, h)))
        rows.sort(key=lambda r: -r[0])
        return [r for _, r in rows if r["s"] >= BARS[0] * 0.5] or [r for _, r in rows[:10]]

    def one(e):
        return e, (None if stop is not None and stop.is_set() else listen(e, deezer))
    with ThreadPoolExecutor(max_workers=6) as ex:
        for fu in as_completed([ex.submit(one, e) for e in todo]):
            e, h = fu.result()
            done += 1
            f = face(h["p"]) if h else None
            with lock:
                if f is not None:
                    got.append((e, h, f))
            tell(done, len(todo), rank() if done % 4 == 0 or done == len(todo) else None)
    if todo and not got and not (stop is not None and stop.is_set()):
        return [show(t, e, 0.0, None) for e in todo[:40]]
    return rank()[:40]
