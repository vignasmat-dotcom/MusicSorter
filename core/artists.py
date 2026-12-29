"""Artistes : découper « A & B vs C feat. D », reconnaître les vrais duos (« Above & Beyond »),
trouver l'artiste principal (pour un dossier par artiste) et unifier l'écriture des noms
(« Tiesto », « TIËSTO », « Tiësto » -> un seul dossier)."""
from __future__ import annotations

import json
import re
import threading
from collections import Counter
from functools import lru_cache
from pathlib import Path

from .textutil import norm, strip_accents

_SEP = re.compile(
    r"\s*(?:,|;|\s/\s|\s\+\s|\s×\s|\s·\s|\s&\s|\s[xX]\s|\s(?:vs|VS|Vs|versus)\.?\s|"
    r"[\s(\[](?:feat|ft|featuring|Feat|Ft|Featuring|FEAT|FT)\.?\s|\s(?:with|w/|avec|presents|pres\.?)\s)\s*")
_STRONG = re.compile(r"[\s(\[](?:feat|ft|featuring|with|w/|avec)\.?\s", re.I)   # invités : jamais l'artiste principal
UNKNOWN_ARTIST = "Artiste inconnu"

_lock = threading.Lock()
_known: dict | None = None


def _names(spec: dict) -> list[tuple[str, str]]:
    return [(style, n.strip()) for style, names in (spec or {}).items()
            for n in str(names).split(";") if n.strip()]


def knowledge() -> dict:
    """Base de connaissances (connaissances.json) : {"style": {clé: style}, "aussi": {clé: [styles]},
    "labels": {clé: style}, "groupes": {clé: nom affiché}, "epoques": {clé: [(année, style)]}}."""
    global _known
    with _lock:
        if _known is None:
            try:
                data = json.loads((Path(__file__).parent / "connaissances.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            style, also, labels, groups, shown = {}, {}, {}, {}, {}
            for st, n in _names(data.get("artistes")):
                k = key(n)
                if k:
                    style.setdefault(k, st)
                    shown.setdefault(k, n)
                    if _SEP.search(n) or "&" in n:
                        groups.setdefault(k, n)
            for st, n in _names(data.get("aussi")):
                k = key(n)
                if k and st not in also.setdefault(k, []):
                    also[k].append(st)
                if k:
                    shown.setdefault(k, n)
                if k and (_SEP.search(n) or "&" in n):
                    groups.setdefault(k, n)
            for st, n in _names(data.get("labels")):
                if norm(n):
                    labels.setdefault(norm(n), st)
            for n in DUOS:
                groups.setdefault(key(n), n)
            eras = {}
            for n, v in (data.get("epoques") or {}).items():
                steps = []
                for part in str(v).split(";"):
                    m = re.match(r"\s*(.+?)(?:\s+(\d{4}))?\s*$", part)
                    if m:
                        steps.append((int(m.group(2) or 9999), m.group(1)))
                if steps and not n.startswith("_"):
                    eras[key(n)] = steps
            groups = {k: n for k, n in groups.items() if re.sub(r"\b(?:and|x)\b", " ", norm(n)).split() not in _split_not()}
            _known = {"style": style, "aussi": also, "labels": labels, "groupes": groups, "noms": shown,
                      "epoques": eras}
        return _known


# Duos et groupes dont le nom contient un séparateur (jamais coupés)
DUOS = ("Simon & Garfunkel", "Hall & Oates", "Daryl Hall & John Oates", "Earth, Wind & Fire", "Tyler, The Creator",
        "Florence + The Machine", "Florence & The Machine", "Mumford & Sons", "Emerson, Lake & Palmer",
        "Crosby, Stills, Nash & Young", "Kool & The Gang", "Bob Marley & The Wailers", "Sam & Dave", "Ike & Tina Turner",
        "Sonny & Cher", "Salt-N-Pepa", "Macklemore & Ryan Lewis", "Bigflo & Oli", "Big Flo & Oli", "Camille & Julie",
        "Amadou & Mariam", "Peter & Sloane", "Images & Mots", "Seth Gueko & Al K-Pote", "Ariane & Lucas", "Dan + Shay",
        "Vitaa & Slimane", "AC/DC", "Matt & Kim", "She & Him", "Cookin' On 3 Burners", "Nick & Jay", "Nico & Vinz",
        "Sultan & Ned Shepard", "Sultan + Shepard", "Huey Lewis & The News", "Tom Petty & The Heartbreakers",
        "Gladys Knight & The Pips", "Echo & The Bunnymen", "Katrina & The Waves", "Chas & Dave", "Zeds Dead")
# Rencontres d'un jour entre deux artistes : pas un duo, chacun garde son dossier
_NOT_DUOS = {
    "anna miss monique", "amelie lens regal", "andy c fiora", "armen miran hraach", "bassjackers brohug", "bhaskar alok",
    "camelphat anyma", "chee taiki", "coone da tweekaz", "curbi mesto", "dom dolla mk", "dorian craft massano",
    "eliza rose interplanetary criminal", "eptic habstrakt", "eric prydz anyma", "eric prydz cirez d", "griz subtronics",
    "gareth emery ashley wallbridge", "gims vitaa", "jaded dombresky", "jay z kanye west", "jimpster osunlade", "jul gims",
    "kasablanca lane 8", "kream millean", "laidback luke chuckie", "layton giordani hi lo", "matroda dances with white girls",
    "minelli r3hab", "noizu westend", "porter robinson mat zo", "quintino sandro silva", "roger sanchez oliver heldens",
    "saymyname moksi", "skapes taiki nulight", "sound rush atmozfears", "tchami malaa", "tchami x malaa", "vicetone tony igy",
    "volac illusionize", "weska adam beyer", "westend cid", "zany dv8", "zatox activator", "nueki tolchonov"}


def _split_not() -> list[list[str]]:
    return [re.sub(r"\b(?:and|x)\b", " ", n).split() for n in _NOT_DUOS]


@lru_cache(maxsize=65536)
def key(name: str) -> str:
    """Clé de comparaison d'un nom d'artiste (sans accents, casse, ni « The »)."""
    s = strip_accents(name or "").lower().replace("ø", "o").replace("æ", "ae").replace("ß", "ss")
    s = s.replace("$", "s").replace("&", " and ").replace("+", " and ")
    s = re.sub(r"[^a-z0-9\u0400-\uffff]+", " ", s)
    s = re.sub(r"^the\s+", "", " ".join(s.split()))
    return s or (name or "").strip().lower()


def _pieces(artist: str) -> list[tuple[str, str]]:
    """[(séparateur qui précède, nom)]"""
    out, pos, sep = [], 0, ""
    for m in _SEP.finditer(artist):
        name = artist[pos:m.start()].strip(" ()[]")
        if name:
            out.append((sep, name))
            sep = m.group(0)
        pos = m.end()
    name = artist[pos:].strip(" ()[]")
    if name:
        out.append((sep, name))
    return out


def split(artist: str, extra_groups: dict | None = None) -> list[str]:
    """« Dimitri Vegas & Like Mike vs Ummet Ozcan » -> ["Dimitri Vegas & Like Mike", "Ummet Ozcan"]."""
    return list(_split_known(artist or "")) if not extra_groups else _split(artist, extra_groups)


@lru_cache(maxsize=30000)
def _split_known(artist: str) -> tuple[str, ...]:
    return tuple(_split(artist, None))


def _split(artist: str, extra_groups: dict | None) -> list[str]:
    artist = (artist or "").strip()
    if not artist:
        return []
    groups = knowledge()["groupes"]
    if key(artist) in groups or (extra_groups and key(artist) in extra_groups):
        return [artist]
    ps = _pieces(artist)
    out, i = [], 0
    while i < len(ps):
        took = 1
        for n in (3, 2):                                   # « A, B & C » connu comme un groupe
            if i + n <= len(ps):
                joined = ps[i][1] + "".join(f"{s if s.strip() != ',' else ', '}{x}" for s, x in ps[i + 1:i + n])
                k = key(joined)
                if k in groups or (extra_groups and k in extra_groups):
                    out.append(groups.get(k) or joined)
                    took = n
                    break
        else:
            out.append(ps[i][1])
        i += took
    seen, res = set(), []
    for n in out:
        k = key(n)
        if k and k not in seen:
            seen.add(k)
            res.append(n)
    return res


def keys_of(artist: str) -> list[str]:
    """Clés de chaque artiste crédité (le nom entier d'abord s'il s'agit d'un duo)."""
    names = split(artist)
    out = [key(n) for n in names]
    for _s, n in _pieces(artist):                           # membres d'un duo connus séparément
        k = key(n)
        if k not in out and len(k) > 1:
            out.append(k)
    return [k for k in out if len(k) > 1 or k.isdigit()]


_duo_index: dict | None = None


def _duos() -> dict:
    """1er membre -> [(nom du duo, {membres})] pour les duos connus (« Dimitri Vegas & Like Mike »)."""
    global _duo_index
    if _duo_index is None:
        idx: dict = {}
        for name in knowledge()["groupes"].values():
            parts = [key(x) for x in re.split(r"\s+(?:&|and|x)\s+|\s*,\s*", name, flags=re.I) if key(x)]
            if len(parts) == 2 and all(len(x) > 3 for x in parts):
                idx.setdefault(parts[0], []).append((name, set(parts)))
        _duo_index = idx
    return _duo_index


def primary(artist: str, official: str = "", extra_groups: dict | None = None) -> str:
    """Artiste principal d'un morceau. `official` : artiste principal donné par Deezer/iTunes
    (déjà correct pour les duos), utilisé s'il fait partie de ceux du morceau."""
    names = split(artist, extra_groups)
    if len(names) > 1:                       # « Dimitri Vegas, MOGUAI & Like Mike » : le duo est là en entier
        if key(names[0]) in knowledge()["groupes"]:
            return names[0]
        keys = {key(n) for n in names}
        for group, members in _duos().get(key(names[0]), ()):
            if members <= keys:
                return group
    if official:
        ko = key(official)
        whole = key(artist)
        if ko and (ko == whole or any(key(n) == ko for n in names) or
                   re.search(rf"(?:^|\s){re.escape(ko)}(?:\s|$)", whole)):
            return split(official, {ko: official})[0] if ko else official
    return names[0] if names else ""


def tidy(artist: str) -> str:
    """Un duo connu n'est crédité qu'une fois : « Dimitri Vegas, MOGUAI & Like Mike » ou
    « Dimitri Vegas & Like Mike, MOGUAI & Like Mike » -> « Dimitri Vegas & Like Mike & MOGUAI »."""
    names = split(artist)
    if len(names) < 2:
        return artist
    keys, out, drop = {key(n) for n in names}, [], set()
    for n in names:
        k = key(n)
        if k in drop:
            continue
        for duos in _duos().values():
            g = next((d for d in duos if key(d[0]) == k), None)
            if g and g[1] & keys:                                  # le duo, et encore l'un des deux
                drop |= g[1]
        duo = next((d for d in _duos().get(k, ()) if d[1] <= keys), None)
        if duo:                                                    # les deux, cités séparément
            drop |= duo[1] | {key(duo[0])}
            n = duo[0]
        out.append(n)
    if not drop:
        return artist
    return out[0] if len(out) == 1 else ", ".join(out[:-1]) + " & " + out[-1]


def inside(text: str, extra: set | None = None, common: set | frozenset = frozenset()) -> tuple[str, str] | None:
    """Nom de fichier sans tiret : « avicii levels » -> ("Avicii", "levels"). Seulement si le début
    (ou la fin) est un artiste connu ; un nom d'un seul mot doit être long et peu banal."""
    words = (text or "").split()
    names = knowledge()["noms"]
    for n in range(min(4, len(words) - 1), 0, -1):
        for left in (True, False):
            part, rest = (words[:n], words[n:]) if left else (words[-n:], words[:-n])
            k = key(" ".join(part))
            if (k in names or k in (extra or ())) and k not in common and (n > 1 or len(k) >= 5 and not k.isdigit()):
                return names.get(k) or " ".join(part), " ".join(rest).strip(" -_")
    return None


def _quality(name: str) -> tuple:
    """Entre plusieurs écritures : accents d'origine > casse normale > MAJUSCULES > minuscules."""
    letters = [c for c in name if c.isalpha()]
    accents = sum(1 for c in name if ord(c) > 127)
    mixed = any(c.islower() for c in letters) and any(c.isupper() for c in letters)
    lower_particles = len(re.findall(r"\b(?:van|von|de|der|den|of|the|and)\b", name))
    return (accents > 0, mixed, lower_particles, any(c.isupper() for c in letters))


class Canon:
    """Une seule écriture par artiste : celle des dossiers déjà créés, sinon l'officielle, sinon
    la plus soignée / fréquente."""

    def __init__(self):
        self.votes: dict[str, Counter] = {}
        self.fixed: dict[str, str] = {}

    def add(self, name: str, weight: float = 1.0, official: bool = False) -> None:
        name = (name or "").strip()
        k = key(name)
        if k:
            self.votes.setdefault(k, Counter())[name] += weight * (3 if official else 1)

    def fix(self, name: str) -> None:
        """Écriture imposée (dossier existant)."""
        k = key(name)
        if k:
            self.fixed.setdefault(k, name)

    def get(self, name: str) -> str:
        k = key(name)
        if k in self.fixed:
            return self.fixed[k]
        known = knowledge()["noms"].get(k)
        votes = self.votes.get(k)
        if not votes:
            return known if known and _quality(known) > _quality(name) else name
        best = max(votes, key=lambda n: (_quality(n)[:3], votes[n], n))
        if known and key(known) == k and _quality(known)[:3] > _quality(best)[:3]:
            return known
        return best
