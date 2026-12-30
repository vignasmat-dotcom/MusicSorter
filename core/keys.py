"""Tonalités musicales : notation anglaise, française et roue de Camelot."""
from __future__ import annotations

import re
from functools import lru_cache

MAJOR_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
MINOR_NAMES = ["Cm", "C#m", "Dm", "Ebm", "Em", "Fm", "F#m", "Gm", "G#m", "Am", "Bbm", "Bm"]
FR_MAJOR = ["Do", "Ré♭", "Ré", "Mi♭", "Mi", "Fa", "Fa♯", "Sol", "La♭", "La", "Si♭", "Si"]
FR_MINOR = ["Do", "Do♯", "Ré", "Mi♭", "Mi", "Fa", "Fa♯", "Sol", "Sol♯", "La", "Si♭", "Si"]

_NOTE_PC = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
_FR_PC = {"do": 0, "re": 2, "ré": 2, "mi": 4, "fa": 5, "sol": 7, "la": 9, "si": 11}


def camelot(pc: int, minor: bool) -> str:
    rel = (pc + 3) % 12 if minor else pc
    n = ((rel * 7) % 12 + 7) % 12 + 1
    return f"{n}{'A' if minor else 'B'}"


def name(pc: int, minor: bool) -> str:
    return (MINOR_NAMES if minor else MAJOR_NAMES)[pc % 12]


def name_fr(pc: int, minor: bool) -> str:
    return f"{(FR_MINOR if minor else FR_MAJOR)[pc % 12]} {'mineur' if minor else 'majeur'}"


def _from_camelot(n: int, minor: bool) -> tuple[int, bool]:
    rel = ((n - 8) * 7) % 12
    return ((rel - 3) % 12 if minor else rel), minor


@lru_cache(maxsize=4096)
def parse(s: str) -> tuple[int, bool] | None:
    """Comprend « Am », « A minor », « F#m », « Bbm », « 8A », « 1m » (Open Key), « La mineur »..."""
    if not s:
        return None
    s = s.strip().replace("♯", "#").replace("♭", "b")
    if not s:
        return None
    m = re.fullmatch(r"0?(\d{1,2})\s*([ABab])", s)                       # Camelot
    if m and 1 <= int(m.group(1)) <= 12:
        return _from_camelot(int(m.group(1)), m.group(2).upper() == "A")
    m = re.fullmatch(r"(\d{1,2})\s*([dmDM])", s)                         # Open Key (Traktor)
    if m and 1 <= int(m.group(1)) <= 12:
        n = (int(m.group(1)) + 6) % 12 + 1
        return _from_camelot(n, m.group(2).lower() == "m")
    m = re.fullmatch(r"(do|ré|re|mi|fa|sol|la|si)\s*(#|b|dièse|diese|bémol|bemol)?\s*"
                     r"(majeur|mineur|maj|min|m)?", s, re.I)               # français
    if m:
        pc = _FR_PC[m.group(1).lower()]
        acc = (m.group(2) or "").lower()
        pc += 1 if acc in ("#", "dièse", "diese") else -1 if acc in ("b", "bémol", "bemol") else 0
        mode = (m.group(3) or "").lower()
        return pc % 12, mode in ("mineur", "min", "m")
    m = re.fullmatch(r"([A-Ga-g])\s*(#|b)?\s*[-_ ]?\s*(m|min|minor|moll|M|maj|major|dur)?", s)
    if m:
        pc = _NOTE_PC[m.group(1).lower()]
        pc += {"#": 1, "b": -1}.get(m.group(2) or "", 0)
        mode = m.group(3) or ""
        minor = mode in ("m", "min", "minor", "moll") or (mode.lower() in ("min", "minor"))
        return pc % 12, minor
    return None


def pack(key: str, sure: float) -> str:
    """Tonalité entendue et certitude, en une ligne : « Am:0.93 »."""
    return f"{key}:{sure:.2f}" if key else ""


def unpack(text: str) -> tuple[str, float]:
    k, _, s = (text or "").partition(":")
    try:
        return k, float(s)
    except ValueError:
        return k, 0.0


def other(written: str, heard: str, least: float = 0.7) -> tuple[str, float] | None:
    """La tonalité entendue, si elle contredit celle qui est écrite et que l'écoute est assez sûre d'elle."""
    k, sure = unpack(heard)
    a, b = parse(written), parse(k)
    return (k, sure) if a and b and a != b and sure >= least else None


# Les 24 tonalités dans l'ordre de la roue de Camelot : 1A..12A puis 1B..12B
ALL_KEYS = [name(*_from_camelot(n, minor)) for minor in (True, False) for n in range(1, 13)]


def describe(key: str) -> str:
    """« Am » -> « Am · La mineur · 8A »."""
    p = parse(key)
    if not p:
        return key
    return f"{name(*p)} · {name_fr(*p)} · {camelot(*p)}"
