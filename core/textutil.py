"""Outils texte : normalisation, nettoyage des titres, analyse des noms de fichiers,
similarité entre chaînes et noms de fichiers/dossiers valides sur tous les systèmes."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache


@lru_cache(maxsize=65536)
def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def strip_accents(s) -> str:
    s = s if isinstance(s, str) else ("" if s is None else str(s))
    return s if s.isascii() else _fold(s)


# --- Nettoyage des titres issus de YouTube & co ---------------------------------------
_JUNK_WORDS = (
    r"official|officiel(?:le)?|clip|lyrics?|lyric\s*video|paroles|audio|video|vid[ée]o|"
    r"visuali[sz]er|music\s*video|hd|hq|4k|1080p|720p|full\s*album|free\s*download|ncs\s*release"
)
_JUNK_BRACKETS = re.compile(
    r"\s*[\(\[\{][^\(\)\[\]\{\}]*\b(?:" + _JUNK_WORDS + r")\b[^\(\)\[\]\{\}]*[\)\]\}]", re.I)
_YOUTUBE_ID = re.compile(r"\s*[\[\(]?\b[-_A-Za-z0-9]{11}\b[\]\)]?\s*$")
_TRAILING_JUNK = re.compile(r"\s+[-|]\s*(?:" + _JUNK_WORDS + r")\s*$", re.I)


def clean_title(s: str) -> str:
    """Retire « (Official Video) », « [HD] », « | Lyrics », ... d'un titre."""
    if not s:
        return s
    out = _JUNK_BRACKETS.sub("", s)
    out = _TRAILING_JUNK.sub("", out)
    out = re.sub(r"\s{2,}", " ", out).strip(" -_|")
    return out or s.strip()


def _strip_youtube_id(s: str) -> str:
    m = _YOUTUBE_ID.search(s)
    if m and m.start() > 0:
        token = m.group(0).strip(" []()")
        mixed = re.search(r"[A-Z]", token[1:]) and re.search(r"[a-z]", token)
        # Un identifiant YouTube mélange majuscules/minuscules et contient souvent chiffres, - ou _
        if mixed and (re.search(r"[\d_-]", token) or "[" in m.group(0)):
            return s[:m.start()].rstrip(" -_")
    return s


def parse_filename(stem: str) -> tuple[str, str, int]:
    """Devine (artiste, titre, n° de piste) depuis un nom de fichier sans extension.

    Gère « Artiste - Titre », « 01 - Artiste - Titre », « 01. Titre », « 03 Titre »,
    les « _ » à la place des espaces et les fichiers téléchargés depuis YouTube.
    """
    s = stem.replace("_", " ")
    s = _strip_youtube_id(s)
    s = clean_title(s)
    track = 0
    m = re.match(r"^\s*(\d{1,3})\s*[-.)]\s+", s) or re.match(r"^\s*(0\d)\s+", s)
    if m:
        track = int(m.group(1))
        s = s[m.end():]
    parts = re.split(r"\s+[-–—]\s+|\s+-|-\s+", s, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        artist, title = parts[0].strip(), parts[1].strip()
        # « 01 - Artiste - Titre » : le n° peut aussi rester collé à l'artiste
        m2 = re.match(r"^(\d{1,2})\s*[-.]\s*(.+)$", artist)
        if m2 and not track:
            track, artist = int(m2.group(1)), m2.group(2)
        return artist, title, track
    return "", s.strip(), track


def split_artist_title(s: str) -> tuple[str, str] | None:
    """« Artiste - Titre » rangé entièrement dans le tag titre."""
    parts = re.split(r"\s+[-–—]\s+", s, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return parts[0].strip(), parts[1].strip()
    return None


# --- Comparaison -------------------------------------------------------------------
@lru_cache(maxsize=65536)
def norm(s: str) -> str:
    """Forme simplifiée pour comparer deux titres ou artistes."""
    s = strip_accents(s or "").lower()
    s = re.sub(r"[\(\[].*?[\)\]]", " ", s)              # (Remastered), [Live] ...
    s = re.sub(r"\b(?:feat|ft|featuring)\b\.?.*$", " ", s)
    s = s.replace("&", " and ")
    s = re.sub(r"^the\s+", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


@lru_cache(maxsize=65536)
def norm_keep_version(s: str) -> str:
    """Comme norm() mais garde « remix », « live », ... (pour repérer les vrais doublons)."""
    s = strip_accents(s or "").lower()
    s = re.sub(r"[\(\[]\s*(?:feat|ft|featuring)\b[^\)\]]*[\)\]]", " ", s)
    s = re.sub(r"\b(?:feat|ft|featuring)\b\.?[^\(\[]*", " ", s)
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def similarity(a: str, b: str) -> float:
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ratio = SequenceMatcher(None, na, nb).ratio()
    # Un titre contenu dans l'autre (« Titre » vs « Titre radio edit ») reste un bon signe
    if len(na) >= 4 and len(nb) >= 4 and (na in nb or nb in na):
        ratio = max(ratio, 0.88)
    # Même ensemble de mots dans un autre ordre
    if set(na.split()) == set(nb.split()):
        ratio = max(ratio, 0.95)
    return ratio


# --- Noms de fichiers et dossiers -------------------------------------------------
_RESERVED = {"CON", "PRN", "AUX", "NUL",
             *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
_REPLACE = {
    "/": "-", "\\": "-", ":": " -", "*": "", "?": "", '"': "'",
    "<": "(", ">": ")", "|": "-",
}


@lru_cache(maxsize=60000)
def safe_value(s: str) -> str:
    """Valeur insérable dans un nom de fichier (les « / » ne créent pas de sous-dossier)."""
    out = "".join(_REPLACE.get(c, c) for c in str(s))
    out = re.sub(r"[\x00-\x1f\x7f]", "", out)
    return re.sub(r"\s{2,}", " ", out).strip()


@lru_cache(maxsize=60000)
def safe_component(s: str, maxlen: int = 120) -> str:
    """Nom de dossier/fichier valide sous Windows, macOS et Linux."""
    out = safe_value(s)
    out = out.strip(" .")
    if len(out) > maxlen:
        out = out[:maxlen].rstrip(" .")
    if out.split(".")[0].upper() in _RESERVED:
        out = "_" + out
    return out or "_"


def title_case_genre(s: str) -> str:
    s = s.strip()
    if not s:
        return s
    if s.islower() or s.isupper():
        return " ".join(w[:1].upper() + w[1:].lower() if len(w) > 2 else w.capitalize()
                        for w in s.split())
    return s


_PLURAL = re.compile(r"\((s|x|es)\)")
_NUMBER = re.compile(r"(?<![\w.,/])\d+(?![\w,/]|\.\d)")


def accord(text: str) -> str:
    """« 3 morceau(x) rangé(s) » → « 3 morceaux rangés », « 1 morceau(x) » → « 1 morceau » : chaque
    (s) ou (x) s'accorde avec le nombre qui précède (à défaut, celui qui suit)."""
    if not _PLURAL.search(text or ""):
        return text
    nums = [(m.start(), int(m.group())) for m in _NUMBER.finditer(text)]

    def one(m):
        before = [n for at, n in nums if at < m.start()]
        n = before[-1] if before else (nums[0][1] if nums else 2)
        return m.group(1) if n > 1 else ""
    return _PLURAL.sub(one, text)
