"""Préparation des pochettes : redimensionnement, conversion JPEG, cache disque."""
from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path

from PIL import Image, ImageOps

from .config import data_dir

MIN_SIZE = 300          # en dessous : vignette trop petite, refusée
MAX_RATIO = 1.25        # une pochette est (presque) carrée


def cover_cache_dir() -> Path:
    d = data_dir() / "covers"
    d.mkdir(parents=True, exist_ok=True)
    return d


def check(data: bytes) -> str:
    """Vérifie une pochette téléchargée. Renvoie "" si elle est bonne, sinon la raison du refus."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            w, h = im.size
            if min(w, h) < MIN_SIZE:
                return f"trop petite ({w}×{h})"
            if max(w, h) / max(1, min(w, h)) > MAX_RATIO:
                return f"pas carrée ({w}×{h})"
            # Image vide = aucune différence entre le pixel le plus clair et le plus sombre
            # (une pochette noire avec juste un petit titre reste acceptée)
            spread = max(hi - lo for lo, hi in im.convert("RGB").getextrema())
            if spread < 12:
                return "image vide (une seule couleur)"
    except Exception:
        return "image illisible"
    return ""


def square(data: bytes) -> bytes | None:
    """Image de vidéo (16:9, ou 4:3 avec des bandes noires) -> carré du milieu. Sur les vidéos de labels,
    c'est exactement la pochette du disque."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            im = im.convert("RGB")
            w, h = im.size
            if w < h * 1.1:
                return data
            side = min(h, round(w * 9 / 16))                    # (sans les bandes du haut et du bas)
            box = ((w - side) // 2, (h - side) // 2)
            out = io.BytesIO()
            im.crop((*box, box[0] + side, box[1] + side)).save(out, "JPEG", quality=93)
            return out.getvalue()
    except Exception:
        return None


def backup_dir() -> Path:
    d = data_dir() / "anciennes_pochettes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def backup(old: bytes, music_path: Path) -> str | None:
    """Garde une copie de la pochette remplacée (dossier « anciennes_pochettes »)."""
    if not old:
        return None
    name = re.sub(r"[^\w\- ]+", "_", Path(music_path).stem)[:80]
    p = backup_dir() / f"{name} - {hashlib.sha1(old).hexdigest()[:8]}.jpg"
    if not p.exists():
        p.write_bytes(old)
    return str(p)


def prepare(data: bytes, max_size: int = 1000) -> bytes | None:
    """Image quelconque -> JPEG RGB d'au plus max_size px de côté. None si invalide/trop petite."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            fine = im.format == "JPEG" and len(data) < 600_000 and im.getexif().get(0x0112, 1) == 1
            im = ImageOps.exif_transpose(im) if not fine else im
            if min(im.size) < 200:
                return None
            if fine and max(im.size) <= max_size and im.mode == "RGB":     # déjà un bon JPEG : gardé tel quel (plus net, et bien plus rapide)
                im.load()                                                   # (vérifie qu'il est complet)
                return data
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im, mask=im.split()[-1])
                im = bg
            elif im.mode != "RGB":
                im = im.convert("RGB")
            if max(im.size) > max_size:
                im.thumbnail((max_size, max_size), Image.LANCZOS)
            out = io.BytesIO()
            im.save(out, "JPEG", quality=90, optimize=True, progressive=True)
            return out.getvalue()
    except Exception:
        return None


def store(data: bytes, max_size: int = 1000) -> str | None:
    """Prépare l'image et l'enregistre dans le cache ; renvoie son chemin."""
    jpeg = prepare(data, max_size)
    if not jpeg:
        return None
    name = hashlib.sha1(jpeg).hexdigest()[:24] + ".jpg"
    p = cover_cache_dir() / name
    if not p.exists():
        p.write_bytes(jpeg)
    return str(p)
