"""Ta photo derrière l'interface. Une copie est gardée avec les réglages ; l'écran reçoit une image déjà floutée
et à la bonne taille : la fenêtre n'a aucun filtre à calculer, elle reste fluide."""
from __future__ import annotations

import hashlib
import io
import threading
from pathlib import Path

from .config import data_dir

MAX = (3840, 2160)
_lock = threading.Lock()
_made: dict[tuple, bytes] = {}


def file() -> Path:
    return data_dir() / "fond.jpg"


def keep(path: str) -> str:
    """Copie la photo dans le dossier des réglages (l'original n'est pas touché). Renvoie sa signature."""
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        if im.width > MAX[0] or im.height > MAX[1]:                      # assez pour couvrir un écran 4K
            k = max(MAX[0] / im.width, MAX[1] / im.height)
            if k < 1:
                im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=93, subsampling=0)
    raw = buf.getvalue()
    tmp = file().with_suffix(".tmp")
    tmp.write_bytes(raw)
    tmp.replace(file())
    with _lock:
        _made.clear()
    return hashlib.sha1(raw).hexdigest()[:10]


def view(blur: int = 0, width: int = 1920) -> bytes | None:
    """L'image à montrer : `blur` de 0 (nette) à 100, pour une fenêtre large de `width` points."""
    from PIL import Image, ImageChops, ImageFilter
    p = file()
    if not p.exists():
        return None
    blur, width = max(0, min(100, int(blur))), next((w for w in (1280, 1920, 2560) if w >= int(width)), 3840)
    if blur >= 12:                                                       # floue : 1280 points suffisent, l'écran l'agrandit en douceur
        width = 1280
    k = (p.stat().st_mtime_ns, blur, width)
    with _lock:
        if k in _made:
            return _made[k]
        with Image.open(p) as im:
            im = im.convert("RGB")
            if im.width > width:
                im = im.resize((width, max(1, round(im.height * width / im.width))), Image.Resampling.LANCZOS)
        if blur:
            im = im.filter(ImageFilter.GaussianBlur(blur * 0.4 * im.width / 1920))
            grain = Image.effect_noise(im.size, 2).convert("RGB")        # un grain invisible : sans lui, les dégradés sombres font des marches
            im = ImageChops.add(im, grain, 1, -128)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88 if blur else 91, subsampling=0 if blur else 2)
        if len(_made) > 6:
            _made.pop(next(iter(_made)))
        _made[k] = buf.getvalue()
        return _made[k]


def forget() -> None:
    with _lock:
        _made.clear()
    file().unlink(missing_ok=True)
