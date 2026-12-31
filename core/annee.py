"""Ton année en musique : ce qui est arrivé dans ta bibliothèque, tes styles, tes artistes, ton tempo, ton morceau de l'année.
Tout est compté ici, à partir de ta bibliothèque et de tes écoutes."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
from pathlib import Path

from . import artists as A
from .marks import key_of
from .organizer import main_artist
from .textutil import norm

FEW = 8                              # en dessous, l'année est trop vide : on fait le portrait de toute la bibliothèque


def arrivals(tracks: list, rows: list[dict], sources: dict[str, float]) -> dict[int, datetime]:
    """Quand chaque morceau est arrivé : la date du fichier d'origine si elle est plus ancienne que celle du rangement."""
    by = {r["path"]: r for r in rows}
    out = {}
    for t in tracks:
        d = _date(getattr(t, "_added", ""))
        r = by.get(getattr(t, "_rel", "")) or {}
        m = sources.get(str(r.get("source_path") or ""))
        if m and m > 631152000:                                      # (avant 1990 : une date fausse)
            f = datetime.fromtimestamp(m)
            d = min(d, f) if d else f
        if d:
            out[t.uid] = d
    return out


def _date(s: str) -> datetime | None:
    try:
        return datetime.strptime(str(s)[:16], "%Y-%m-%d %H:%M" if len(str(s)) > 10 else "%Y-%m-%d")
    except ValueError:
        return None


def _mid(xs: list[float]) -> float:
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else 0.0


def artist_of(t) -> str:
    return getattr(t, "_artist_folder", "") or main_artist(t) or t.artist


def favourite(ts: list, plays: dict[str, int]) -> object | None:
    """Le morceau de l'année : le plus écouté, sinon le mieux noté, sinon le plus énergique du style préféré."""
    if not ts:
        return None
    top = Counter(t.genre for t in ts if t.genre).most_common(1)
    style = top[0][0] if top else ""
    return max(ts, key=lambda t: (plays.get(key_of(t.artist, t.title), 0), t.rating or 0, t.genre == style, bool(t.has_cover or t.cover_file), t.energy or 0, t.uid))


def persona(bpm: float, energy: float, moods: Counter, styles: int, n: int) -> dict:
    """Ton profil, en une phrase. Des règles simples, rien de savant."""
    mood = moods.most_common(1)[0][0] if moods else ""
    if bpm >= 158:
        return {"name": "Le marteau-piqueur", "text": "Au-dessus de 158 BPM, tu te sens chez toi. Tes voisins un peu moins."}
    if bpm >= 145:
        return {"name": "Le pilote de mainstage", "text": "Des kicks qui tapent et des mélodies à lever les bras : tu vises la grande scène."}
    if mood == "Planant":
        return {"name": "Le voyageur de nuit", "text": "Longues montées et nappes qui planent : avec toi, le chemin compte autant que le drop."}
    if mood in ("Sombre", "Agressif") and energy >= 6:
        return {"name": "Le gardien du warehouse", "text": "Lumières rouges, fumée épaisse : tu aimes quand ça gronde."}
    if styles >= 14 and n >= 60:
        return {"name": "Le caméléon", "text": f"{styles} styles différents : impossible de te ranger dans un seul bac."}
    if energy and energy < 5:
        return {"name": "Le maître du warm-up", "text": "Tu sais faire monter la salle sans jamais te presser."}
    if mood == "Joyeux":
        return {"name": "Le soleil de minuit", "text": "Avec toi, même la fermeture ressemble à une ouverture."}
    return {"name": "Le régulateur", "text": "Ni trop, ni trop peu : tu gardes la piste pleine du début à la fin."}


def recap(tracks: list, year: int, arrived: dict[int, datetime], plays=None) -> dict:
    mine = [t for t in tracks if arrived.get(t.uid) and arrived[t.uid].year == year]
    whole = len(mine) < FEW <= len(tracks)
    if whole:
        mine = list(tracks)
    heard = plays.in_year(year) if plays else {}
    months = [0] * 12
    days: Counter = Counter()
    for t in mine:
        d = arrived.get(t.uid)
        if d and d.year == year:
            months[d.month - 1] += 1
            days[d.strftime("%Y-%m-%d")] += 1
    styles = Counter(t.genre for t in mine if t.genre and norm(t.genre) != "inconnu")
    who = {}
    for t in mine:
        a = artist_of(t)
        if a:
            who.setdefault(A.key(a) or a, []).append(t)
    before = {A.key(artist_of(t)) for t in tracks if arrived.get(t.uid) and arrived[t.uid].year < year}
    artists = sorted(who.values(), key=lambda ts: (-len(ts), -sum(heard.get(key_of(t.artist, t.title), 0) for t in ts), artist_of(ts[0]).lower()))
    bpms = [t.bpm for t in mine if t.bpm]
    keys = Counter(t.camelot for t in mine if t.camelot)
    moods = Counter(t.mood for t in mine if t.mood)
    nrj = [t.energy for t in mine if t.energy]
    slow = min((t for t in mine if t.bpm), key=lambda t: t.bpm, default=None)
    fast = max((t for t in mine if t.bpm), key=lambda t: t.bpm, default=None)
    old = min((t for t in mine if str(t.year or "")[:4].isdigit() and 1950 < int(str(t.year)[:4]) <= year), key=lambda t: int(str(t.year)[:4]), default=None)
    fav = favourite(mine, heard)
    by_key = {key_of(t.artist, t.title): t for t in tracks}
    most = [(by_key[k], n) for k, n in sorted(heard.items(), key=lambda x: -x[1]) if k in by_key][:5]
    sec = sum(v for d, v in (plays.days if plays else {}).items() if d.startswith(f"{year}-"))
    total = len(mine)
    return {
        "year": year, "whole": whole, "n": total, "hours": round(sum(t.duration or 0 for t in mine) / 3600, 1),
        "months": months, "day": list(days.most_common(1)[0]) if days and not whole else None,
        "styles": [{"name": s, "n": n, "pct": round(100 * n / max(1, sum(styles.values())))} for s, n in styles.most_common(6)], "nStyles": len(styles),
        "artists": [{"name": artist_of(ts[0]), "n": len(ts), "uid": max(ts, key=lambda t: (bool(t.has_cover or t.cover_file), t.rating or 0)).uid} for ts in artists[:5]],
        "nArtists": len(who), "newArtists": sum(1 for k in who if k not in before) if not whole else 0,
        "bpm": round(_mid(bpms), 1) if bpms else 0, "hist": _hist(bpms),
        "slow": slow.uid if slow else 0, "fast": fast.uid if fast else 0, "old": old.uid if old else 0,
        "key": keys.most_common(1)[0][0] if keys else "", "nKey": keys.most_common(1)[0][1] if keys else 0,
        "energy": round(sum(nrj) / len(nrj), 1) if nrj else 0, "mood": moods.most_common(1)[0][0] if moods else "",
        "moods": {m: round(100 * n / sum(moods.values())) for m, n in moods.most_common()},
        "fav": fav.uid if fav else 0, "favPlays": heard.get(key_of(fav.artist, fav.title), 0) if fav else 0,
        "most": [{"uid": t.uid, "n": n} for t, n in most], "plays": sum(heard.values()), "seconds": sec,
        "stars": sum(1 for t in mine if (t.rating or 0) >= 4),
        "persona": persona(_mid(bpms), sum(nrj) / len(nrj) if nrj else 0, moods, len(styles), total),
    }


def _hist(bpms: list[float], width: int = 5) -> list[list[int]]:
    """[[tempo, morceaux], …] par tranche de 5 BPM, sans les tranches vides aux deux bouts."""
    c = Counter(int(b // width) * width for b in bpms)
    if not c:
        return []
    lo, hi = min(c), max(c)
    return [[b, c.get(b, 0)] for b in range(lo, hi + width, width)][:60]


def years(arrived: dict[int, datetime]) -> list[int]:
    return sorted({d.year for d in arrived.values()}, reverse=True)


def sources_of(lib) -> dict[str, float]:
    """Fichier d'origine -> sa date."""
    with lib._db() as c:
        return {str(p): float(m or 0) for p, m in c.execute("SELECT path, mtime FROM sources")}


def rel_paths(tracks: list, root: Path) -> None:
    """Note le chemin de chaque morceau dans la bibliothèque (clé de la base)."""
    head = str(Path(root)).replace("\\", "/").rstrip("/") + "/"
    for t in tracks:
        p = str(t.path).replace("\\", "/")
        t._rel = p[len(head):] if p.startswith(head) else p                 # type: ignore[attr-defined]
