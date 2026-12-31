"""Sauvegarde de ta bibliothèque sur un autre disque. Seul ce qui a changé est copié ; chaque copie est relue et comparée à
l'original avant de prendre son nom ; un fichier effacé ou remplacé chez toi reste 30 jours dans « Anciens ». Un disque
débranché au milieu ne casse rien : la fois suivante reprend où ça s'était arrêté."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import time
import uuid
from dataclasses import asdict
from pathlib import Path

from . import files
from .config import META_DIR, STEMS_DIR, Settings, data_dir
from .library import copy_db

FOLDER = "MusicSorter - Sauvegarde"
MUSIC, OLD, PREFS = "Musique", "Anciens", "Réglages"
MARK = "sauvegarde.json"
KEEP_DAYS = 30
CHUNK = 1 << 20
SPARE = 300_000_000                      # place laissée libre sur le disque
SKIP = {"thumbs.db", "desktop.ini", ".ds_store"}
MINE = ("marques.json", "playlists.json", "regles.json", "corrections.json", "ecoutes.json", "listes.json", "interface.json", "versions-longues.json")


class Stopped(Exception):
    pass


class CannotSave(Exception):
    """Message à montrer tel quel."""


def _long(p) -> str:
    """Chemin sans la limite des 260 caractères de Windows."""
    s = str(p)
    if os.name != "nt" or s.startswith("\\\\?\\"):
        return s
    s = os.path.abspath(s)
    return "\\\\?\\UNC\\" + s[2:] if s.startswith("\\\\") else "\\\\?\\" + s


def home(dest: str | Path) -> Path:
    """Le dossier de la sauvegarde, à l'endroit choisi."""
    d = Path(dest)
    return d if d.name == FOLDER else d / FOLDER


def read_mark(base: Path) -> dict:
    try:
        d = json.loads((base / MARK).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_mark(base: Path, **more) -> dict:
    d = {**read_mark(base), **more}
    d.setdefault("id", uuid.uuid4().hex)
    tmp = base / (MARK + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, base / MARK)
    return d


def locate(dest: str, id: str = "") -> Path | None:                                    # noqa: A002
    """La sauvegarde, même si son disque a changé de lettre."""
    if not dest:
        return None
    if files.reach(dest, 3) and (not id or not (home(dest) / MARK).exists() or read_mark(home(dest)).get("id") == id):
        return home(dest)
    letters, tail = files.drives(), os.path.splitdrive(str(dest))[1]
    if id and letters and tail:
        for x in sorted(letters):
            d = f"{x}:{tail}"
            if d.lower() != str(dest).lower() and files.reach(d, 1.5) and read_mark(home(d)).get("id") == id:
                return home(d)
    return None


# ======================================================================================
class Sheet:
    """Ce que contient la sauvegarde : chemin, taille, date, empreinte."""

    def __init__(self, base: Path):
        self.c = sqlite3.connect(str(base / "contenu.db"), timeout=20, check_same_thread=False)
        self.c.execute("CREATE TABLE IF NOT EXISTS f (path TEXT PRIMARY KEY, size INT, mtime REAL, sum TEXT, t REAL)")
        self.t = time.monotonic()

    def all(self) -> dict[str, tuple]:
        return {p: (int(s), float(m), h) for p, s, m, h in self.c.execute("SELECT path, size, mtime, sum FROM f")}

    def put(self, path: str, size: int, mtime: float, sum_: str) -> None:
        self.c.execute("INSERT OR REPLACE INTO f VALUES (?,?,?,?,?)", (path, size, mtime, sum_, time.time()))
        if time.monotonic() - self.t > 2:
            self.save()

    def drop(self, path: str) -> None:
        self.c.execute("DELETE FROM f WHERE path=?", (path,))

    def move(self, a: str, b: str) -> None:
        self.c.execute("UPDATE OR REPLACE f SET path=? WHERE path=?", (b, a))

    def save(self) -> None:
        self.c.commit()
        self.t = time.monotonic()

    def close(self) -> None:
        try:
            self.c.commit()
        finally:
            self.c.close()


def scan(root: Path, stems: bool = True, stop=lambda: False) -> dict[str, tuple[int, float]]:
    """Tous les fichiers d'un dossier : chemin -> (taille, date)."""
    out: dict[str, tuple[int, float]] = {}
    todo = [""]
    while todo:
        if stop():
            raise Stopped
        rel = todo.pop()
        with os.scandir(_long(root / rel) if rel else _long(root)) as it:
            for e in it:
                name = e.name
                p = f"{rel}/{name}" if rel else name
                if e.is_dir(follow_symlinks=False):
                    if not rel and (name == META_DIR or name == STEMS_DIR and not stems):
                        continue
                    todo.append(p)
                elif e.is_file(follow_symlinks=False) and not name.startswith(files.TEMP) and name.lower() not in SKIP:
                    st = e.stat(follow_symlinks=False)
                    out[p] = (st.st_size, st.st_mtime)
    return out


def digest(p, stop=lambda: False, step=lambda n: None) -> str:
    h = hashlib.blake2b(digest_size=20)
    with open(_long(p), "rb", buffering=0) as f:
        while chunk := f.read(CHUNK):
            if stop():
                raise Stopped
            h.update(chunk)
            step(len(chunk))
    return h.hexdigest()


def copy(src: Path, dst: Path, stop=lambda: False, step=lambda n: None, before=lambda: None) -> str:
    """Copie, relit la copie, compare, puis donne son nom au fichier. Rend l'empreinte. `before` : juste avant de remplacer l'ancienne."""
    os.makedirs(_long(dst.parent), exist_ok=True)
    tmp = files.temp_of(dst)
    h = hashlib.blake2b(digest_size=20)
    try:
        with open(_long(src), "rb", buffering=0) as a, open(_long(tmp), "wb") as b:
            while chunk := a.read(CHUNK):
                if stop():
                    raise Stopped
                h.update(chunk)
                b.write(chunk)
                step(len(chunk))
            b.flush()
            os.fsync(b.fileno())
        if digest(tmp, stop) != h.hexdigest():
            raise OSError("la copie relue ne correspond pas à l'original")
        shutil.copystat(_long(src), _long(tmp))
        before()
        os.replace(_long(tmp), _long(dst))
    except BaseException:
        files.drop(_long(tmp))
        raise
    return h.hexdigest()


def same_time(a: float, b: float) -> bool:
    return abs(a - b) <= 2.1                                                       # (une clé en exFAT arrondit à deux secondes)


def plan(there: dict, known: dict, saved: dict) -> tuple[list[str], list[tuple[str, str]], list[str]]:
    """(à copier, [(ancien chemin, nouveau chemin)] simplement déplacés, disparus de chez toi)"""
    todo = [p for p, (s, m) in there.items() if p not in known or p not in saved or known[p][0] != s or saved[p][0] != s or not same_time(known[p][1], m)]
    gone = [p for p in known if p not in there]
    by: dict[tuple, list[str]] = {}
    for p in gone:
        if p in saved:
            by.setdefault((known[p][0], round(known[p][1]), os.path.splitext(p)[1].lower()), []).append(p)
    moves, rest = [], []
    for p in todo:
        s, m = there[p]
        c = [x for d in (0, -1, 1) for x in by.get((s, round(m) + d, os.path.splitext(p)[1].lower()), [])] if p not in known else []
        c = [x for x in c if os.path.basename(x) == os.path.basename(p)] or (c if len(c) == 1 else [])
        if c:
            moves.append((c[0], p))
            for v in by.values():
                if c[0] in v:
                    v.remove(c[0])
        else:
            rest.append(p)
    taken = {a for a, _b in moves}
    return rest, moves, [p for p in gone if p not in taken]


def _aside(base: Path, rel: str) -> None:
    """Range une ancienne version dans « Anciens/2026-12-31/… »."""
    src = base / MUSIC / rel
    dst = base / OLD / time.strftime("%Y-%m-%d") / rel
    os.makedirs(_long(dst.parent), exist_ok=True)
    os.replace(_long(src), _long(dst))


def purge(base: Path, days: int = KEEP_DAYS, need: int = 0) -> int:
    """Efface les anciennes versions de plus de `days` jours (et les plus vieilles d'abord si la place manque)."""
    n, now = 0, time.time()
    d = base / OLD
    try:
        dirs = sorted(x for x in os.listdir(d) if len(x) == 10 and x[4] == x[7] == "-")
    except OSError:
        return 0
    for x in dirs:
        try:
            age = (now - time.mktime(time.strptime(x, "%Y-%m-%d"))) / 86400
        except ValueError:
            continue
        if age > days or need and files.free(base) < need + SPARE and x != time.strftime("%Y-%m-%d"):
            shutil.rmtree(_long(d / x), ignore_errors=True)
            n += 1
    return n


def _tidy_dirs(root: Path) -> None:
    """Retire les dossiers devenus vides."""
    for d, _subs, _names in os.walk(_long(root), topdown=False):
        if d != _long(root):
            try:
                os.rmdir(d)
            except OSError:
                pass


def save_prefs(base: Path, root: Path) -> None:
    """Tes étoiles, playlists, règles, corrections et réglages (jamais tes clés)."""
    d = base / PREFS
    d.mkdir(exist_ok=True)
    s = asdict(Settings.load())
    for k in list(s):
        if any(x in k for x in ("key", "token", "secret", "spotify_id")) and isinstance(s[k], str) and k != "rb_key_notation":
            s[k] = ""
    (d / "settings.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    for n in MINE:
        try:
            shutil.copy2(data_dir() / n, d / n)
        except OSError:
            pass
    db = root / META_DIR / "library.db"
    if db.exists():
        copy_db(db, d / "library.db")


def run(root: Path, base: Path, progress=lambda done, total, name: None, stop=lambda: False, stems: bool = True, drop: bool | None = None) -> dict:
    """Met la sauvegarde à jour. `drop` : que faire si beaucoup de morceaux ont disparu d'un coup (None : ne pas y toucher et le dire)."""
    root, base = Path(root), Path(base)
    if not files.reach(root):
        raise CannotSave("Ta bibliothèque n'est pas accessible : son disque est débranché.")
    if files.inside(base, root) or files.inside(root, base):
        raise CannotSave("Choisis un dossier en dehors de ta bibliothèque.")
    base.mkdir(parents=True, exist_ok=True)
    (base / MUSIC).mkdir(exist_ok=True)
    mark = write_mark(base, root=str(root))
    there = scan(root, stems, stop)
    saved = scan(base / MUSIC, True, stop)
    sheet = Sheet(base)
    r = {"n": len(there), "copied": 0, "moved": 0, "aside": 0, "bytes": 0, "size": sum(s for s, _m in there.values()), "wrong": [], "held": 0, "id": mark["id"]}
    try:
        known = {p: v for p, v in sheet.all().items() if p in saved}
        todo, moves, gone = plan(there, known, saved)
        need = sum(there[p][0] for p in todo)
        free = files.free(base)
        if 0 <= free < need + SPARE:
            purge(base, KEEP_DAYS, need)
            free = files.free(base)
            if free < need + SPARE:
                raise CannotSave(f"Il manque de la place sur ce disque : il faut {_go(need + SPARE)}, il reste {_go(free)}.")
        for a, b in moves:                                                        # rangé ailleurs chez toi : juste déplacé dans la sauvegarde
            try:
                os.makedirs(_long((base / MUSIC / b).parent), exist_ok=True)
                os.replace(_long(base / MUSIC / a), _long(base / MUSIC / b))
                sheet.move(a, b)
                r["moved"] += 1
            except OSError:
                todo.append(b)
        many = len(gone) >= 40 and len(gone) > 0.25 * max(1, len(known))
        if many and drop is None:                                                 # la moitié de la bibliothèque a disparu ? on ne suit pas les yeux fermés
            r["held"] = len(gone)
        elif drop is not False:
            for p in gone:
                try:
                    _aside(base, p)
                    r["aside"] += 1
                except OSError:
                    continue
                sheet.drop(p)
        sheet.save()
        total, done = max(1, sum(there[p][0] for p in todo)), [0]
        for i, p in enumerate(sorted(todo)):
            if stop():
                raise Stopped
            at = done[0]

            def step(n: int, i=i, p=p) -> None:
                done[0] += n
                progress(done[0], total, f"{i + 1} sur {len(todo)} · {os.path.basename(p)}")
            src, dst = root / p, base / MUSIC / p
            try:
                st = os.stat(_long(src))
                h = copy(src, dst, stop, step, (lambda p=p: _aside(base, p)) if p in saved else lambda: None)
                sheet.put(p, st.st_size, st.st_mtime, h)
                r["copied"] += 1
                r["bytes"] += st.st_size
            except FileNotFoundError:                                             # rangé ailleurs à l'instant : ce sera pour la prochaine fois
                if not files.reach(base.parent, 3):
                    raise CannotSave("Le disque de sauvegarde a été débranché. Je reprendrai où j'en étais.") from None
            except OSError as e:
                if files.full(e):
                    raise CannotSave("Le disque de sauvegarde est plein.") from e
                if not files.reach(base, 3):
                    raise CannotSave("Le disque de sauvegarde a été débranché. Je reprendrai où j'en étais.") from e
                r["wrong"].append(p)
            done[0] = at + there[p][0]
        save_prefs(base, root)
        purge(base)
        _tidy_dirs(base / MUSIC)
    finally:
        sheet.close()
    write_mark(base, last=round(time.time()), n=r["n"], size=r["size"], wrong=len(r["wrong"]), held=r["held"])
    return r


def check(root: Path, base: Path, progress=lambda done, total, name: None, stop=lambda: False) -> dict:
    """Relit toute la sauvegarde. Une copie abîmée est refaite depuis ta bibliothèque, si l'original est encore bon."""
    base, sheet = Path(base), Sheet(Path(base))
    r = {"n": 0, "bad": 0, "fixed": 0, "lost": []}
    try:
        known = sheet.all()
        total, done = max(1, sum(v[0] for v in known.values())), [0]
        for p, (size, _m, h) in sorted(known.items()):
            r["n"] += 1

            def step(n: int, p=p) -> None:
                done[0] += n
                progress(done[0], total, os.path.basename(p))
            try:
                ok = digest(base / MUSIC / p, stop, step) == h
            except OSError:
                if not files.reach(base, 3):
                    raise CannotSave("Le disque de sauvegarde a été débranché.") from None
                ok = False
            if ok:
                continue
            r["bad"] += 1
            try:
                if digest(root / p, stop) == h:
                    copy(root / p, base / MUSIC / p, stop)
                    r["fixed"] += 1
                    continue
            except OSError:
                pass
            sheet.drop(p)                                                         # l'original a changé : la prochaine sauvegarde le recopiera
            r["lost"].append(p)
    finally:
        sheet.close()
    write_mark(base, checked=round(time.time()), bad=r["bad"] - r["fixed"])
    return r


def missing(root: Path, base: Path) -> list[str]:
    """Ce qui est dans la sauvegarde et plus dans ta bibliothèque."""
    sheet = Sheet(Path(base))
    try:
        known = sheet.all()
    finally:
        sheet.close()
    return sorted(p for p in known if not os.path.exists(_long(Path(root) / p)))


def restore(root: Path, base: Path, paths: list[str] | None = None, progress=lambda done, total, name: None, stop=lambda: False) -> dict:
    """Remet dans ta bibliothèque ce qui n'y est plus. Ne remplace jamais un fichier présent."""
    root, base = Path(root), Path(base)
    todo = missing(root, base) if paths is None else [p for p in paths if not os.path.exists(_long(root / p))]
    sheet = Sheet(base)
    try:
        known = sheet.all()
    finally:
        sheet.close()
    total, done, r = max(1, sum(known[p][0] for p in todo if p in known)), [0], {"n": 0, "wrong": []}
    if 0 <= files.free(root) < total + SPARE:
        raise CannotSave("Il manque de la place pour tout remettre.")
    root.mkdir(parents=True, exist_ok=True)
    for i, p in enumerate(todo):
        def step(n: int, i=i, p=p) -> None:
            done[0] += n
            progress(done[0], total, f"{i + 1} sur {len(todo)} · {os.path.basename(p)}")
        try:
            copy(base / MUSIC / p, root / p, stop, step)
            r["n"] += 1
        except OSError as e:
            if files.full(e):
                raise CannotSave("Le disque est plein.") from e
            r["wrong"].append(p)
    db, mine = base / PREFS / "library.db", root / META_DIR / "library.db"
    if db.exists() and not mine.exists():
        mine.parent.mkdir(exist_ok=True)
        copy_db(db, mine)
        r["db"] = True
    return r


def _go(n: float) -> str:
    return f"{max(0, n) / 1e9:.1f} Go".replace(".", ",") if n >= 1e9 else f"{max(0, n) / 1e6:.0f} Mo"
