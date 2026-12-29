"""Styles musicaux : « Tech House », « Hard Techno », « Rap FR »...

Chaque source (rekordbox, tags du fichier, Discogs, MusicBrainz, iTunes, Last.fm, Deezer) propose
des noms de genre/style. Ils sont ramenés à la liste de styles de styles.json, puis départagés
par un vote pondéré :
  - un style précis bat toujours un style générique (« Électro ») ;
  - un style enfant absorbe les voix de son parent (Hard Techno + Techno -> Hard Techno),
    pour que le style le plus précis l'emporte.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .artists import key as artist_key
from .config import APP_DIR, data_dir
from .textutil import strip_accents, title_case_genre

STYLES_FILE = "styles.json"

# Poids de chaque source (plus c'est haut, plus on lui fait confiance)
W_REKORDBOX = 6.0
W_FILE_TAG = 3.0
W_FILE_TAG_LOW = 1.5        # quand « le style trouvé en ligne prime » est coché
W_DISCOGS = 3.0
W_MB_RECORDING = 2.5
W_MB_ARTIST = 1.2
W_ITUNES = 2.0
W_LASTFM_TRACK = 2.0
W_LASTFM_ARTIST = 1.0
W_DEEZER = 1.5
W_DISCOGS_ARTIST = 2.0      # styles des autres sorties de l'artiste (recherche approfondie)
W_WIKIDATA = 1.6            # genres de l'artiste sur Wikidata
W_FOLDER = 2.0              # nom du dossier où se trouve le morceau (« tech house »)
W_ALBUM_HINT = 1.2          # style écrit dans l'album/commentaire (« Tech House Top Chart »)
W_SAME_ARTIST = 1.8         # style de tes autres morceaux du même artiste
CHILD_THRESHOLD = 0.35      # un style enfant reprend son parent s'il a au moins 35 % de ses voix
FAMILY_THRESHOLD = 0.2      # Rawstyle reprend les voix « Hardstyle » (les sources ne font pas la différence)
W_ARTIST_LIST = 3.0         # artiste connu pour ce style (listes de connaissances.json / styles.json)
W_TITLE = 3.5               # style écrit dans la version : « (Afro House Remix) »
W_LABEL = 1.6               # label spécialisé (Drumcode -> techno, Scantraxx -> hardstyle)
W_YOUTUBE = 2.0              # style écrit dans le titre ou les mots-clés d'une vidéo YouTube
W_AUDIUS = 1.8               # style indiqué par l'auteur sur Audius
W_COMPILATION = 1.2         # le morceau figure sur « Tech House Essentials »

# Noms de styles qui sont aussi des mots courants dans les titres d'albums (« Renaissance »,
# « Christmas Hits », « Acoustic Sessions ») : jamais pris comme indice dans un album / commentaire
KEYWORD_STOP = {
    "acoustic", "acoustique", "country", "tropical", "uplifting", "high energy", "christmas", "holiday",
    "healing", "traditional", "folklore", "russian", "oriental", "turkish", "medieval", "musical", "musicals",
    "fusion", "jungle", "stoner", "boogie", "swing", "classic rock", "classic house", "symphony", "symphonic",
    "orchestral", "baroque", "gospel", "christian", "worship", "comedy", "humour", "parody", "parodie",
    "experimental", "industrial", "minimal", "minimalism", "minimalist", "sleep", "relaxation", "meditation",
    "unplugged", "psychedelic", "underground", "romantic", "classical", "classique", "soundtrack", "score",
    "american", "americana", "nashville", "carnival", "carnaval", "latin", "latino", "arabic", "celtic",
    "hawaiian", "gypsy", "balkan", "tzigane", "cuban", "greek", "persian", "punjabi", "slowed", "sped up",
    "freestyle", "new beat", "balearic", "bubbling", "freeform", "abstract", "standards", "crooner", "crooners", "traditional pop", "live set", "radio show",
    "mambo", "rumba", "batida", "banda", "benga", "valse", "halloween", "anniversaire", "karaoke", "eurovision", "chutney", "copla",
    "wonky", "cabaret", "nordic", "portuguese", "ethiopian", "israeli", "armenian", "polynesian", "tahitian", "neapolitan", "napoletana",
    "devotional", "fanfare", "novelty", "ethereal", "hillbilly", "maritime", "go go", "cha cha cha", "descarga", "pachanga", "charanga",
    "guajira", "hymnes", "slowcore", "deep soul", "deep funk", "classic soul", "classic funk", "epic music", "epic orchestral", "binaural",
    "light music", "space age", "music hall", "tarantella", "gamelan", "wave music", "soul music", "funk music", "american rap",
    "native american", "folk pop", "dark pop", "country dance", "line dance",
}
# Étiquettes fourre-tout des classements et « pools » : une famille, pas un style précis
BROAD_TAGS = {
    **dict.fromkeys(("dance and electro pop", "dance electro pop", "dance electropop", "dance pop", "pop dance",
                     "electro pop dance", "dance and pop", "club dance", "commercial dance", "commercial house"), "Dance Pop"),
    **dict.fromkeys(("edm and electro", "edm electro", "dance and edm", "dance edm", "electro dance", "dance and electro",
                     "dance electro", "mainstage", "main stage", "edm mainstage", "mainstage edm"), "Big Room"),
    **dict.fromkeys(("trap dubstep and future bass", "trap dubstep future bass", "bass music"), "Dubstep")}
W_BROAD = 1.4               # « Dance & Electro Pop » écrit dans le fichier : utile seulement à défaut de mieux
W_ARTIST_WEAK = 1.55        # artiste connu, mais à un tempo inhabituel pour son style

CONFIDENT = 2.0             # en dessous, le style est jugé incertain : on cherche d'autres sources
WEAK = 1.9                  # en dessous : une seule source peu précise (label, compilation, autres morceaux de l'artiste)
SHAREABLE = 2.5             # score minimum pour transmettre un style aux autres morceaux de l'artiste


def norm_genre(s: str) -> str:
    s = strip_accents(str(s or "")).lower()
    s = re.sub(r"\br\s*(?:&|and|n|'n'|’n’)\s*b\b|\brhythm\s+and\s+blues\b", "rnb", s)
    s = s.replace("&", " and ") if re.search(r"drum\s*&\s*bass|d\s*&\s*b", s) else s
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def genres_file() -> Path:
    """styles.json de l'utilisateur s'il existe, sinon celui fourni avec le programme."""
    user = data_dir() / STYLES_FILE
    return user if user.exists() else APP_DIR / STYLES_FILE


# Tempo habituel des styles (modifiable dans styles.json avec "bpm": [min, max])
BPM_RANGES: dict[str, tuple[float, float]] = {
    "Nu Disco & Disco": (105, 128), "Indie Dance": (105, 126), "Future Bass": (130, 172), "Breaks & UK Bass": (120, 150),
    "Synthwave": (80, 125), "Darksynth": (90, 135), "Phonk": (110, 170), "Drift Phonk": (120, 175), "Dance Pop": (95, 135),
    "House": (115, 132), "Tech House": (118, 132), "Deep House": (110, 128), "Afro House": (112, 128),
    "Bass House": (120, 132), "Progressive House": (118, 132), "Organic House": (105, 125),
    "Electro House": (122, 132), "Future House": (118, 130), "Techno": (120, 150),
    "Hard Techno": (135, 170), "Melodic Techno": (115, 132), "Minimal & Deep Tech": (118, 132),
    "Big Room": (124, 132), "Trance": (125, 145), "Psytrance": (135, 150), "Hardstyle": (140, 165),
    "Rawstyle": (145, 170), "Jumpstyle": (135, 155), "Hardcore": (155, 240), "Uptempo": (180, 240),
    "Frenchcore": (180, 240), "Drum & Bass": (160, 180), "Dubstep": (135, 150), "UK Garage": (126, 140),
    "Moombahton": (100, 115), "Amapiano": (108, 118), "Jersey Club": (130, 145),
}


class GenreMapper:
    def __init__(self, path: Path | None = None):
        self.path = path or genres_file()
        self.exact: dict[str, str] = {}
        self.keywords: list[tuple[str, str]] = []
        self.junk: set[str] = set()
        self.keep_unknown = True
        self.canonical_names: list[str] = []
        self.generic: set[str] = set()
        self.parents: dict[str, str] = {}
        self.colors: dict[str, str] = {}
        self.bpm: dict[str, tuple[float, float]] = {}
        self.family: dict[str, str] = {}             # Rawstyle -> Hardstyle (vote seulement)
        self.artist_style: dict[str, str] = {}       # « warface » -> Rawstyle
        self.covers: dict[str, list[str]] = {}       # Retro House -> [House, Trance…] : les sites ne le connaissent pas
        self.fresh: dict[str, str] = {}              # style -> version où il est arrivé
        self.came: dict[str, list[str]] = {}         # Melodic House -> [Melodic Techno] : où ses morceaux allaient avant
        self.also: dict[str, list[str]] = {}         # style -> ses autres noms (pour le trouver en tapant « gabber »)
        self.exact_names: set[str] = set()
        self.load()

    # ----------------------------------------------------------------------------------
    def load(self) -> None:
        try:
            data = json.loads(Path(self.path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        self.keep_unknown = bool(data.get("garder_styles_inconnus", data.get("garder_genres_inconnus", True)))
        self.junk = {norm_genre(j) for j in data.get("a_ignorer", data.get("genres_a_ignorer", []))}
        self.exact.clear()
        self.parents.clear()
        self.colors.clear()
        self.generic.clear()
        self.family.clear()
        self.artist_style.clear()
        self.covers.clear()
        self.fresh.clear()
        self.came.clear()
        self.also.clear()
        self.bpm = dict(BPM_RANGES)
        entries: list[tuple[str, list[str], dict]] = []
        for name, spec in (data.get("styles") or {}).items():
            spec = spec if isinstance(spec, dict) else {"alias": spec}
            entries.append((name, spec.get("alias") or [], spec))
        # Liste personnelle (styles.json modifié) : les styles ajoutés depuis dans le programme
        # (Rawstyle, Uptempo…) sont repris, et leurs noms passent avant ceux de l'ancienne liste
        added: list[tuple[str, list[str], dict]] = []
        if Path(self.path).resolve() != (APP_DIR / STYLES_FILE).resolve():
            try:
                base = json.loads((APP_DIR / STYLES_FILE).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                base = {}
            mine = {n.lower() for n, _, _ in entries} | {n.lower() for n in (data.get("generiques") or {})}
            for name, spec in (base.get("styles") or {}).items():
                if name.lower() not in mine and isinstance(spec, dict):
                    added.append((name, spec.get("alias") or [], spec))
            entries += added
        for name, spec in (data.get("generiques") or {}).items():
            spec = spec if isinstance(spec, dict) else {"alias": spec}
            entries.append((name, spec.get("alias") or [], spec))
            self.generic.add(name)
        for name, aliases in (data.get("genres") or {}).items():          # ancien format (v1)
            entries.append((name, aliases, {}))
        kw = {}
        self.canonical_names = []
        for name, aliases, spec in entries:
            self.canonical_names.append(name)
            if spec.get("parent"):
                self.parents[name] = spec["parent"]
            if spec.get("famille"):
                self.family[name] = spec["famille"]
            if spec.get("recouvre"):
                self.covers[name] = [x for x in spec["recouvre"] if x != name]
            if spec.get("depuis"):
                self.fresh[name] = str(spec["depuis"])
            if spec.get("vient_de"):
                self.came[name] = list(spec["vient_de"])
            self.also[name] = [a.lstrip("=") for a in aliases]
            for a in spec.get("artistes") or []:
                k = artist_key(a)
                if k:
                    self.artist_style.setdefault(k, name)
            if spec.get("couleur"):
                self.colors[name] = spec["couleur"]
            rng = spec.get("bpm")
            if isinstance(rng, (list, tuple)) and len(rng) == 2:
                try:
                    lo, hi = float(rng[0]), float(rng[1])
                    if 40 <= lo < hi <= 300:
                        self.bpm[name] = (lo, hi)
                except (TypeError, ValueError):
                    pass
            for a in [name, *aliases]:
                n = norm_genre(a)
                if n:
                    self.exact.setdefault(n, name)
                    if not a.startswith("="):       # « =retro » : le tag entier, jamais un mot dedans (« retro soul »)
                        kw.setdefault(n, name)
        for name, aliases, _ in added:              # les nouveaux styles gardent leurs propres noms
            for a in [name, *aliases]:
                n = norm_genre(a)
                if n:
                    self.exact[n] = name
                    if not a.startswith("="):
                        kw[n] = name
        for _ in range(3):                         # un enfant sans couleur prend celle du parent / de sa famille
            for name in self.canonical_names:
                up = self.parents.get(name) or self.family.get(name)
                if name not in self.colors and up in self.colors:
                    self.colors[name] = self.colors[up]
        self.exact_names = set(self.canonical_names)
        self.keywords = sorted(kw.items(), key=lambda x: -len(x[0]))
        self.kw_map = dict(kw)
        self.kw_words = max((k.count(" ") + 1 for k in kw), default=1)

    # ----------------------------------------------------------------------------------
    def is_junk(self, raw: str) -> bool:
        n = norm_genre(raw)
        return (not n) or n in self.junk or n.isdigit()

    def bpm_range(self, style: str) -> tuple[float, float] | None:
        """Tempo habituel d'un style (ou de son parent), pour corriger un BPM moitié/double."""
        for _ in range(3):
            if not style:
                return None
            if style in self.bpm:
                return self.bpm[style]
            style = self.parents.get(style) or self.family.get(style, "")
        return None

    def is_generic(self, style: str) -> bool:
        return style in self.generic

    def parent(self, style: str) -> str | None:
        return self.parents.get(style)

    def family_of(self, style: str) -> str:
        """Style « tête de famille » (Rawstyle -> Hardstyle ; Hardstyle -> Hardstyle)."""
        return self.family.get(style, style)

    def artist_hint(self, artist_keys: list[str]) -> str | None:
        for k in artist_keys:
            if k in self.artist_style:
                return self.artist_style[k]
        return None

    def artist_styles(self, k: str, year: int = 0) -> list[str]:
        """Styles d'un artiste connu, du plus habituel au moins habituel (clé d'artiste). L'année
        départage ceux qui ont changé de style (Tiësto : trance, puis big room)."""
        from .artists import knowledge
        out = [self.artist_style[k]] if k in self.artist_style else []
        kb = knowledge()
        if year and k in kb["epoques"]:
            st = next(st for y, st in kb["epoques"][k] if year <= y)
            if st in self.exact_names and st not in out:
                out.append(st)
        for st in [kb["style"].get(k), *kb["aussi"].get(k, [])]:
            if st and st in self.exact_names and st not in out:
                out.append(st)
        return out

    def title_style(self, text: str) -> str | None:
        """Style écrit dans une version de titre : « Vidojean Afro House Remix » -> Afro House."""
        n = norm_genre(text)
        n = re.sub(r"\bafro\b(?!\s+(?:house|tech|beats?|trap|pop|swing))", "afro house", n)
        kw = self._longest_keyword(n, lambda k: (len(k) >= 5 or k in ("dnb", "rnb")) and k not in KEYWORD_STOP
                                   and not self.is_generic(self.kw_map[k]))
        return self.kw_map[kw] if kw else None

    def has_children(self, style: str) -> bool:
        return style in set(self.parents.values())

    def canonical(self, raw: str) -> str | None:
        """Style correspondant, ou None si inconnu."""
        if self.is_junk(raw):
            return None
        whole = norm_genre(raw)
        parts = [norm_genre(p) for p in re.split(r"[;,|]+", str(raw))]
        parts = [p for p in parts if p and p not in self.junk]
        for cand in [whole, *parts]:
            if cand in self.exact:
                return self.exact[cand]
        for cand in [whole, *parts]:
            kw = self._longest_keyword(cand)
            if kw:
                return self.kw_map[kw]
        return None

    def _longest_keyword(self, text: str, accept=None) -> str | None:
        """Plus long nom de style contenu (mots entiers) dans un texte déjà normalisé."""
        words = text.split()
        best = None
        for i in range(len(words)):
            for j in range(i + 1, min(len(words), i + self.kw_words) + 1):
                g = " ".join(words[i:j])
                if g in self.kw_map and (best is None or len(g) > len(best)) and (accept is None or accept(g)):
                    best = g
        return best

    @staticmethod
    def _pieces(raw: str) -> list[str]:
        return [p.strip() for p in re.split(r"\s*;\s*|\x00", str(raw or "")) if p.strip()]

    def exact_style(self, name: str) -> str | None:
        """Style précis dont un nom correspond EXACTEMENT (pour les noms de dossiers)."""
        st = self.exact.get(norm_genre(name))
        return st if st and not self.is_generic(st) else None

    def keyword_style(self, text: str, min_len: int = 6) -> str | None:
        """Style précis cité dans un texte (« Tech House Top Chart - April »). Les mots trop courts
        ou trop courants (« house », « pop », « rap ») sont ignorés pour éviter les faux positifs."""
        n = norm_genre(text)
        if not n:
            return None
        kw = self._longest_keyword(n, lambda k: len(k) >= min_len and k not in KEYWORD_STOP
                                   and not self.is_generic(self.kw_map[k]))
        return self.kw_map[kw] if kw else None

    def needs_more(self, raws: list[str]) -> bool:
        """Vrai tant qu'aucun style précis « feuille » n'est connu (ex. seulement « Électro »,
        « House » ou « Rap ») : il vaut alors la peine d'interroger d'autres sources."""
        for raw in raws:
            for piece in self._pieces(raw):
                c = self.canonical(piece)
                if c and not self.is_generic(c) and not self.has_children(c):
                    return False
        return True

    # ----------------------------------------------------------------------------------
    def resolve_weighted(self, cands: list[tuple[str, float, bool]],
                         unknown: str = "Inconnu") -> tuple[str, str]:
        style, raw, _ = self.resolve_scored(cands, unknown)
        return style, raw

    def needs_more_weighted(self, cands: list[tuple[str, float, bool]]) -> bool:
        """Vrai si le style reste inconnu, générique, trop large (« House ») ou peu sûr."""
        style, _, score = self.resolve_scored(cands, "")
        return (not style) or self.is_generic(style) or self.has_children(style) or score < CONFIDENT

    def resolve_scored(self, cands: list[tuple[str, float, bool]],
                       unknown: str = "Inconnu") -> tuple[str, str, float]:
        """cands : (nom trouvé, poids, fiable). Les noms non reconnus ne sont gardés (comme
        style à part entière) que s'ils viennent d'une source fiable.
        Retourne (style, nom d'origine, score)."""
        return self.resolve_detail(cands, unknown)[:3]

    def resolve_detail(self, cands: list[tuple[str, float, bool]],
                       unknown: str = "Inconnu") -> tuple[str, str, float, str, float]:
        """Comme resolve_scored, avec le meilleur style qui le contredit : (style, nom d'origine, score,
        rival, score du rival)."""
        score: dict[str, float] = {}
        first: dict[str, int] = {}
        raw_of: dict[str, str] = {}
        order = 0
        for raw, weight, trusted in cands:
            for piece in self._pieces(raw):
                if self.is_junk(piece):
                    continue
                c = self.canonical(piece)
                if not c:
                    if not (trusted and self.keep_unknown):
                        continue
                    c = title_case_genre(piece)
                score[c] = score.get(c, 0.0) + float(weight)
                first.setdefault(c, order)
                raw_of.setdefault(c, piece)
                order += 1
        if not score:
            return unknown, "", 0.0, "", 0.0
        # Un style que les sites ne connaissent pas : ils disent « Trance » ou « House » faute de mieux, donc sans le contredire
        for c in [c for c in score if c in self.covers]:
            for other in self.covers[c]:
                if other in score and other not in self.covers:
                    score[c] += score.pop(other)
        # Les styles enfants reprennent les voix de leur parent (le plus précis gagne)
        for child in sorted(score, key=lambda c: -score[c]):
            p = self.parent(child)
            while p:
                if p in score and child in score and score[child] >= CHILD_THRESHOLD * score[p]:
                    score[child] += score.pop(p)
                p = self.parent(p)
        # Même famille (Rawstyle / Hardstyle) : les sources qui ne connaissent que « Hardstyle »
        # (Discogs, iTunes, nom du dossier) ne contredisent pas « Rawstyle »
        for child in sorted(score, key=lambda c: -score.get(c, 0)):
            f = self.family.get(child)
            if f and f in score and child in score and score[child] >= FAMILY_THRESHOLD * score[f]:
                score[child] += score.pop(f)
        specific = {c: v for c, v in score.items() if not self.is_generic(c)}
        pool = specific or score
        best = max(pool, key=lambda c: (pool[c], -first[c]))
        others = [c for c in specific if c != best and not self.akin(c, best)]
        rival = max(others, key=lambda c: (pool[c], -first[c]), default="")
        return best, raw_of[best], pool[best], rival, pool.get(rival, 0.0)

    def akin(self, a: str, b: str) -> bool:
        """Styles si proches que l'un ne contredit pas l'autre (Tech House et House, Rawstyle et Hardstyle)."""
        def line(x: str) -> set[str]:
            out = {x}
            for _ in range(3):
                up = self.parents.get(x) or self.family.get(x, "")
                if not up or up in out:
                    break
                out.add(up)
                x = up
            return out
        return bool(line(a) & line(b))

    def resolve(self, candidates: list[str], unknown: str = "Inconnu") -> tuple[str, str]:
        """Compatibilité : candidats par ordre de priorité, tous fiables."""
        n = len(candidates)
        return self.resolve_weighted([(c, float(n - i), True) for i, c in enumerate(candidates)], unknown)
