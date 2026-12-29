"""Laisser respirer le PC. Pendant un gros travail (analyse, rangement, écoute des voix), MusicSorter passe
après tout le reste : la fenêtre, le son et les autres logiciels gardent la priorité, et un ou deux cœurs
du processeur restent libres."""
from __future__ import annotations

import os
import sys
import threading
from contextlib import contextmanager

NORMAL, BELOW = 0x20, 0x4000                              # classes de priorité de Windows
_lock = threading.Lock()
_busy = 0


def ram_gb() -> float:
    """Mémoire du PC, en Go (8 si on ne sait pas)."""
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
                    (n, ctypes.c_uint64) for n in ("total", "free", "page", "page_free", "virtual", "virtual_free", "ext")]
            st = Status()
            st.length = ctypes.sizeof(Status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return st.total / 2 ** 30
            return 8.0
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except Exception:
        return 8.0


def many() -> int:
    """Écoutes en même temps pour un travail que tu attends : presque tous les cœurs, selon la mémoire."""
    n = os.cpu_count() or 4
    room = 3 if ram_gb() < 4.5 else 8 if ram_gb() < 9 else 12
    return max(2, min(room, n - 1 if n <= 6 else n - 2))


def few() -> int:
    """Écoutes en même temps pour un travail discret, en arrière-plan : un tiers des cœurs."""
    return max(1, min(4, ((os.cpu_count() or 4) - 1) // 3))


def _priority(level: int) -> bool:
    if not sys.platform.startswith("win"):
        return False                                     # ailleurs, on ne pourrait pas revenir à la normale
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        return bool(k.SetPriorityClass(k.GetCurrentProcess(), level))
    except Exception:
        return False


@contextmanager
def quiet():
    """Le temps d'un gros travail, tout le programme cède la place. Plusieurs travaux peuvent se chevaucher."""
    global _busy
    with _lock:
        _busy += 1
        if _busy == 1:
            _priority(BELOW)
    try:
        yield
    finally:
        with _lock:
            _busy -= 1
            if _busy == 0:
                _priority(NORMAL)
