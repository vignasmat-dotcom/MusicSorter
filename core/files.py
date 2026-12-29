"""Fichiers et dossiers, sans surprise : un disque débranché ne bloque rien, une copie coupée ne laisse pas de
fichier à moitié écrit, et savoir si un fichier est dans un dossier ne demande rien au disque."""
from __future__ import annotations

import errno
import os
import shutil
import threading
import time
import zlib
from pathlib import Path

TEMP = ".ms-"                             # début du nom d'un fichier en cours d'écriture
_real: dict[str, tuple[float, str]] = {}
_quiet: list[int] = []


def reach(p, wait: float = 4.0) -> bool:
    """Ce dossier répond-il ? Un disque réseau endormi peut bloquer longtemps : on n'attend pas plus."""
    if not p:
        return False
    out: list[bool] = []
    th = threading.Thread(target=lambda: out.append(os.path.isdir(p)), daemon=True)
    th.start()
    th.join(wait)
    return bool(out and out[0])


def real(d: str) -> str:
    """Vrai chemin d'un dossier (raccourcis suivis), retenu une minute : le demander coûte cher sur un disque dur."""
    now, hit = time.monotonic(), _real.get(d)
    if hit and now - hit[0] < 60:
        return hit[1]
    try:
        r = os.path.normcase(os.path.realpath(d))
    except OSError:
        r = os.path.normcase(d)
    if len(_real) > 5000:
        _real.clear()
    _real[d] = (now, r)
    return r


def _under(a: str, root: str) -> bool:
    return a == root or a.startswith(root if root.endswith(os.sep) else root + os.sep)


def inside(p, root) -> bool:
    """`p` est-il dans `root` ? Presque toujours, les noms suffisent."""
    if not root:
        return False
    p, root = str(p), str(root)
    if ".." not in p and _under(os.path.normcase(os.path.normpath(p)), os.path.normcase(os.path.normpath(root))):
        return True
    d, name = os.path.split(p)
    return _under(os.path.join(real(d or "."), os.path.normcase(name)), real(root))


def same_drive(a, b) -> bool:
    try:
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


def full(e: BaseException) -> bool:
    """Le disque est plein ?"""
    return isinstance(e, OSError) and (e.errno == errno.ENOSPC or getattr(e, "winerror", 0) in (39, 112))


def free(p) -> int:
    """Place libre sur le disque de ce dossier (le plus proche qui existe)."""
    p = Path(p)
    for d in (p, *p.parents):
        try:
            return shutil.disk_usage(d).free
        except OSError:
            continue
    return -1


def temp_of(dest: Path) -> Path:
    return dest.with_name(f"{TEMP}{zlib.crc32(dest.name.encode('utf-8', 'replace')):08x}{dest.suffix}")


def copy_aside(src: Path, dest: Path) -> Path:
    """Copie `src` à côté de `dest`, sous un nom provisoire. Il ne prend son vrai nom qu'une fois complet."""
    t = temp_of(dest)
    try:
        shutil.copy2(str(src), str(t))
        a, b = os.path.getsize(src), os.path.getsize(t)
        if a != b:
            raise OSError(f"copie incomplète ({b} octets sur {a})")
    except BaseException:
        drop(t)
        raise
    return t


def settle(tmp: Path, dest: Path) -> None:
    """Donne son vrai nom à une copie complète. (Un antivirus qui la lit peut faire patienter un instant.)"""
    for wait in (0.05, 0.1, 0.2, 0.4, 0.8, 1.6, 0):
        try:
            os.rename(tmp, dest)
            return
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


def rename(src: Path, dest: Path) -> bool:
    """Déplace sur le même disque (instantané). False : c'est un autre disque, il faut copier."""
    try:
        settle(src, dest)
        return True
    except OSError as e:
        if e.errno == errno.EXDEV:
            return False
        raise


def drop(p) -> None:
    if p:
        try:
            os.unlink(p)
        except OSError:
            pass


class Listing:
    """Contenu des dossiers, lu une seule fois : sait si un fichier existe sans le demander au disque à chaque fois."""

    def __init__(self):
        self.dirs: dict[str, set[str] | None] = {}

    def has(self, p) -> bool:
        d, name = os.path.split(str(p))
        got = self.dirs.get(d, 0)
        if got == 0:
            try:
                with os.scandir(d) as it:
                    got = {os.path.normcase(e.name) for e in it}
            except OSError:
                got = None
            self.dirs[d] = got
        return bool(got) and os.path.normcase(name) in got


def same(a, b) -> bool:
    """Deux chemins vers le même fichier ?"""
    a, b = str(a), str(b)
    if os.path.normcase(a) == os.path.normcase(b):
        return True
    (da, na), (db, nb) = os.path.split(a), os.path.split(b)
    if os.path.normcase(na) == os.path.normcase(nb) and real(da or ".") == real(db or "."):
        return True
    if na.lower() != nb.lower() or os.path.normcase(na) == os.path.normcase(nb):
        return False
    try:                                                        # disque qui ignore les majuscules (Mac)
        return os.path.samefile(a, b)
    except OSError:
        return False


def walk(root, recursive: bool = True, skip=lambda d: False):
    """(chemin, entrée) de chaque fichier, sous-dossiers compris. Les dossiers cachés et illisibles sont passés."""
    todo = [str(root)]
    while todo:
        d = todo.pop()
        subs = []
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_dir():
                            if recursive and not e.name.startswith(".") and not skip(e.path):
                                subs.append(e.path)
                        elif e.is_file():
                            yield e.path, e
                    except OSError:
                        continue
        except OSError:
            if d == str(root):
                raise
        todo += subs


def moved(old_root: str, new_root: str, p) -> str:
    """Le même fichier quand son dossier a changé de place ou de lettre."""
    p = str(p)
    if os.path.normcase(p) == os.path.normcase(old_root):
        return new_root
    base = old_root if old_root.endswith(("\\", "/")) else old_root + os.sep
    return os.path.join(new_root, p[len(base):]) if os.path.normcase(p).startswith(os.path.normcase(base)) else p


def drives() -> set[str] | None:
    """Lettres des disques branchés (Windows), sans réveiller aucun disque."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        if not _quiet:                                                     # (lecteur de cartes vide : pas de fenêtre « insérez un disque »)
            ctypes.windll.kernel32.SetErrorMode(1)
            _quiet.append(1)
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        return {chr(65 + i) for i in range(26) if mask >> i & 1}
    except Exception:                                                      # noqa: BLE001
        return None


def drive(p) -> str:
    """« M: » (ou "" ailleurs que sous Windows)."""
    d = os.path.splitdrive(str(p))[0]
    return d.upper() if len(d) == 2 else ""
