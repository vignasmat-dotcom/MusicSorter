"""Qui est l'artiste, quel est le titre ? Avant toute recherche en ligne :
- tags vides -> nom de fichier « Artiste - Titre » ;
- « Titre - Artiste (Extended Mix) » remis à l'endroit, grâce aux artistes connus et à la façon
  dont tout le dossier est nommé ;
- chaîne YouTube ou label à la place de l'artiste (« Spinnin' Records », « LyricsZone »).
Et comparaison des versions : un remix ou un bootleg n'est pas le morceau d'origine."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from . import artists as A
from .model import Track
from .cleaner import clean_name
from .textutil import clean_title, norm, parse_filename, similarity, split_artist_title

_BRACKET = re.compile(r"[\(\[]([^\(\)\[\]]*)[\)\]]")
_VERSION_WORD = re.compile(
    r"\b(?:mix|remix|rmx|edit|bootleg|mashup|mash[\s-]?up|rework|remake|flip|vip|version|dub|refix|re-?edit|"
    r"reboot|kick\s?edit|hardstyle|uptempo|frenchcore|techno|intro|transition|anthem)\b", re.I)
_REMIX_WORD = re.compile(r"\b(?:remix|rmx|bootleg|mashup|mash[\s-]?up|rework|remake|flip|refix|reboot)\b", re.I)
_PLAIN = {"extended", "original", "radio", "club", "mix", "remix", "rmx", "edit", "bootleg", "vip", "version", "mashup",
          "mash", "up", "rework", "remake", "flip", "dub", "instrumental", "vocal", "main", "full", "long", "short",
          "album", "single", "intro", "outro", "clean", "dirty", "explicit", "dj", "tool", "the", "by", "and", "x", "vs",
          "feat", "ft", "official", "remastered", "remaster", "re", "refix", "reboot", "transition", "anthem", "acapella",
          "live", "video", "bpm", "uk", "us", "eu", "new", "special", "festival", "private", "preview", "free", "release", "dl"}
_POOL = re.compile(r"\s*\bby\s+(?:fuvi\s*clan|dropunited|crooklyn\s*clan|dj\s*city|bpm\s*supreme|heavy\s*hits|club\s*killers|zip\s*dj|"
                   r"promo\s*only|select\s*mix|dmc|mastermix)\b", re.I)          # rallongé par un pool : c'est toujours l'original
_NOISE = re.compile(r"\b(?:exclusive|exclu|free\s*(?:download|dl|release)|out\s*now|premi[eè]re|preview|teaser|full\s*track|"
                    r"official|audio|video|videoclip|lyrics?|visuali[sz]er|hq|hd|4k|dj\s*tool)\b", re.I)
_TAGS = re.compile(r"(?:^|\s)#\w[\w-]*")
_HOME = re.compile(r"\b(?:extended\s+maison|(?:home|eigen)\s+extended)\b", re.I)                              # fabriquée ici (core/extended.py) : c'est toujours l'original
_STOP = {"a", "an", "of", "de", "la", "le", "les", "in", "on", "for", "to", "with", "s"}
_CHANNEL = re.compile(
    r"\b(?:records?|recordings?|recs|music|musics|musik|label|official|officiel|channel|tv|vevo|lyrics?|zone|nation|"
    r"network|sounds?|entertainment|releases?|uploads?|topic|media|radio|hits|promo|promotions?|collective)\b|lyrics|vevo$", re.I)


# Noms d'artistes qui sont aussi des titres courants : pas une preuve à eux seuls
_COMMON = {"future", "gold", "images", "train", "kiss", "magic", "santa", "spice", "monica", "mario", "visage",
           "journey", "real life", "imagination", "trust", "blur", "europe", "survivor", "queen", "prince", "toto",
           "muse", "oasis", "nirvana", "drake", "sia", "alone", "energy", "believe", "satisfaction", "babylon", "angel",
           "angels", "faith", "phoenix", "gravity", "echo", "paradise", "eclipse", "illusion", "infinity", "zero",
           "galaxy", "alpha", "omega", "matrix", "delirium", "fantasy", "utopia", "euphoria", "september", "corona",
           "aqua", "sash", "helena", "sharam", "lorie", "tal", "raphael", "ruger", "tems", "rema", "krys", "loona"}

# ======================================================================================
# Versions
# ======================================================================================
def version(title: str) -> dict:
    """« Paradise (Vidojean x Oliver Loenn Afro House Remix) » ->
    {"base": "Paradise", "credit": {"vidojean", "oliver", "loenn", …}, "remix": True, "text": "…"}."""
    title = _HOME.sub("Extended Mix", _TAGS.sub(" ", _POOL.sub("", title or "")))
    credit: set[str] = set()
    remix, texts = False, []
    base = title

    def take(text: str) -> bool:
        nonlocal remix
        if not _VERSION_WORD.search(text) or re.match(r"\s*(?:feat|ft|featuring|with)\b", text, re.I):
            return False
        texts.append(text.strip())
        if _REMIX_WORD.search(text):
            remix = True
        words = [w for w in norm(text).split() if w not in _PLAIN and w not in _STOP and not w.isdigit()]
        credit.update(words)
        return True
    for m in list(_BRACKET.finditer(title)):
        if take(m.group(1)):
            base = base.replace(m.group(0), " ")
        elif re.match(r"\s*(?:feat|ft|featuring|with)\b", m.group(1), re.I) or _NOISE.search(m.group(1)):
            base = base.replace(m.group(0), " ")
    m = re.search(r"\s+-\s+([^-]*\b(?:mix|remix|edit|bootleg|version|mashup)\b[^-]*)$", base, re.I)
    if m and take(m.group(1)):
        base = base[:m.start()]
    base = re.sub(r"\s+(?:feat\.?|ft\.?|featuring)\s+.*$", "", base, flags=re.I)
    base = re.sub(r"\s+[\(\[]?(?:extended|original|radio|club)\s+(?:mix|edit|version)[\)\]]?\s*$", "", base, flags=re.I)
    return {"base": " ".join(base.split()).strip(" -"), "credit": credit, "remix": remix or bool(credit),
            "text": " · ".join(texts)}


def brackets(title: str) -> list[str]:
    """Textes entre parenthèses ou crochets (sauf les invités)."""
    return [m.group(1).strip() for m in _BRACKET.finditer(title or "")
            if not re.match(r"\s*(?:feat|ft|featuring|with)\b", m.group(1), re.I)]


def same_version(a: dict, b: dict) -> bool:
    """Même version (ou versions sans crédit particulier : original, extended, radio edit…)."""
    if not a["credit"] and not b["credit"]:
        return True
    if not a["credit"] or not b["credit"]:
        return False
    inter = len(a["credit"] & b["credit"])
    return inter / min(len(a["credit"]), len(b["credit"])) >= 0.5


def remixer(title: str) -> str:
    """« Waterfalls (Louie Crick Extended Remix) » -> « Louie Crick »."""
    for m in _BRACKET.finditer(_POOL.sub("", title or "")):
        t = m.group(1)
        if not re.search(r"\b(?:remix|rmx|bootleg|mashup|rework|flip|edit|mix|refix|reboot|vip)\b", t, re.I):
            continue
        name = re.sub(r"\b(?:extended|original|radio|club|remix|rmx|bootleg|mashup|rework|flip|edit|mix|refix|reboot|vip|"
                      r"version|dub|festival|private|official|re)\b\.?", " ", t, flags=re.I)
        name = " ".join(re.sub(r"['‘’\"“”]", " ", name).split() if re.search(r"(?<!\w)['‘\"“]", name) else name.split()).strip(" -'\"")
        if len(name) >= 2 and not name.isdigit():
            return name
    return ""


# ======================================================================================
# Artiste / titre
# ======================================================================================
def _artist_like(name: str) -> str:
    return re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", name or "").strip()


def _swapped(left: str, right: str) -> tuple[str, str]:
    """« Pullover » / « Armin van Buuren vs Speedy J (Extended Mix) » : (artiste, titre) à l'endroit."""
    m = re.search(r"\s*((?:[\(\[][^\)\]]*[\)\]]\s*)+)$", right)
    mix = m.group(1).strip() if m else ""
    name = right[:m.start()].strip() if m else right.strip()
    r = re.match(r"^(.*?)\s+((?:extended\s+|radio\s+|vip\s+|original\s+)?(?:remix|bootleg|edit|mashup|rework|flip|mix))$", name, re.I)
    if r and not mix:                       # « Narcotic - Dimitri Vegas vs Ummet Ozcan Remix »
        mix, name = f"({name})", r.group(1)
    return name or left, f"{left} {mix}".strip() if name else right


def swap(t: Track) -> None:
    t.artist, t.title = _swapped(t.artist, t.title)


def _only_version(text: str) -> bool:
    """« Extended Mix », « 2019 Remaster », « Radio Edit » : une version, pas un titre."""
    bare = _BRACKET.sub(" ", text or "").strip()
    return not bare or bool(re.match(r"^[^-]*\b(?:mix|remix|edit|version|remaster(?:ed)?|live|bootleg)\b[^-]*$", bare, re.I))


def prepare(t: Track, clean: bool = True) -> None:
    """Déduit artiste/titre quand les tags sont vides ou mal remplis."""
    if t.title and " - " in t.title.replace(" – ", " - ").replace(" — ", " - "):
        sp = split_artist_title(clean_title(t.title))
        if sp and not _only_version(sp[1]):
            left, right = sp
            if not t.artist:
                t.artist, t.title = left, right
                t.from_filename.update({"artist", "title"})
            else:
                ka = A.key(t.artist)
                near_l = similarity(t.artist, left) >= 0.75 or ka in A.keys_of(left)
                near_r = similarity(t.artist, _artist_like(right)) >= 0.85 or ka in A.keys_of(_artist_like(right))
                if near_l:                                       # « Benny Benassi - Satisfaction » dans le titre
                    t.artist = left if len(left) > len(t.artist) else t.artist
                    t.title = right
                elif near_r:                                     # titre « Titre - Artiste » alors que l'artiste est connu
                    m = re.search(r"\s*((?:[\(\[][^\)\]]*[\)\]]\s*)+)$", right)
                    t.title = f"{left} {m.group(1).strip()}".strip() if m else left
                else:
                    fn = norm(t.path.stem)
                    seen_file = norm(_artist_like(right)) in fn and norm(_artist_like(left)) in fn
                    label = norm(t.artist) in A.knowledge()["labels"] or bool(_CHANNEL.search(t.artist))
                    if label or (seen_file and norm(t.artist) not in fn):
                        t._uploader = t.artist                    # type: ignore[attr-defined]
                        t.artist, t.title = left, right
                        t.from_filename.update({"artist", "title"})
    if not t.title:
        fa, ft, fn_no = parse_filename(t.path.stem)
        if clean:
            stem = clean_name(t.path.stem)
            fa, ft, _no = parse_filename(stem)
            if not fa and not t.artist:                           # « avicii levels »
                hit = A.inside(ft, common=_COMMON)
                if hit and hit[1]:
                    fa, ft = hit
                    t._guess = True                              # type: ignore[attr-defined]
        t.title = ft
        t.from_filename.add("title")
        if not t.artist and fa:
            t.artist = fa
            t.from_filename.add("artist")
        if fn_no and not t.tracknumber:
            t.tracknumber = fn_no
        t.add_source("nom de fichier")
    if clean:
        t.title = clean_title(t.title)
    if re.fullmatch(r"\s*[\(\[][^\)\]]+[\)\]]\s*", t.title or "") and t.artist and "artist" in t.from_filename:
        t.title, t.artist = f"{t.artist} {t.title.strip()}", remixer(t.title) or t.artist   # « Pedro - (Jax Jones Remix) »
        t._oriented = True                                       # type: ignore[attr-defined]


def _is_artist(text: str, names: set[str]) -> bool:
    """« Imagine Dragons (Vaskan Remix) » : un des noms cités est un artiste connu."""
    s = re.sub(r"\s+(?:extended\s+|radio\s+|vip\s+)?(?:remix|bootleg|edit|mashup|rework|flip)$", "", _artist_like(text), flags=re.I)
    ks = A.keys_of(s)
    if len(ks) == 1 and ks[0] in _COMMON:
        return False
    return any(k in names for k in ks if len(k) > 2 or k in A.knowledge()["style"])


def _known_names() -> set[str]:
    kb = A.knowledge()
    return set(kb["style"]) | set(kb["aussi"]) | set(kb["groupes"])


def inverted(tracks: list[Track]) -> list[tuple[Track, str, str]]:
    """Morceaux déjà rangés dont le titre et l'artiste sont échangés (« Radioactive » par « Imagine
    Dragons (Vaskan Remix) »), avec l'artiste et le titre remis à l'endroit. Prudent : le titre cite un
    artiste connu (de la base, ou qui a déjà au moins 3 autres titres dans la bibliothèque), et
    l'artiste affiché n'en est pas un."""
    base, titles = _known_names(), defaultdict(set)
    for t in tracks:
        for k in A.keys_of(t.artist or ""):
            titles[k].add(norm(t.title or ""))
    names = base | {k for k, v in titles.items() if len(v) >= 3 and len(k) > 2}
    out = []
    for t in tracks:
        if not t.artist or not t.title or _is_artist(t.artist, names):
            continue
        sp = split_artist_title(clean_title(t.title))
        if sp and not _only_version(sp[1]):                  # « Edward Maya - Stereo love », posté par « LyricsZone »
            if _is_artist(sp[0], names):
                out.append((t, *sp))
            elif _is_artist(sp[1], names):
                out.append((t, *_swapped(*sp)))
            continue
        if any(len(titles[k]) > 1 for k in A.keys_of(t.artist)):
            continue                                         # plusieurs titres : c'est bien un artiste
        s = re.sub(r"\s+(?:extended\s+|radio\s+|vip\s+)?(?:remix|bootleg|edit|mashup|rework|flip)$", "", _artist_like(t.title), flags=re.I)
        ks = A.keys_of(s)
        if any(k in names and (len(k) > 3 or k in A.knowledge()["style"]) for k in ks) and not (len(ks) == 1 and ks[0] in _COMMON):
            out.append((t, *_swapped(t.artist, t.title)))
    return out


def orient(tracks: list[Track], known: set[str] | None = None) -> int:
    """Remet à l'endroit les « Titre - Artiste » d'un lot. Pour chaque fichier nommé « X - Y » :
    1. un des deux est un artiste connu (base, bibliothèque, tags des autres morceaux) ;
    2. ou un nom qui revient souvent du même côté avec des titres différents (« … - Sunrize ») ;
    3. sinon on suit la façon dont le reste du dossier est nommé. Renvoie le nombre d'échanges."""
    todo = [t for t in tracks if {"artist", "title"} <= t.from_filename and t.artist and t.title
            and not getattr(t, "_oriented", False)]
    if not todo:
        return 0
    names = _known_names() | set(known or ())
    for t in tracks:
        if t.artist and "artist" not in t.from_filename:
            names.update(A.keys_of(t.artist))
    lefts, rights = defaultdict(set), defaultdict(set)      # nom -> ce qu'il y a de l'autre côté
    for t in todo:
        a, b = A.key(_artist_like(t.artist)), A.key(_artist_like(t.title))
        lefts[a].add(b)
        rights[b].add(a)

    verdict: dict[int, int] = {}                             # +1 : bon sens, -1 : à échanger
    for t in todo:
        la, ra = _is_artist(t.artist, names), _is_artist(t.title, names)
        if la != ra:
            verdict[id(t)] = 1 if la else -1
            continue
        a, b = A.key(_artist_like(t.artist)), A.key(_artist_like(t.title))
        nl, nr = len(lefts[a]), len(rights[b])
        if nr >= 3 and nr >= 2 * nl:
            verdict[id(t)] = -1
        elif nl >= 3 and nl >= 2 * nr:
            verdict[id(t)] = 1
    by_dir: dict = defaultdict(Counter)
    for t in todo:
        if id(t) in verdict:
            by_dir[t.path.parent][verdict[id(t)]] += 1
    n = 0
    for t in todo:
        v = verdict.get(id(t))
        if v is None:                                        # comme le reste du dossier
            c = by_dir[t.path.parent]
            tot = c[1] + c[-1]
            if tot >= 4 and c[-1] >= 0.75 * tot:
                v = -1
        if v == -1:
            swap(t)
            t.add_source("artiste et titre remis à l'endroit")
            n += 1
        if v:
            t._oriented = True                               # type: ignore[attr-defined]
    return n
