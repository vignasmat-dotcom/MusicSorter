"""Nettoyage des noms des fichiers d'origine.

« Ransom & Mad-B - Bomberman (Official Video) [HQ] #hardstyle 🔥 [dQw4w9WgXcQ].mp4 »
devient « Ransom & Mad-B - Bomberman.mp4 ». Les infos utiles (Extended Mix, Remix, feat.)
sont gardées. Chaque renommage est noté dans l'historique (annulable).
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
import unicodedata
from pathlib import Path

from .textutil import _strip_youtube_id, clean_title, safe_component

_HASHTAG = re.compile(r"(?:^|\s)#[^\s#]+")
_PREFIX = re.compile(r"^\s*(?:\[|\()?\s*(?:premiere|world\s+premiere|out\s+now|new(?:\s+release)?|"
                     r"free\s+(?:download|dl|release)|exclusive|preview)\s*(?:\]|\))?\s*[:|\-–—]?\s+",
                     re.I)
_PROMO_BRACKETS = re.compile(
    r"\s*[\(\[\{]\s*(?:free\s*(?:download|dl|release)|out\s*now|premiere|preview|teaser|"
    r"[^\(\)\[\]\{\}]*\b(?:records|recordings|music\s+group|workz|label|copyright\s+free|"
    r"no\s+copyright|ncs)\b[^\(\)\[\]\{\}]*)\s*[\)\]\}]", re.I)
_TRAILING = re.compile(
    r"\s+(?:[-|]\s*)?(?:hq|hd|4k|uhd|1080p|720p|\d{3}\s*kbps|youtube|"
    r"official(?:\s+(?:music\s+)?(?:video\s*clip|videoclip|video|audio|clip|lyric\s+video))?|"
    r"(?:lyric\s+)?video\s*clip|videoclip|lyrics?|audio|visuali[sz]er|clip\s+officiel|"
    r"free\s+(?:download|dl)|(?:44|48|96)\s*k(?:hz)?|(?:mp3|flac|wav|m4a|aac))\s*$", re.I)
_BITRATE = re.compile(r"\s*[\(\[\{]\s*(?:(?:96|112|128|160|192|224|256|320)\s*(?:k|kbps|kbit/s|kb/s)?|\d{2,3}\s*(?:kbps|khz|kbit/s)|"
                      r"(?:mp3|flac|wav|m4a|aac)(?:\s*\d{2,4}\s*k?(?:bps)?)?)\s*[\)\]\}]", re.I)
_NUMBER = re.compile(r"^\s*(?:\d{1,3}\s*[.\-_)]\s+|0\d\s+)(?=\S*[^\W\d_])")
_EMPTY_BRACKETS = re.compile(r"\s*[\(\[\{]\s*[\)\]\}]")


def _drop_symbols(s: str) -> str:
    """Retire émojis et pictogrammes (🔥, ⚡, ★…)."""
    if s.isascii():
        return s
    out = []
    for c in s:
        cat = unicodedata.category(c)
        if cat in ("So", "Cs", "Co") or c in "\ufe0f\u200d\u20e3":
            out.append(" ")
        else:
            out.append(c)
    return "".join(out)


@lru_cache(maxsize=20000)
def clean_name(stem: str) -> str:
    """Nom de fichier (sans extension) débarrassé de ce qui n'est pas le morceau."""
    s = stem or ""
    if "_" in s and (" " not in s or s.count("_") > s.count(" ")):
        s = s.replace("_", " ")
    s = _drop_symbols(s)
    s = _strip_youtube_id(s.strip())
    s = _HASHTAG.sub(" ", s)
    s = _PREFIX.sub("", s)
    s = _NUMBER.sub("", s)                                  # « 01 - », « 12. » (mais pas « 50 Cent »)
    s = _BITRATE.sub("", s)
    s = re.sub(r"\s+[–—]\s+", " - ", s)
    for sep in (" | ", " ｜ ", " // "):
        if sep in s:
            left = s.split(sep, 1)[0].strip()
            if len(left) >= 3:
                s = left
    for _ in range(3):
        before = s
        s = _PROMO_BRACKETS.sub("", s)
        s = clean_title(s)
        s = _TRAILING.sub("", s)
        s = _EMPTY_BRACKETS.sub("", s)
        if s == before:
            break
    s = re.sub(r"\s*-\s*-\s*", " - ", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" -–—_.|,")
    return s or (stem or "").strip()


def name_from_tags(t) -> str:
    """« Artiste - Titre » d'après les infos trouvées pendant l'analyse."""
    artist, title = (t.artist or "").strip(), (t.title or "").strip()
    if not title:
        return ""
    return f"{artist} - {title}" if artist else title


def plan_renames(tracks, mode: str = "clean") -> list[dict]:
    """Renommages proposés : [{"track", "src", "dst"}], seulement pour les noms qui changent.
    mode « clean » : nettoyer le nom actuel ; « tags » : « Artiste - Titre » trouvés."""
    out = []
    taken: set[str] = set()
    for t in tracks:
        src = Path(t.path)
        stem = name_from_tags(t) if mode == "tags" else clean_name(src.stem)
        if not stem:
            continue
        stem = safe_component(stem, maxlen=150)
        dst = src.with_name(stem + src.suffix)
        if dst.name == src.name:
            continue
        i = 2
        while True:
            key = os.path.normcase(str(dst))
            exists_other = dst.exists() and not _same(dst, src)
            if key not in taken and not exists_other:
                break
            dst = src.with_name(f"{stem} ({i}){src.suffix}")
            i += 1
        taken.add(os.path.normcase(str(dst)))
        out.append({"track": t, "src": src, "dst": dst})
    return out


def _same(a: Path, b: Path) -> bool:
    try:
        return a.exists() and b.exists() and a.samefile(b)
    except OSError:
        return False


def apply_renames(items: list[dict], action=None, log=print) -> list[tuple[Path, Path]]:
    """Renomme les fichiers ; renvoie les (ancien, nouveau) réussis."""
    done = []
    for it in items:
        src, dst = Path(it["src"]), Path(it["dst"])
        try:
            if not src.exists():
                log(f"Introuvable : {src.name}")
                continue
            if dst.exists() and not _same(dst, src):
                log(f"Déjà pris, ignoré : {dst.name}")
                continue
            os.rename(src, dst)
        except OSError as e:
            log(f"Impossible de renommer {src.name} : {e}")
            continue
        if action is not None:
            action.record("rename", src, dst)
        done.append((src, dst))
    return done


def needs_cleaning(path: Path) -> bool:
    p = Path(path)
    return clean_name(p.stem) != p.stem
