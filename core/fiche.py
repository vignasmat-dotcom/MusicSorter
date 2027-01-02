"""La fiche d'un artiste : ce qui marche de lui et que tu n'as pas, ses sorties, ses dates et ceux qui lui ressemblent.

Deezer donne les titres, les sorties et les artistes voisins (API publique, seul le nom de l'artiste part d'ici). Les dates viennent de
Ticketmaster, avec ta clé gratuite (voir concerts.py)."""
from __future__ import annotations

from datetime import date

from . import artists as A, classements, concerts, voisins
from .voisins import Offline

TOP, MORE = 50, 60
KINDS = {"single": 0, "ep": 0, "album": 1, "compile": 2}


def _data(http, path: str, n: int) -> list[dict]:
    return [x for x in (http.get_json(f"https://api.deezer.com{path}", {"limit": n}) or {}).get("data") or [] if isinstance(x, dict)]


def who(name: str, deezer) -> dict | None:
    """Son portrait. None : Deezer ne le connaît pas."""
    aid = voisins.artist_id(name, deezer)
    if aid is None:
        raise Offline("Pas de connexion internet : je montre ce que tu as de lui.")
    if not aid:
        return None
    js = deezer.http.get_json(f"{deezer.BASE}/artist/{aid}") or {}
    return {"id": aid, "name": js.get("name") or name, "pic": str(js.get("picture_big") or js.get("picture_medium") or ""), "fans": int(js.get("nb_fan") or 0), "link": str(js.get("link") or f"https://www.deezer.com/artist/{aid}")}


def hits(aid: int, deezer, find) -> list[dict]:
    """Ses titres les plus écoutés : un par chanson, avec ce que tu as. `find` : voir listes.Index.find."""
    out, seen = [], set()
    for x in _data(deezer.http, f"/artist/{aid}/top", TOP):
        e = classements.entry(x)
        k = classements.song(e) if e else ""
        if not e or k in seen:
            continue
        seen.add(k)
        st, ts = find({"a": e["a"], "t": e["t"], "d": e["d"]})
        out.append({"title": e["t"], "artist": e["a"], "dur": e["d"], "cover": e["c"], "preview": e["p"], "link": e["l"], "st": st, "uids": [t.uid for t in ts[:3]]})
    return out


def releases(aid: int, name: str, deezer) -> list[dict]:
    """Ses sorties, la plus récente d'abord, au format de la page Nouveautés. Les compilations passent après, et une seule fois chacune."""
    out, seen = [], set()
    for al in _data(deezer.http, f"/artist/{aid}/albums", MORE):
        d, k = str(al.get("release_date") or ""), A.key(al.get("title") or "")
        if len(d) != 10 or d < "1950" or k in seen:
            continue
        seen.add(k)
        out.append({"id": al.get("id"), "titre": al.get("title") or "", "date": d, "type": al.get("record_type") or "", "pochette": al.get("cover_big") or al.get("cover_medium") or "", "grande": al.get("cover_xl") or "",
                    "lien": al.get("link") or f"https://www.deezer.com/album/{al.get('id')}", "artistes": [name], "vu": True, "avenir": d > date.today().isoformat()})
    out.sort(key=lambda a: a["date"], reverse=True)
    out.sort(key=lambda a: a["type"] == "compile")
    return out[:24]


def kin(aid: int, deezer, have: dict[str, int]) -> list[dict]:
    """Ceux qui lui ressemblent, ceux que tu as d'abord. `have` : clé d'artiste -> nombre de morceaux."""
    out = [{"name": x["name"], "pic": str(x.get("picture_medium") or ""), "n": have.get(A.key(x["name"]), 0)} for x in _data(deezer.http, f"/artist/{aid}/related", 20) if x.get("name")]
    out.sort(key=lambda x: -min(1, x["n"]))
    return out[:12]


def dates(name: str, agenda, key: str, town: list) -> list[dict]:
    """Ses prochaines dates, partout ; `km` : à quelle distance de ta ville."""
    js = agenda._ask(key, keyword=name, size=50)
    lat, lon = (float(town[3]), float(town[4])) if len(town) == 5 else (0.0, 0.0)
    k, out = A.key(name), []
    for e in (js.get("_embedded") or {}).get("events") or []:
        x = concerts.read(e, lat, lon, {k: (name, 1)})
        if x and x["mine"]:
            if len(town) != 5:
                x["km"] = None
            out.append(x)
    return concerts.tidy(out)[:12]
