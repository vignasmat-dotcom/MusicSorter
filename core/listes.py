"""Importer une playlist : un lien Deezer, une liste copiée, ou un fichier (CSV, TXT, M3U, export de rekordbox). MusicSorter
dit ce que tu as déjà, ce que tu as dans une autre version, et ce qui te manque. La liste reste : quand un morceau manquant
arrive dans ta bibliothèque, sa ligne se remplit toute seule."""
from __future__ import annotations

import csv
import io
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

from . import files, identity, versions
from .config import PLAYLISTS_DIR, data_dir
from .textutil import norm, similarity

MOST = 3000                          # titres par playlist
_lock = threading.RLock()

TITLE = {"track name", "title", "titre", "name", "nom", "song", "morceau", "track title", "track", "song name", "nom du titre", "nom de la piste", "titre de la piste", "trackname", "track_name"}
ARTIST = {"artist name(s)", "artist name", "artist", "artiste", "artists", "artistes", "nom de l'artiste", "artist names", "nom(s) de l'artiste", "artistname", "artist_name", "track artist"}
DUR = {"duration (ms)", "track duration (ms)", "duration_ms", "duration", "duree", "durée", "time", "temps", "length", "track duration"}
NAME = {"playlist name", "playlist", "nom de la playlist"}

_NUM = re.compile(r"^\s*(?:#?\d{1,3}\s*[.)\]:]|\[\d{1,3}\]|#\d{1,3}\b|\d{1,3}\s+-\s+(?=.+\s[-–—]\s))\s*")
_AT = re.compile(r"^\s*[\[(]?(?:\d{1,2}:)?\d{1,2}:\d{2}[\])]?\s*[-–—|:]?\s*")
_ATEND = re.compile(r"\s*[\[(]?(?:\d{1,2}:)?\d{1,2}:\d{2}[\])]?\s*$")
_W = re.compile(r"^\s*(?:w/|\+|>|•|\*|▶|►|-)\s*")
_SEP = re.compile(r"\s+[-–—~]\s+|\s*\t+\s*")
_EXT = re.compile(r"\.(?:mp3|flac|wav|aiff?|m4a|ogg|opus|wma|mp4)$", re.I)


class CannotRead(ValueError):
    """Message à montrer tel quel."""


# ======================================================================================
# Lire
# ======================================================================================
def decode(raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def line(s: str) -> dict | None:
    """« 12. Showtek - FTS (Original Mix) [Q-dance] 4:32 » -> artiste et titre."""
    s = " ".join(s.replace("\u00a0", " ").replace("\u200b", "").split(" ")).strip()
    if not s or len(s) > 300 or re.match(r"^https?://", s):
        return None
    dur = 0
    s = _W.sub("", _AT.sub("", _NUM.sub("", _W.sub("", s))))
    s = _NUM.sub("", s)
    m = _ATEND.search(s)
    if m and m.start() > 5:
        p = [int(x) for x in re.findall(r"\d+", m.group(0))]
        dur = sum(x * 60 ** i for i, x in enumerate(reversed(p)))
        s = s[:m.start()]
    parts = [p.strip(" \"'«»“”") for p in _SEP.split(s, maxsplit=1)]
    if len(parts) < 2:
        m = re.match(r"^(.+?)\s+(?:by|par|de)\s+(.+)$", s) if re.search(r"\sby\s", s) else None
        if not m:
            return None
        parts = [m.group(2), m.group(1)]
    a, t = parts[0], parts[1]
    lab = re.search(r"\s*\[([^\]]+)\]\s*$", t)                                          # « [SPINNIN'] » : le label, pas la version
    if lab and not identity.version(f"x [{lab.group(1)}]")["text"]:
        t = t[:lab.start()].strip()
    if not a or not t or norm(a) == "id" and norm(t) == "id":
        return None
    return {"a": a[:200], "t": t[:200], "d": dur}


def _secs(v: str) -> int:
    v = str(v or "").strip()
    if ":" in v:
        p = [int(x) for x in re.findall(r"\d+", v)]
        return sum(x * 60 ** i for i, x in enumerate(reversed(p)))
    try:
        n = float(v.replace(",", "."))
    except ValueError:
        return 0
    return round(n / 1000) if n > 7200 else round(n)


def table(text: str) -> tuple[list[dict], str] | None:
    """Tableau avec une ligne de titres : Exportify, TuneMyMusic, Soundiiz, export TXT de rekordbox…"""
    head = text.splitlines()[0] if text else ""
    sep = max((";", ",", "\t"), key=head.count)
    if not head.count(sep):
        return None
    cols = [c.strip().strip('"').lower() for c in next(csv.reader([head], delimiter=sep), [])]

    def col(names: set) -> int:
        return next((i for i, c in enumerate(cols) if c in names), -1)
    it, ia, idur, ip = col(TITLE), col(ARTIST), col(DUR), col(NAME)
    if it < 0 or ia < 0:
        return None
    out, name = [], ""
    for r in csv.reader(io.StringIO(text), delimiter=sep):
        if len(r) <= max(it, ia) or [x.strip().strip('"').lower() for x in r] == cols:
            continue
        a, t = r[ia].strip(), r[it].strip()
        if sep != ";" and ";" in a:
            a = ", ".join(x.strip() for x in a.split(";") if x.strip())
        if t:
            out.append({"a": a[:200], "t": t[:200], "d": _secs(r[idur]) if 0 <= idur < len(r) else 0})
        if ip >= 0 and not name and len(r) > ip:
            name = r[ip].strip()
    return out, name


def m3u(text: str) -> tuple[list[dict], str]:
    out, name, info = [], "", None
    for s in text.splitlines():
        s = s.strip()
        if s.upper().startswith("#PLAYLIST:"):
            name = s[10:].strip()
        elif s.upper().startswith("#EXTINF:"):
            d, _, t = s[8:].partition(",")
            info = line(t)
            if info:
                info["d"] = max(0, _secs(d.split(" ")[0]))
        elif s and not s.startswith("#"):
            x = info or line(_EXT.sub("", re.split(r"[\\/]", s)[-1]))
            info = None
            if x:
                out.append(x)
    return out, name


def read_text(text: str) -> tuple[list[dict], str]:
    """(titres, nom de la playlist s'il est donné)"""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip("\ufeff\n ")
    if not text:
        return [], ""
    if text[:7].upper() == "#EXTM3U" or "#EXTINF:" in text[:2000].upper():
        items, name = m3u(text)
    else:
        got = table(text)
        if got:
            items, name = got
        else:
            items, name, rows = [], "", text.split("\n")
            for i, s in enumerate(rows):
                x = line(s)
                if x:
                    items.append(x)
                elif i == 0 and s.strip() and len(s) < 90 and not s.startswith("http"):
                    name = s.strip(" :#*")
            if len(items) < 2 and len(rows) >= 6 and not any(_SEP.search(r) for r in rows):      # titre, puis artiste, une ligne sur deux (copié d'une page)
                flat = [r.strip() for r in rows if r.strip() and not re.fullmatch(r"[\d:.\s]+|E|Explicit", r.strip())]
                items = [{"t": t[:200], "a": a[:200], "d": 0} for t, a in zip(flat[::2], flat[1::2])]
                name = ""
    seen, out = set(), []
    for x in items:
        k = (norm(x["a"]), x["t"].lower())
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out[:MOST], name[:80]


def read_file(path: str | Path) -> tuple[list[dict], str]:
    p = Path(path)
    if p.stat().st_size > 20_000_000:
        raise CannotRead("Ce fichier est trop gros pour une playlist.")
    items, name = read_text(decode(p.read_bytes()))
    if not items:
        raise CannotRead("Je n'ai trouvé aucun titre dans ce fichier. Il me faut un CSV, un TXT « Artiste - Titre » ou un M3U.")
    return items, name or p.stem


# ======================================================================================
# Liens
# ======================================================================================
def deezer_id(url: str, http=None) -> tuple[str, str] | None:
    """(« playlist » ou « album », numéro)"""
    m = re.search(r"deezer\.com/(?:[a-z]{2}(?:-[a-z]{2})?/)?(playlist|album)/(\d+)", url)
    if m:
        return m.group(1), m.group(2)
    if http is not None and re.match(r"https://(?:link\.deezer\.com|deezer\.page\.link|dzr\.page\.link)/", url):       # lien court : on suit la redirection
        r = http._request("GET", url)
        return deezer_id(str(getattr(r, "url", "")) + " " + (getattr(r, "text", "") or "")[:200_000]) if r is not None else None
    return None


def why_not(url: str) -> str:
    """Ce qu'on peut faire quand le lien n'est pas de Deezer."""
    u = url.lower()
    site = next((n for k, n in (("spotify.", "Spotify"), ("youtu", "YouTube"), ("music.apple", "Apple Music"), ("soundcloud", "SoundCloud"), ("beatport", "Beatport"),
                                ("1001tracklists", "1001Tracklists"), ("tidal", "Tidal")) if k in u), "")
    if site in ("1001Tracklists", "SoundCloud", "YouTube"):
        return f"{site} ne laisse pas lire ses listes de l'extérieur. Copie les titres sur la page, puis colle-les ici."
    if site:
        return f"{site} ne laisse pas lire une playlist sans compte. Exporte-la en CSV (Exportify, TuneMyMusic ou Soundiiz le font), puis dépose le fichier ici."
    return "Je ne connais pas ce lien. Colle un lien de playlist Deezer, ou la liste des titres."


def from_deezer(kind: str, id: str, deezer) -> tuple[list[dict], str]:                        # noqa: A002
    http, base = deezer.http, deezer.BASE
    code, info = http.get_json_status(f"{base}/{kind}/{id}", use_cache=False)
    if not isinstance(info, dict):
        raise ConnectionError("Pas de connexion internet : impossible de lire cette playlist.")
    if info.get("error"):
        raise CannotRead("Deezer ne donne pas cette playlist : elle est privée, ou elle n'existe plus.")
    name = str(info.get("title") or "Playlist Deezer")
    if kind == "album" and isinstance(info.get("artist"), dict):
        name = f"{info['artist'].get('name') or ''} - {name}".strip(" -")
    out: list[dict] = []
    while len(out) < MOST:
        js = http.get_json(f"{base}/{kind}/{id}/tracks", {"limit": 100, "index": len(out)}, use_cache=False)
        data = (js or {}).get("data") or []
        for it in data:
            m = deezer._from_item({**it, "album": it.get("album") or {"id": info.get("id"), "cover_medium": info.get("cover_medium")}}, 0.0)
            out.append({"a": m.artist, "t": m.title, "d": int(m.duration), "c": m.thumb, "p": m.preview, "l": m.link})
        if len(data) < 100 or not js.get("next") and len(out) >= int(info.get("nb_tracks") or 0):
            break
    return [x for x in out if x["t"]], name[:80]


# ======================================================================================
# Comparer à ta musique
# ======================================================================================
class Index:
    """Tes morceaux, retrouvés par artiste et titre."""

    def __init__(self, tracks: list):
        self.by_song: dict[str, list] = {}
        self.by_base: dict[str, list] = {}
        for t in tracks:
            if not t.title:
                continue
            k = versions.song_key(t.artist, t.title)
            if k:
                self.by_song.setdefault(k, []).append(t)
            self.by_base.setdefault(norm(identity.version(t.title)["base"] or t.title), []).append(t)

    def find(self, x: dict) -> tuple[str, list]:
        """(« ok » : tu l'as ; « autre » : une autre version ; « non », tes morceaux)"""
        from .online import artist_similarity
        v = identity.version(x["t"])
        c = self.by_song.get(versions.song_key(x["a"], x["t"])) or []
        if not c:
            c = [t for t in self.by_base.get(norm(v["base"] or x["t"]), []) if artist_similarity(x["a"], t.artist) >= 0.85 or _in_credit(x["a"], t)]
        if not c:
            return "non", []
        kind = versions.detect(x["t"])
        odd = ("Live", "Acapella", "Instrumental", "Mashup")
        same = [t for t in c if identity.same_version(v, identity.version(t.title)) and (kind if kind in odd else "") == (versions.of_track(t) if versions.of_track(t) in odd else "")]
        if same:
            d = x.get("d") or 0
            return "ok", sorted(same, key=lambda t: (abs((t.duration or 0) - d) if d else 0, -(t.rating or 0)))
        return "autre", c


def _in_credit(artist: str, t) -> bool:
    """« Titre (X Remix) » par l'artiste d'origine, ou par X."""
    rx = identity.remixer(t.title)
    return bool(rx) and similarity(rx, artist) >= 0.9


def compare(items: list[dict], tracks: list) -> list[dict]:
    ix = Index(tracks)
    out = []
    for i, x in enumerate(items):
        st, ts = ix.find(x)
        out.append({"i": i, "artist": x["a"], "title": x["t"], "dur": x.get("d") or 0, "cover": x.get("c") or "", "preview": x.get("p") or "", "link": x.get("l") or "", "no": bool(x.get("no")),
                    "st": st, "uids": [t.uid for t in ts[:4]]})
    return out


# ======================================================================================
# Mémoire
# ======================================================================================
def _path() -> Path:
    return data_dir() / "listes.json"


def load_all() -> list[dict]:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        return [x for x in d.get("listes") or [] if isinstance(x, dict) and x.get("id") and isinstance(x.get("items"), list)]
    except (OSError, ValueError, AttributeError):
        return []


def _save(items: list[dict]) -> None:
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps({"listes": items}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, _path())


def get(id: str) -> dict | None:                                                              # noqa: A002
    return next((x for x in load_all() if x["id"] == id), None)


def put(x: dict) -> dict:
    with _lock:
        x = {"id": x.get("id") or uuid.uuid4().hex[:10], "name": str(x.get("name") or "Playlist")[:80], "url": x.get("url") or "", "t": round(time.time()), "items": x["items"][:MOST]}
        _save([x] + [y for y in load_all() if y["id"] != x["id"]][:59])
        return x


def delete(id: str) -> None:                                                                  # noqa: A002
    with _lock:
        _save([y for y in load_all() if y["id"] != id])


# ======================================================================================
# Les sets enregistrés (« Set - … .m3u8 » dans la bibliothèque)
# ======================================================================================
def _where(f: Path, x: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.join(f.parent, x)))


def sets_in(root, tracks: list) -> list[tuple[str, list]]:
    """(nom, morceaux) de chaque set enregistré. Ce qui n'est plus dans la bibliothèque est passé."""
    d, here, out = Path(root) / PLAYLISTS_DIR, {os.path.normcase(str(t.path)): t for t in tracks}, []
    for f in sorted(d.glob("Set - *.m3u8")) if d.is_dir() else []:
        try:
            rows = [here.get(_where(f, x)) for x in map(str.strip, f.read_text(encoding="utf-8").splitlines()) if x and x[0] != "#"]
        except (OSError, ValueError):
            continue
        out.append((f.stem[6:] or f.stem, [t for t in rows if t is not None]))
    return out


def heal(root, tracks: list) -> int:
    """Un morceau d'un set a changé de nom, de dossier ou de format : sa ligne le suit, au lieu de mener nulle part."""
    d = Path(root) / PLAYLISTS_DIR
    sets = sorted(d.glob("Set - *.m3u8")) if d.is_dir() else []
    here = {os.path.normcase(str(t.path)) for t in tracks} if sets else set()
    stems, names, n = {}, {}, 0

    def find(p: str, name: str, sec: float):
        if not stems:                                                      # (rien à préparer tant que tout est à sa place)
            for t in tracks:
                stems[os.path.splitext(os.path.normcase(str(t.path)))[0]] = t
                names.setdefault(norm(f"{t.artist} - {t.title}"), []).append(t)
        t = stems.get(os.path.splitext(p)[0])                              # le même fichier, dans un autre format
        same = [t for t in names.get(norm(name), []) if name and (not sec or abs(t.duration - sec) < 2)]
        return t or min(same, key=lambda t: abs(t.duration - sec), default=None)
    for f in sets:
        try:
            lines = f.read_text(encoding="utf-8").splitlines()
        except (OSError, ValueError):
            continue
        sec, name, fixed = 0.0, "", 0
        for i, x in enumerate(map(str.strip, lines)):
            if x.upper().startswith("#EXTINF:"):
                a, _, name = x[8:].partition(",")
                sec = _secs(a.split(" ")[0])
            elif x and x[0] != "#":
                p = _where(f, x)
                t = None if p in here or os.path.exists(os.path.join(f.parent, x)) else find(p, name, sec)
                if t is not None:
                    lines[i], fixed = str(t.path) if os.path.isabs(x) else os.path.relpath(t.path, f.parent), fixed + 1
                sec, name = 0.0, ""
        if fixed:
            tmp = f.with_suffix(".tmp")
            try:
                tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
                os.replace(tmp, f)
                n += fixed
            except OSError:
                files.drop(tmp)
    return n
