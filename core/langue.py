"""Les quelques phrases que le moteur écrit lui-même (boîtes de Windows, titres de fenêtres, tableau exporté).
Tout le reste part en français vers l'interface, qui le traduit en l'affichant (app/ui/js/langue.js)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

LANGS = {"fr": "Français", "en": "English", "nl": "Nederlands"}
BOOKS = Path(__file__).resolve().parent.parent / "app" / "ui" / "langues"


@lru_cache(maxsize=4)
def _book(lang: str) -> dict[str, str]:
    try:
        return json.loads((BOOKS / f"{lang}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def valid(lang: str) -> str:
    return lang if lang in LANGS else "fr"


def say(text: str, lang: str) -> str:
    """La phrase dans la langue demandée ; en français si elle n'est pas traduite."""
    if lang == "fr" or lang not in LANGS:
        return text
    return _book(lang).get(text.replace("’", "'").replace("\u00a0", " ").strip(), text)
