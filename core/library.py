"""Bibliothèque de destination : base SQLite, journal (pour annuler), playlists, export CSV."""
from __future__ import annotations

import csv
import json
import os
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import samesound
from .config import ARCHIVES_DIR, ASIDE, DUPLICATES_DIR, META_DIR, OTHER_ARTISTS, PLAYLISTS_DIR
from .model import Track
from .organizer import dup_key, main_artist
from .textutil import safe_component

COLUMNS = ["path", "title", "artist", "albumartist", "album", "genre", "genre_raw", "year",
           "tracknumber", "discnumber", "bpm", "key", "camelot", "duration", "bitrate",
           "lossless", "isrc", "label", "quality", "dupkey", "source_path", "sources", "added_at",
           # v2 : attributs rekordbox
           "energy", "color", "rating", "comment", "remixer", "mix", "composer", "grouping",
           "samplerate", "rb_extra",
           # v5 : repères automatiques (intro, break, drop, outro)
           "cues",
           # v6 : artiste principal, vraie qualité, volume, étiquettes
           "main_artist", "qinfo", "loudness", "labels", "cover", "sound",
           # v6.1 : portrait du son (style reconnu à l'oreille)
           "ear",
           # v6.2 : pourquoi le morceau est à vérifier, dossier choisi à la main
           "doubt", "folder",
           # v6.2 : passages chantés, ambiance
           "voice", "mood",
           # v7.1 : tonalité entendue, grosse caisse ronde ou saturée
           "key_heard", "kick",
           # v7.1 : dossier des pistes séparées
           "stems",
           # v8.1 : portrait de la grosse caisse
           "thud",
           # v8.2 : mesure « en club »
           "club"]

CSV_HEADERS = {
    "path": "Fichier", "title": "Titre", "artist": "Artiste", "main_artist": "Artiste principal",
    "albumartist": "Artiste album",
    "album": "Album", "genre": "Style", "genre_raw": "Style d'origine", "year": "Année",
    "tracknumber": "Piste", "discnumber": "Disque", "bpm": "BPM", "key": "Tonalité",
    "camelot": "Camelot", "energy": "Énergie", "color": "Couleur", "rating": "Note",
    "mood": "Ambiance", "voice": "Voix", "kick": "Kick",
    "labels": "Étiquettes", "comment": "Commentaire", "remixer": "Remixeur", "mix": "Mix",
    "duration": "Durée (s)", "bitrate": "Débit (kbit/s)",
    "lossless": "Sans perte", "isrc": "ISRC", "label": "Label", "sources": "Sources",
    "source_path": "Fichier d'origine", "added_at": "Ajouté le",
}


def _main(t: Track) -> str:
    """Artiste principal, avec l'écriture de son dossier s'il en a un."""
    folder = getattr(t, "_artist_folder", "")
    return folder if folder and folder != OTHER_ARTISTS else main_artist(t)


class Away(OSError):
    """Le dossier de la bibliothèque n'est pas là (disque débranché, dossier déplacé ou renommé)."""

    def __str__(self) -> str:
        return f"Ta bibliothèque n'est pas accessible : {self.args[0]}"


_ROWS: dict[str, tuple] = {}                      # dernière lecture de chaque base, tant qu'elle n'a pas changé


class Library:
    def __init__(self, root: Path):
        self.root = Path(root)
        if not self.root.is_dir():                # (surtout ne pas en refaire une vide à la place)
            raise Away(str(root))
        self.meta = self.root / META_DIR
        self.meta.mkdir(exist_ok=True)
        if os.name == "nt":                       # dossier caché sous Windows
            try:
                import ctypes
                ctypes.windll.kernel32.SetFileAttributesW(str(self.meta), 0x02)
            except Exception:
                pass
        self.db_path = self.meta / "library.db"
        self._batch = None                        # connexion gardée ouverte pendant un rangement
        self._pending, self._last = 0, 0.0
        with self._db() as c:
            c.execute(f"CREATE TABLE IF NOT EXISTS tracks ({', '.join(COLUMNS)}, PRIMARY KEY(path))")
            c.execute("CREATE TABLE IF NOT EXISTS sources (path TEXT PRIMARY KEY, size INT, mtime REAL, dest TEXT)")
            have = {r[1] for r in c.execute("PRAGMA table_info(tracks)")}
            for col in COLUMNS:                     # bibliothèque créée par une version précédente
                if col not in have:
                    c.execute(f"ALTER TABLE tracks ADD COLUMN {col}")
            c.execute("CREATE INDEX IF NOT EXISTS idx_dup ON tracks(dupkey)")

    @contextmanager
    def _db(self):
        """Connexion ouverte le temps d'un bloc, validée puis fermée (ou, pendant un rangement,
        une seule connexion validée par paquets : bien plus rapide sur Windows)."""
        if self._batch is not None:
            yield self._batch
            self._pending += 1
            if self._pending >= 40 or time.monotonic() - self._last > 0.4:       # de gros fichiers à copier : on ne garde pas
                self._batch.commit()                                             # la base bloquée pour les autres pendant ce temps
                self._pending, self._last = 0, time.monotonic()
            return
        c = sqlite3.connect(str(self.db_path), timeout=30)
        try:
            c.execute("PRAGMA synchronous=NORMAL")
            with c:
                yield c
        finally:
            c.close()

    def begin_batch(self) -> None:
        if self._batch is None:
            c = sqlite3.connect(str(self.db_path), timeout=30)
            c.execute("PRAGMA synchronous=NORMAL")
            self._batch, self._pending = c, 0

    def end_batch(self) -> None:
        c, self._batch = self._batch, None
        if c is not None:
            try:
                c.commit()
            finally:
                c.close()

    @contextmanager
    def batch(self):
        """Regroupe les écritures (rangement de nombreux morceaux)."""
        if self._batch is not None:
            yield self
            return
        c = sqlite3.connect(str(self.db_path), timeout=30)
        c.execute("PRAGMA synchronous=NORMAL")
        self._batch, self._pending = c, 0
        try:
            yield self
            c.commit()
        except BaseException:
            c.commit()                            # ce qui est fait sur le disque reste noté
            raise
        finally:
            self._batch = None
            c.close()

    def rel(self, p: Path) -> str:
        a, r = str(p), str(self.root)
        if ".." not in a and os.path.normcase(a).startswith(os.path.normcase(r) + os.sep):
            return a[len(r) + 1:].replace("\\", "/")     # (sans déranger le disque)
        try:
            return Path(p).resolve().relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return str(p)

    # ----------------------------------------------------------------------------------
    def row(self, p: Path) -> dict | None:
        """La ligne d'un morceau rangé, telle quelle."""
        with self._db() as c:
            cur = c.execute("SELECT * FROM tracks WHERE path=?", (self.rel(p),))
            r = cur.fetchone()
            return dict(zip([d[0] for d in cur.description], r)) if r else None

    def upsert(self, t: Track, dest: Path, source: Path | None = None, was: dict | None = None) -> None:
        """`was` : ancienne ligne d'un morceau déjà rangé (sa date d'ajout et son origine ne changent pas)."""
        row = {
            "path": self.rel(dest), "title": t.title, "artist": t.artist,
            "albumartist": t.albumartist, "album": t.album, "genre": t.genre,
            "genre_raw": t.genre_raw, "year": t.year, "tracknumber": t.tracknumber,
            "discnumber": t.discnumber, "bpm": round(t.bpm) if t.bpm else None, "key": t.key,
            "camelot": t.camelot, "duration": round(t.duration, 1), "bitrate": t.bitrate,
            "lossless": int(t.lossless), "isrc": t.isrc, "label": t.label, "quality": t.quality,
            "dupkey": dup_key(t), "source_path": str(source or t.path),
            "sources": ", ".join(t.sources), "added_at": time.strftime("%Y-%m-%d %H:%M"),
            "energy": t.energy or None, "color": t.color, "rating": t.rating or None,
            "comment": t.comment, "remixer": t.remixer, "mix": t.mix, "composer": t.composer,
            "grouping": t.grouping, "samplerate": t.sample_rate,
            "rb_extra": json.dumps(t.rb, ensure_ascii=False) if t.rb else "",
            "cues": json.dumps(t.cues) if t.cues else "",
            "main_artist": _main(t),
            "qinfo": json.dumps(t.quality_info, ensure_ascii=False) if t.quality_info else "",
            "loudness": t.loudness or None, "labels": "; ".join(t.labels), "cover": int(bool(t.has_cover)),
            "sound": t.sound, "ear": t.ear, "doubt": t.doubt, "folder": t.folder,
            "voice": t.voice, "mood": t.mood, "key_heard": t.key_heard, "kick": t.kick or None, "stems": t.stems, "thud": t.thud, "club": t.club,
        }
        if was:
            row.update({k: was[k] for k in ("added_at", "source_path") if was.get(k)})
        with self._db() as c:
            c.execute(f"INSERT OR REPLACE INTO tracks ({', '.join(COLUMNS)}) VALUES "
                      f"({', '.join('?' * len(COLUMNS))})", [row[k] for k in COLUMNS])
            if source:
                try:
                    st = Path(source).stat() if Path(source).exists() else None
                except OSError:
                    st = None
                c.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?)",
                          (str(source), st.st_size if st else t.size, st.st_mtime if st else t.mtime,
                           row["path"]))

    def set_cues(self, p: Path, cues: list) -> bool:
        """Enregistre les repères d'un morceau rangé (modifiés à la main ou recalculés)."""
        with self._db() as c:
            cur = c.execute("UPDATE tracks SET cues=? WHERE path=?",
                            (json.dumps(cues) if cues else "", self.rel(p)))
            return cur.rowcount > 0

    def update(self, p: Path, **values) -> bool:
        """Change quelques colonnes d'un morceau rangé (étoiles, étiquettes, qualité…)."""
        cols = [k for k in values if k in COLUMNS and k != "path"]
        if not cols:
            return False
        with self._db() as c:
            cur = c.execute(f"UPDATE tracks SET {', '.join(k + '=?' for k in cols)} WHERE path=?",
                            [values[k] for k in cols] + [self.rel(p)])
            return cur.rowcount > 0

    def move_entry(self, old: Path, new: Path) -> None:
        if self.rel(old) == self.rel(new):
            return                                        # (sinon sa propre ligne serait prise pour une ancienne, et effacée)
        with self._db() as c:
            c.execute("DELETE FROM tracks WHERE path=?", (self.rel(new),))       # (ancienne ligne périmée)
            c.execute("UPDATE tracks SET path=? WHERE path=?", (self.rel(new), self.rel(old)))
            c.execute("UPDATE sources SET dest=? WHERE dest=?", (self.rel(new), self.rel(old)))

    def remove(self, p: Path) -> None:
        with self._db() as c:
            c.execute("DELETE FROM tracks WHERE path=?", (self.rel(p),))
            c.execute("DELETE FROM sources WHERE dest=?", (self.rel(p),))

    def _state(self) -> tuple | None:
        """Change à chaque écriture dans la base (compteur tenu par SQLite au début du fichier)."""
        try:
            with open(self.db_path, "rb") as f:
                head = f.read(100)
            st = os.stat(self.db_path)
            return head[24:28], st.st_size, st.st_mtime_ns
        except OSError:
            return None

    def all(self) -> list[dict]:
        k, now = str(self.db_path), self._state() if self._batch is None else None
        hit = _ROWS.get(k)
        if now and hit and hit[0] == now:
            return [dict(r) for r in hit[1]]
        with self._db() as c:
            cur = c.execute("SELECT * FROM tracks ORDER BY genre, albumartist, album, discnumber, tracknumber, title")
            names = [d[0] for d in cur.description]
            rows = [dict(zip(names, r)) for r in cur]
        if now and now == self._state():                   # (personne n'a écrit pendant la lecture)
            _ROWS[k] = (now, rows)
            return [dict(r) for r in rows]
        return rows

    def backup(self, to: Path) -> None:
        """Copie de la base (pour la consulter quand son disque est débranché)."""
        copy_db(self.db_path, to)

    def tracks(self, start_uid: int = -1) -> list[Track]:
        """Les morceaux rangés, sous forme de Track (pour l'écoute, les sets, les stats…)."""
        return tracks_of(self.all(), self.root, start_uid)

    def existing_for_duplicates(self) -> list[dict]:
        return [r for r in self.all() if not r["path"].startswith(ASIDE)]

    def seen_source(self, p: Path) -> bool:
        try:
            st = p.stat()
        except OSError:
            return True
        with self._db() as c:
            row = c.execute("SELECT size, mtime FROM sources WHERE path=?", (str(p),)).fetchone()
        return bool(row and row[0] == st.st_size and abs(row[1] - st.st_mtime) < 1)

    def mark_source(self, p: Path, dest: str = "") -> None:
        try:
            st = p.stat()
        except OSError:
            return
        with self._db() as c:
            c.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?)",
                      (str(p), st.st_size, st.st_mtime, dest))

    def prune(self) -> int:
        """Retire de la base les fichiers qui n'existent plus."""
        there = sizes_in(self.root, {r["path"].rpartition("/")[0] for r in self.all()})
        gone = [r["path"] for r in self.all() if os.path.normcase(r["path"].replace("/", os.sep)) not in there]
        gone = [g for g in gone if not (self.root / g).exists()]          # (nom écrit autrement ? on vérifie avant d'oublier)
        if not gone:
            return 0
        if not self.root.is_dir():
            raise Away(str(self.root))
        with self._db() as c:
            c.executemany("DELETE FROM tracks WHERE path=?", [(g,) for g in gone])
        return len(gone)

    def smart_playlists(self) -> int:
        """Met à jour les playlists intelligentes (.m3u8)."""
        from . import smart
        return smart.write_files(self.root, self.all())

    # ----------------------------------------------------------------------------------
    def export_csv(self, out: Path, lang: str = "fr") -> int:
        from . import voix
        from .langue import say
        rows = [{**r, "voice": voix.of_row(r)} for r in self.all()]
        cols = [k for k in CSV_HEADERS]
        # « ; » + UTF-8 avec BOM : s'ouvre directement et proprement dans Excel (FR/BE)
        with open(out, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow([say(CSV_HEADERS[k], lang) for k in cols])
            yes, no = say("Oui", lang), say("Non", lang)
            for r in rows:
                w.writerow([(yes if r[k] else no) if k == "lossless" else
                            ("" if r[k] in (None, 0) and k in ("tracknumber", "discnumber", "bpm",
                                                                "energy", "rating")
                             else "" if r[k] is None else r[k]) for k in cols])
        return len(rows)

    def make_playlists(self) -> int:
        """Une playlist .m3u8 par genre et par tonalité Camelot (mix harmonique)."""
        pdir = self.root / PLAYLISTS_DIR
        pdir.mkdir(exist_ok=True)
        for old in pdir.glob("*.m3u8"):
            if old.name.startswith(("Genre - ", "Camelot - ")):
                old.unlink()
        groups: dict[str, list[dict]] = {}
        rows = self.all()
        there = sizes_in(self.root, {r["path"].rpartition("/")[0] for r in rows})
        for r in rows:
            if r["path"].startswith(ASIDE) or os.path.normcase(r["path"].replace("/", os.sep)) not in there:
                continue
            if r["genre"]:
                groups.setdefault(f"Genre - {r['genre']}", []).append(r)
            if r["camelot"]:
                num = int(r["camelot"][:-1])
                groups.setdefault(f"Camelot - {num:02d}{r['camelot'][-1]} ({r['key']})", []).append(r)
        for name, items in groups.items():
            if name.startswith("Camelot"):
                items.sort(key=lambda r: (r["bpm"] or 0, r["artist"] or ""))
            lines = ["#EXTM3U"]
            for r in items:
                lines.append(f"#EXTINF:{int(r['duration'] or 0)},{r['artist']} - {r['title']}")
                lines.append(os.path.relpath(self.root / r["path"], pdir))
            (pdir / (safe_component(name) + ".m3u8")).write_text("\n".join(lines) + "\n", encoding="utf-8")
        return len(groups)


def sizes_in(root: Path, dirs: set[str]) -> dict[str, int]:
    """Fichiers présents dans ces sous-dossiers, avec leur taille. Un dossier = une seule question au disque."""
    out: dict[str, int] = {}
    for d in dirs:
        base = d.replace("/", os.sep)
        try:
            with os.scandir(os.path.join(root, base) if base else root) as it:
                for e in it:
                    try:
                        out[os.path.normcase(os.path.join(base, e.name))] = e.stat().st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return out


def tracks_of(rows: list[dict], root: Path, start_uid: int = -1, check: bool = True) -> list[Track]:
    """Lignes de la base -> morceaux. `check=False` : le disque n'est pas là, on montre ce qu'on sait."""
    rows = [r for r in rows if not r["path"].startswith(ASIDE)]
    there = sizes_in(root, {r["path"].rpartition("/")[0] for r in rows}) if check else {}
    out = []
    for r in rows:
        size = there.get(os.path.normcase(r["path"].replace("/", os.sep)), -1) if check else 0
        if size < 0 and not (Path(root) / r["path"]).exists():
            continue
        t = track_from_row(r, root, start_uid - len(out), size)
        t._added = str(r.get("added_at") or "")                           # type: ignore[attr-defined]
        out.append(t)
    return out


def copy_db(src: Path, to: Path) -> None:
    """Copie sûre d'une base SQLite, même ouverte : écrite à côté puis mise en place d'un coup."""
    to = Path(to)
    to.parent.mkdir(parents=True, exist_ok=True)
    tmp = to.with_name(f"{to.stem}-{os.getpid()}-{threading.get_ident()}.tmp")
    a = sqlite3.connect(str(src), timeout=10)
    try:
        b = sqlite3.connect(str(tmp))
        try:
            a.backup(b)
        finally:
            b.close()
    finally:
        a.close()
    os.replace(tmp, to)


def rows_of(db: Path) -> list[dict]:
    """Lignes d'une copie de la base."""
    c = sqlite3.connect(str(db), timeout=10)
    try:
        cur = c.execute("SELECT * FROM tracks ORDER BY genre, albumartist, album, discnumber, tracknumber, title")
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur]
    finally:
        c.close()


def track_from_row(r: dict, root: Path, uid: int = 0, size: int = -1) -> Track:
    def num(k, cast=float):
        try:
            return cast(r.get(k) or 0)
        except (TypeError, ValueError):
            return cast(0)
    p = Path(root) / r["path"]
    t = Track(path=p, uid=uid, title=r.get("title") or "", artist=r.get("artist") or "",
              albumartist=r.get("albumartist") or "", album=r.get("album") or "",
              genre=r.get("genre") or "", genre_raw=r.get("genre_raw") or "",
              year=str(r.get("year") or ""), tracknumber=num("tracknumber", int),
              bpm=num("bpm"), key=r.get("key") or "", duration=num("duration"),
              bitrate=num("bitrate", int), lossless=bool(r.get("lossless")), isrc=r.get("isrc") or "",
              label=r.get("label") or "", energy=num("energy", int), color=r.get("color") or "",
              rating=num("rating", int), comment=r.get("comment") or "", remixer=r.get("remixer") or "",
              mix=r.get("mix") or "", sample_rate=num("samplerate", int))
    t.main_artist = r.get("main_artist") or ""
    t.loudness = num("loudness")
    t.labels = [x.strip() for x in str(r.get("labels") or "").split(";") if x.strip()]
    try:
        t.quality_info = json.loads(r.get("qinfo") or "{}") or {}
    except (ValueError, TypeError):
        t.quality_info = {}
    if size >= 0:
        t.size = size
    else:
        try:
            t.size = p.stat().st_size
        except OSError:
            pass
    t.sound = r.get("sound") or ""
    t.ear = r.get("ear") or ""
    t.doubt, t.folder = r.get("doubt") or "", r.get("folder") or ""
    t.voice, t.mood = r.get("voice") or "", r.get("mood") or ""
    t.key_heard, t.kick, t.stems, t.thud = r.get("key_heard") or "", num("kick", int), r.get("stems") or "", r.get("thud") or ""
    t.club = r.get("club") or ""
    t.has_cover = r.get("cover") != 0      # (inconnu dans les bibliothèques d'avant la v6 : oui)
    t.status = "Rangé"
    t.dest = p
    t.sources = [s for s in (r.get("sources") or "").split(", ") if s]
    try:
        t.cues = json.loads(r.get("cues") or "[]") or []
    except ValueError:
        t.cues = []
    try:
        t.rb = json.loads(r.get("rb_extra") or "{}") or {}
    except ValueError:
        t.rb = {}
    t._from_library = True                                     # type: ignore[attr-defined]
    t._origin = r.get("source_path") or ""                     # type: ignore[attr-defined]
    return t


def row_quality(r: dict) -> float:
    """Vraie qualité d'une ligne de la base (un faux 320 vaut moins qu'un vrai 256)."""
    from .quality import score
    try:
        q = json.loads(r.get("qinfo") or "{}") or {}
    except (ValueError, TypeError):
        q = {}
    return score(q, float(r.get("quality") or 0))


def duplicate_groups(lib: "Library") -> list[list[dict]]:
    """Doublons déjà présents dans la bibliothèque rangée (même artiste, même titre, même
    version, durée proche). Dans chaque groupe, le premier est le meilleur (qualité)."""
    groups: dict[str, list[dict]] = {}
    for r in lib.all():
        if r["path"].startswith(ASIDE) or not r.get("dupkey") or \
                r["dupkey"].strip("|") == "" or not (lib.root / r["path"]).exists():
            continue
        groups.setdefault(r["dupkey"], []).append(r)
    out = []
    for rows in groups.values():
        if len(rows) < 2:
            continue
        rows.sort(key=lambda r: float(r.get("duration") or 0))
        cluster = [rows[0]]
        for r in rows[1:]:                         # même titre mais 3 min vs 7 min : pas un doublon
            if abs(float(r.get("duration") or 0) - float(cluster[-1].get("duration") or 0)) <= 4:
                cluster.append(r)
            else:
                if len(cluster) > 1:
                    out.append(cluster)
                cluster = [r]
        if len(cluster) > 1:
            out.append(cluster)
    # le même son sous un autre nom
    done = {r["path"] for g in out for r in g}
    rest = [r for r in lib.all() if r.get("sound") and not r["path"].startswith(ASIDE) and (lib.root / r["path"]).exists()]
    for g in samesound.clusters([(r["sound"], r) for r in rest]):
        if not all(r["path"] in done for r in g):
            old = next((o for o in out if {r["path"] for r in o} & {r["path"] for r in g}), None)
            if old is None:
                out.append([dict(r, same_sound=True) for r in g])
            else:
                old += [dict(r, same_sound=True) for r in g if r["path"] not in {x["path"] for x in old}]
    for g in out:
        g.sort(key=lambda r: (-row_quality(r), -float(r.get("duration") or 0), len(r["path"]), r["path"]))
    out.sort(key=lambda g: ((g[0].get("artist") or "").lower(), (g[0].get("title") or "").lower()))
    return out


def isolate_duplicates(root: Path, paths: list[str], log=print) -> int:
    """Déplace les fichiers donnés (chemins relatifs) dans _Doublons ; annulable."""
    n = put_aside(root, paths, DUPLICATES_DIR, "doublons", log)
    log(f"{n} doublon(s) déplacé(s) dans {DUPLICATES_DIR} (annulable dans « Historique »).")
    return n


def archive(root: Path, paths: list[str], log=print) -> int:
    """Déplace les fichiers donnés dans _Archives : gardés, mais plus dans la bibliothèque ; annulable."""
    n = put_aside(root, paths, ARCHIVES_DIR, "archiver", log)
    log(f"{n} morceau(x) mis dans {ARCHIVES_DIR} (annulable dans « Historique »).")
    return n


def put_aside(root: Path, paths: list[str], folder: str, kind: str, log=print) -> int:
    root = Path(root)
    lib = Library(root)
    journal = Journal(lib, kind=kind)
    n = 0
    for rel in paths:
        src = root / rel
        if not src.exists():
            continue
        dst = root / folder / rel
        k = 2
        while dst.exists():
            dst = dst.with_name(f"{Path(rel).stem} ({k}){src.suffix}")
            k += 1
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
        except OSError as e:
            log(f"Impossible de déplacer {rel} : {e}")
            continue
        journal.record("move", src, dst)
        lib.move_entry(src, dst)
        n += 1
        d = src.parent
        while d != root and root in d.parents:      # dossier devenu vide
            try:
                d.rmdir()
            except OSError:
                break
            d = d.parent
    return n


# ======================================================================================
class Journal:
    """Garde la trace de chaque opération sur les fichiers pour pouvoir annuler un tri.
    Le journal est aussi inscrit dans l'historique des actions dès sa première opération."""

    def __init__(self, library: Library, kind: str = "ranger", label: str = ""):
        self.lib = library
        self.kind = kind
        self.label = label
        stamp = time.strftime('%Y%m%d-%H%M%S')
        self.path = library.meta / f"journal-{stamp}.jsonl"
        i = 2
        while self.path.exists() or self.path.with_suffix(".annule").exists():
            self.path = library.meta / f"journal-{stamp}-{i}.jsonl"
            i += 1
        self.count = 0

    def record(self, op: str, src: Path | None, dst: Path, **more) -> None:
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"op": op, "src": str(src) if src else None, "dst": str(dst), **more},
                               ensure_ascii=False) + "\n")
        if self.count == 0:
            try:
                from . import history
                history.register_journal(self.kind, self.lib.root, self.path, self.label)
            except Exception:
                pass
        self.count += 1


def last_journal(root: Path) -> Path | None:
    meta = Path(root) / META_DIR
    js = sorted(meta.glob("journal-*.jsonl")) if meta.exists() else []
    return js[-1] if js else None


def undo_last(root: Path, log=print) -> int:
    """Annule le dernier tri : remet les fichiers déplacés à leur place, supprime les copies."""
    root = Path(root)
    jpath = last_journal(root)
    if not jpath:
        log("Aucun tri à annuler.")
        return 0
    n = undo_journal(root, jpath, log)
    try:
        from . import history
        for e in history.entries():
            if e.get("journal") and Path(e["journal"]) == jpath:
                meta = history.hist_dir() / f"{e['id']}.json"
                data = json.loads(meta.read_text(encoding="utf-8"))
                data["undone"] = True
                meta.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    return n


def undo_journal(root: Path, jpath: Path, log=print) -> int:
    """Défait les opérations d'un journal (de la dernière à la première)."""
    root = Path(root)
    jpath = Path(jpath)
    lib = Library(root)                                                   # (disque débranché : on le dit, sans rien toucher)
    if not jpath.exists():
        log("Cette action a déjà été annulée.")
        return 0
    ops = [json.loads(line) for line in jpath.read_text(encoding="utf-8").splitlines() if line.strip()]
    n = 0
    touched_dirs = set()
    for op in reversed(ops):
        dst = Path(op["dst"])
        src = Path(op["src"]) if op.get("src") else None
        try:
            if op["op"] == "move" and src:
                if dst.exists() and not src.exists():
                    src.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(dst), str(src))
                    n += 1
                    if Path(src).resolve().is_relative_to(root.resolve()):
                        lib.move_entry(dst, src)
                    else:
                        lib.remove(dst)
            elif op["op"] == "copy" and dst.exists() and not src.exists():
                log(f"Gardé : {dst.name} (l'original n'est plus là, c'est ton seul exemplaire)")
            elif op["op"] in ("copy", "create") and dst.exists():
                dst.unlink()
                lib.remove(dst)
                n += 1
            elif op["op"] == "infos" and dst.exists():                    # anciennes infos, ancienne pochette
                from . import tags
                old = op.get("cover")
                tags.restore(dst, op.get("tags") or "", None if old is None else Path(old).read_bytes() if old else b"")
                lib.update(dst, **(op.get("row") or {}))
                n += not op.get("moved")
            touched_dirs.add(dst.parent)
        except (OSError, ValueError) as e:
            log(f"Impossible d'annuler {dst.name} : {e}")
    # Supprime les dossiers devenus vides
    for d in sorted(touched_dirs, key=lambda p: -len(p.parts)):
        p = d
        while p != root and root in p.parents:
            try:
                p.rmdir()
            except OSError:
                break
            p = p.parent
    with lib._db() as c:
        for op in ops:
            if op.get("src"):
                c.execute("DELETE FROM sources WHERE path=?", (op["src"],))
    jpath.rename(jpath.with_suffix(".annule"))
    if (root / PLAYLISTS_DIR).exists():
        try:
            lib.make_playlists()
        except OSError:
            pass
    log(f"Annulation terminée : {n} opération(s) défaite(s).")
    return n
