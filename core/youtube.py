"""YouTube : les bootlegs, mashups, vieux titres et versions de pools que les magasins n'ont pas.

On lit la page de résultats comme le ferait un visiteur sans compte : titre, chaîne, durée, description.
Rien n'est téléchargé. Pour écouter, l'appli ouvre le lecteur officiel de YouTube.
Si YouTube refuse de répondre, on n'insiste pas : la recherche est mise en pause un quart d'heure."""
from __future__ import annotations

import re
import time
from datetime import date, timedelta

from . import artists as A, identity
from . import genres as G
from .textutil import clean_title, norm, similarity

PAUSE = 15 * 60
_TOPIC = re.compile(r"\s+-\s+Topic$")
_PIPE = re.compile(r"\s*[|｜│¦]+\s*|\s+//+\s+|\s+•\s+")
_LEAD = re.compile(r"^\s*(?:[\(\[【][^\)\]】]{0,40}[\)\]】]\s*)+")
_SETS = re.compile(r"\b(?:live\s+(?:set|at|@|from)|full\s+(?:set|album)|dj\s*set|mix\s*(?:20\d\d|#?\d+)|(?:20\d\d)\s+mix|megamix|podcast|"
                   r"livestream|compilation|playlist|reaction|tutorial|how\s+to|karaoke|cover\s+by|piano\s+cover|slowed|sped\s*up|nightcore|8d\s*audio)\b", re.I)
_CHAN = re.compile(r"(?:\s*(?:official|officiel|vevo|music|tv|records|channel))+$", re.I)
_GENRE = re.compile(r"(?:^|\n)\W*(?:genre|style)s?\s*[:：]\s*([^\n]{3,60})", re.I)
_DASH = re.compile(r"\s+[-–—―]\s+|\s*[–—―]\s*")


def seconds(text: str) -> int:
    """« 1:02:33 » -> 3753."""
    n = 0
    for p in (text or "").split(":"):
        if not p.strip().isdigit():
            return 0
        n = n * 60 + int(p)
    return n


def _text(x) -> str:
    if isinstance(x, dict):
        if isinstance(x.get("content"), str):
            return x["content"]
        if isinstance(x.get("simpleText"), str):
            return x["simpleText"]
        return "".join(str(r.get("text") or "") for r in x.get("runs") or [] if isinstance(r, dict))
    return x if isinstance(x, str) else ""


def read(js) -> list[dict]:
    """Réponse de YouTube -> [{id, title, by, dur, text}]. Tout ce qui n'a pas la forme attendue est ignoré."""
    out: list[dict] = []
    todo = [js]
    while todo:
        o = todo.pop()
        if isinstance(o, list):
            todo.extend(reversed(o))
        elif isinstance(o, dict):
            v = o.get("videoRenderer")
            if isinstance(v, dict) and v.get("videoId"):
                snip = " ".join(_text(s.get("snippetText")) for s in v.get("detailedMetadataSnippets") or [] if isinstance(s, dict))
                out.append({"id": str(v["videoId"]), "title": _text(v.get("title")), "by": _text(v.get("ownerText") or v.get("longBylineText")),
                            "dur": seconds(_text(v.get("lengthText"))), "text": snip[:400]})
                continue
            v = o.get("lockupViewModel")
            if isinstance(v, dict) and v.get("contentId"):                 # nouvelle présentation, en cours de déploiement
                one = _lockup(v)
                if one:
                    out.append(one)
                continue
            todo.extend(reversed(list(o.values())))
    seen: set = set()
    return [x for x in out if x["title"] and not (x["id"] in seen or seen.add(x["id"]))]


def _lockup(v: dict) -> dict | None:
    if "VIDEO" not in str(v.get("contentType") or "VIDEO"):
        return None
    meta = (v.get("metadata") or {}).get("lockupMetadataViewModel") or {}
    rows = ((meta.get("metadata") or {}).get("contentMetadataViewModel") or {}).get("metadataRows") or []
    parts = [_text(p.get("text")) for r in rows if isinstance(r, dict) for p in r.get("metadataParts") or [] if isinstance(p, dict)]
    found: list[str] = []

    def badge(o) -> None:
        if isinstance(o, dict):
            for k, x in o.items():
                if k == "text" and isinstance(x, str) and re.fullmatch(r"\d+(?::\d\d)+", x):
                    found.append(x)
                else:
                    badge(x)
        elif isinstance(o, list):
            for x in o:
                badge(x)
    badge(v.get("contentImage"))
    return {"id": str(v["contentId"]), "title": _text(meta.get("title")), "by": parts[0] if parts else "", "dur": seconds(found[0]) if found else 0, "text": " ".join(parts[1:])[:400]}


def tidy(title: str) -> tuple[str, str]:
    """« [FREE] Pat B - Conjo (Official Video) | JUMPSTYLE #hard » -> (« Pat B - Conjo », « FREE JUMPSTYLE hard »)."""
    s = " ".join(re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", " ", title or "").split())
    rest = [m.group(0).strip(" #") for m in re.finditer(r"#\w[\w-]*", s)]
    s = re.sub(r"#\w[\w-]*", " ", s)
    parts = [p.strip() for p in _PIPE.split(s) if p.strip()]
    if len(parts) > 1:
        main = next((p for p in parts if _DASH.search(p)), parts[0])
        rest += [p for p in parts if p is not main]
        s = main
    m = _LEAD.match(s)
    if m and not identity._VERSION_WORD.search(m.group(0)) and s[m.end():].strip():
        rest.append(m.group(0).strip(" ()[]【】"))
        s = s[m.end():]
    s = clean_title(s)
    for m in identity._BRACKET.finditer(s):                                # « [DropUnited Exclusive] », « (Free DL) »
        if identity._NOISE.search(m.group(1)) and not identity._VERSION_WORD.search(m.group(1)):
            s = s.replace(m.group(0), " ")
    return " ".join(s.split()).strip(" -|"), " ".join(rest)


def readings(v: dict) -> list[tuple[str, str]]:
    """Les façons de lire une vidéo : [(artiste, titre)], la plus sûre d'abord."""
    main, _rest = tidy(v["title"])
    by = _TOPIC.sub("", v["by"]).strip()
    by = _CHAN.sub("", by).strip() or by
    out = []
    sp = _DASH.split(main, maxsplit=1)
    if len(sp) == 2 and all(p.strip() for p in sp) and not identity._only_version(sp[1]):
        out.append((sp[0].strip(" \"'“”"), sp[1].strip(" \"'“”")))
    if by:
        out.append((by, main))
        whole = " ".join(clean_title(_PIPE.sub(" ", v["title"])).split())     # « LE TERRORISTE | HARDCORE | »
        if len(sp) == 1 and whole != main:
            out.append((by, whole))
    return out or [("", main)]


def official(v: dict) -> bool:
    """Mis en ligne par le distributeur du label : titre, artiste et pochette sont les vrais."""
    return bool(_TOPIC.search(v["by"]) or v["text"].startswith("Provided to YouTube by"))


def facts(desc: str) -> dict:
    """Description d'une vidéo de label : « Provided to YouTube by X / Titre · Artiste · … / Album / ℗ 2021 LABEL »."""
    out: dict = {}
    if not (desc or "").startswith("Provided to YouTube by"):
        return out
    L = [x.strip() for x in desc.splitlines() if x.strip()]
    if len(L) > 1 and " · " in L[1]:
        p = [x.strip() for x in L[1].split(" · ") if x.strip()]
        out["title"], out["artists"] = p[0], p[1:]
    if len(L) > 2 and not L[2].startswith(("℗", "Released", "Auto-gen")):
        out["album"] = L[2]
    m = re.search(r"℗\s*((?:19|20)\d\d)?\s*([^\n]*)", desc)
    if m:
        out["label"] = re.sub(r",?\s*(?:released on|under|a division of|distributed by|exclusively|licensed)\b.*$", "", m.group(2), flags=re.I).strip(" .,")[:60]
        out["year"] = m.group(1) or ""
    m = re.search(r"Released on:\s*((?:19|20)\d\d)", desc)
    if m:
        out["year"] = min(x for x in (out.get("year"), m.group(1)) if x)
    return out


class YouTube:
    API = "https://www.youtube.com/youtubei/v1"

    def __init__(self, http, mapper=None):
        self.http = http
        self.mapper = mapper                   # GenreMapper : pour reconnaître un style dans un texte
        self.off_until = 0.0

    @property
    def available(self) -> bool:
        return time.monotonic() >= self.off_until

    # ------------------------------------------------------------------ questions
    def _ask(self, what: str, body: dict, now: bool = False) -> dict | None:
        if not self.available:
            return None
        day = date.today() - timedelta(days=5)
        client = {"clientName": "WEB", "clientVersion": f"2.{day:%Y%m%d}.00.00", "hl": "en", "gl": "US"}
        code, js = self.http.ask_json(f"{self.API}/{what}?prettyPrint=false", {"context": {"client": client}, **body}, once=True, now=now)
        if code in (400, 401, 403, 404, 429):
            self.off_until = time.monotonic() + PAUSE
        return js

    def videos(self, q: str, now: bool = False) -> list[dict]:
        """Vidéos trouvées pour ce texte (20 au plus). Le résultat, court, est gardé en mémoire.
        `now` : tu viens de cliquer, on passe devant l'analyse en cours."""
        q = " ".join((q or "").split())[:120]
        if not q:
            return []
        cache, key = getattr(self.http, "cache", None), "youtube:" + q.lower()
        hit = cache.get(key) if cache is not None else None
        if isinstance(hit, dict):
            return hit.get("v") or []
        js = self._ask("search", {"query": q, "params": "EgIQAQ=="}, now)       # (vidéos seulement)
        if js is None:
            return []
        out = read(js)[:20]
        if cache is not None and out:                                      # (rien trouvé : on redemandera la prochaine fois)
            cache.put(key, {"v": out})
        return out

    def about(self, vid: str) -> dict:
        """Description et mots-clés d'une vidéo."""
        cache, key = getattr(self.http, "cache", None), "youtube-video:" + vid
        hit = cache.get(key) if cache is not None else None
        if isinstance(hit, dict):
            return hit
        js = self._ask("player", {"videoId": vid})
        d = (js or {}).get("videoDetails")
        if not isinstance(d, dict):
            return {}
        out = {"desc": str(d.get("shortDescription") or "")[:3000], "words": [str(k) for k in d.get("keywords") or []][:40]}
        if cache is not None:
            cache.put(key, out)
        return out

    # ------------------------------------------------------------------ correspondances
    def fit(self, v: dict, artist: str, title: str, dur: float) -> tuple[float, bool, str, str]:
        """(ressemblance, même version, artiste, titre) pour une vidéo."""
        from .online import match_fit
        best = (0.0, False, "", "")
        for a, t in readings(v):
            sc, same = match_fit(artist, title, dur, a, t, v["dur"])
            if sc > best[0]:
                best = (sc, same, a, t)
        if artist and best[0] < 0.75:                                      # artiste cité ailleurs (chaîne, titre, description)
            seen = f" {norm(v['title'])} {norm(v['by'])} {norm(v['text'])} "
            if any(len(n) > 2 and f" {n} " in seen for n in (norm(x) for x in A.split(artist))):
                main = tidy(v["title"])[0]
                for t in {main, *(_DASH.split(main, maxsplit=1))}:
                    sc, same = match_fit(artist, title, dur, artist, t, v["dur"])
                    if sc - 0.05 > best[0]:
                        best = (sc - 0.05, same, artist, t)
        sc, same, a, t = best
        if _SETS.search(v["title"]) and not _SETS.search(title):
            sc -= 0.3
        if dur and v["dur"]:
            gap = abs(dur - v["dur"])
            if gap > 90 and v["dur"] > 1.6 * dur:                          # une vidéo bien plus longue : un set, une compilation
                sc -= 0.2
            elif gap <= 2 and sc > 0.6:
                sc += 0.05
        return sc, same, a, t

    def match(self, v: dict, sc: float, same: bool, artist: str, title: str):
        from .online import Match
        m = Match("YouTube", title=title, artist=artist, duration=float(v["dur"]), score=min(sc, 1.05))
        m.approx, m.soft, m.video = not same, not official(v), v["id"]
        m.ids = {"youtube": v["id"]}
        if m.soft and artist and not _DASH.search(tidy(v["title"])[0]):
            m.ids["chaine"] = True                                         # nom de la chaîne, peut-être pas l'artiste
        m.thumb = f"https://i.ytimg.com/vi/{v['id']}/mqdefault.jpg"
        m.link = f"https://www.youtube.com/watch?v={v['id']}"
        m.preview = f"yt:{v['id']}"
        m.cover_urls = [] if m.approx and m.soft else [f"https://i.ytimg.com/vi/{v['id']}/{n}.jpg" for n in ("maxresdefault", "hq720", "sddefault")]
        m.styles = self.styles(tidy(v["title"])[1] + " " + " ".join(identity.brackets(v["title"])), v["by"], v["text"])
        m.genres = [n for n, _w, _t in m.styles]
        return m

    def search(self, artist: str, title: str, duration: float, keep: list | None = None, hint: str = ""):
        """Le morceau, ou sa version la plus proche (`approx`). `hint` : style du dossier, pour un titre sans artiste."""
        from .online import ACCEPT, _search_text
        best = near = None
        votes: dict[str, list[float]] = {}
        tiny = not artist and len(norm(identity.version(title)["base"]).split()) <= 2
        for q in self.queries(artist, title, hint, _search_text):
            for v in self.videos(q):
                sc, same, a, t = self.fit(v, artist, title, duration)
                if tiny and duration and abs(duration - v["dur"]) > 1.3:
                    sc = min(sc, ACCEPT - 0.05)                            # « Infinity » : la durée doit tomber pile
                if keep is not None and sc >= 0.35 and all(k.video != v["id"] for k in keep):
                    keep.append(self.match(v, sc, same, a or v["by"], t or v["title"]))
                rank = (round(sc, 2) + (0.03 if official(v) else 0), sc)
                if same and sc >= ACCEPT:                                  # le même morceau, posté par plusieurs chaînes : chacune donne son avis
                    for st, w, _ in self.match(v, sc, True, a, t).styles:
                        votes.setdefault(st, []).append(w)
                if same and (best is None or rank > best[0]):
                    best = (rank, v, sc, a, t)
                elif not same and (near is None or rank > near[0]):
                    near = (rank, v, sc, a, t)
            if best and best[2] >= ACCEPT:
                break
        if best and best[2] >= ACCEPT:
            m = self.match(best[1], best[2], True, best[3], best[4])
            m.styles = [(st, max(ws) * min(1.3, 0.85 + 0.15 * len(ws)), False) for st, ws in votes.items()]
            return self.details(m)
        if near and near[2] >= ACCEPT - 0.1 and official(near[1]):
            return self.match(near[1], near[2], False, near[3], near[4])
        return None

    def whole(self, artist: str, title: str, duration: float) -> list[dict]:
        """Le morceau ENTIER à écouter : les vidéos de cette version précise, la meilleure d'abord (4 au plus)."""
        from .online import ACCEPT, _search_text
        found: dict[str, tuple] = {}
        for q in self.queries(artist, title, "", _search_text):
            for v in self.videos(q, now=True):
                sc, same, _a, _t = self.fit(v, artist, title, duration)
                gap = v["dur"] - duration if duration and v["dur"] else 0
                if same and sc >= ACCEPT - 0.03 and -12 <= gap <= 45:       # ni un teaser, ni un clip avec dix minutes d'histoire
                    found.setdefault(v["id"], (abs(gap) > 4, -official(v), abs(gap), -sc, v))
            if found:
                break
        return [x[-1] for x in sorted(found.values(), key=lambda x: x[:4])][:4]

    @staticmethod
    def among(m, videos: list) -> list[str]:
        """Parmi des résultats YouTube déjà là, ceux qui sont ce morceau en entier."""
        from .online import ACCEPT, match_fit
        out = []
        for y in videos:
            sc, same = match_fit(m.artist, m.title, m.duration, y.artist, y.title, y.duration)
            gap = abs(y.duration - m.duration) if m.duration and y.duration else 99
            if same and sc >= ACCEPT and gap <= 4:
                out.append((gap > 2, y.soft, gap, y.video))
        return [x[-1] for x in sorted(out)][:4]

    @staticmethod
    def queries(artist: str, title: str, hint: str, short) -> list[str]:
        full = " ".join(f"{artist} {re.sub(r'[()|·]|[][]', ' ', identity._POOL.sub('', clean_title(title)))}".split())
        out = [full] if artist else [f"{full} {hint}".strip(), full]
        if artist and identity.version(title)["credit"]:
            out.append(short(artist, title))
        return list(dict.fromkeys(q for q in out if q))[:2]

    def details(self, m):
        """Album, année, label, vrai artiste (vidéos de labels), et style d'après les mots-clés."""
        if m.detailed or not m.video:
            return m
        m.detailed = True
        d = self.about(m.video)
        f = facts(d.get("desc") or "")
        if f:
            m.soft = False
            m.album, m.year, m.label = f.get("album", ""), f.get("year", ""), f.get("label", "")
            if f.get("title") and similarity(f["title"], m.title) >= 0.6:
                m.title = f["title"]
                if f.get("artists"):                                        # (les auteurs-compositeurs suivent les artistes)
                    m.artist = f["artists"][0]
        if not m.approx:
            m.styles += self.words(d.get("words") or [], d.get("desc") or "")
            m.genres = [n for n, _w, _t in m.styles]
        return m

    def candidates(self, artist: str, title: str, duration: float, hint: str = "") -> list:
        keep: list = []
        self.search(artist, title, duration, keep, hint)
        return keep

    def anything(self, q: str, duration: float = 0) -> list:
        """Recherche libre, dans l'ordre de YouTube."""
        out = []
        for i, v in enumerate(self.videos(q)):
            a, t = readings(v)[0]
            close = bool(duration and v["dur"] and abs(duration - v["dur"]) <= 3)
            out.append(self.match(v, max(0.3, 0.7 - 0.02 * i) + (0.2 if close else 0), True, a, t))
        return out

    # ------------------------------------------------------------------ style
    def styles(self, text: str, channel: str = "", snippet: str = "") -> list[tuple[str, float, bool]]:
        """Styles écrits dans le titre (« | JUMP UP DNB », « #hardstyle »), la chaîne ou le début de la description."""
        if self.mapper is None:
            return []
        out: dict[str, float] = {}

        def vote(name, w):
            if name:
                out[name] = max(out.get(name, 0.0), w)
        for part in re.split(r"[\s,]*[\[\]()|]+\s*|\s{2,}", text):
            vote(self.mapper.title_style(part) or self.mapper.keyword_style(part, 5), G.W_YOUTUBE)
        for tag in re.findall(r"#(\w{4,30})", snippet):
            vote(self.mapper.exact_style(tag), G.W_YOUTUBE * 0.7)
        vote(self.mapper.keyword_style(_TOPIC.sub("", channel), 5), G.W_YOUTUBE * 0.5)
        return [(n, w * (0.4 if self.mapper.is_generic(n) else 1.0), False) for n, w in out.items()]

    def words(self, words: list[str], desc: str) -> list[tuple[str, float, bool]]:
        if self.mapper is None:
            return []
        votes: dict[str, float] = {}
        for w in words:
            st = self.mapper.exact_style(w) or (self.mapper.keyword_style(w, 6) if len(w) < 40 else None)
            if st and not self.mapper.is_generic(st):
                votes[st] = votes.get(st, 0) + 1
        out = {}
        if votes:
            top = max(votes.values())
            out = {st: G.W_YOUTUBE * 0.8 * n / top for st, n in votes.items() if n >= 0.5 * top}
            if len(out) > 2:                                                # mots-clés jetés au hasard
                out = {}
        m = _GENRE.search(desc)
        st = m and (self.mapper.canonical(m.group(1)) or self.mapper.keyword_style(m.group(1)))
        if st:
            out[st] = G.W_YOUTUBE * 1.2
        return [(st, w, False) for st, w in out.items()]
