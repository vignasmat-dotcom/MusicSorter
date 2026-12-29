"""Journal des erreurs (erreurs.log dans le dossier de données) : utile pour signaler un bug."""
from __future__ import annotations

import threading
import time
import traceback
from pathlib import Path

from .config import data_dir

_lock = threading.Lock()


def path() -> Path:
    return data_dir() / "erreurs.log"


def log_error(context: str, exc: BaseException | None = None) -> None:
    try:
        p = path()
        if p.exists() and p.stat().st_size > 2_000_000:
            p.replace(p.with_name("erreurs.ancien.log"))
        with _lock, open(p, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {context}\n")
            if exc is not None:
                f.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
            f.write("\n")
    except Exception:
        pass
