"""Emporter sa musique : la convertir en lot, et l'envoyer dans d'autres logiciels DJ."""
from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from core import autres, calme, convertir, files, history, listes, media, serato, smart, structure, tags
from core.config import DOUBTS_DIR
from core.errlog import log_error
from core.library import Journal, Library
from core.pipeline import cue_options


class Emporter:
    # ==================================================================================
    # Convertir en lot
    # ==================================================================================
    def _heavy(self, genre: str = "", uids: list | None = None) -> list:
        ts = [t for t in self.many(uids) if t.uid < 0] if uids else self.lib
        return [t for t in ts if convertir.heavy(t) and (not genre or (t.genre or self.s.unknown_genre) == genre)]

    def api_convert_plan(self, folder: str = "", genre: str = "", uids: list | None = None, bitrate: int = 320) -> dict:
        """Combien de fichiers, combien de place avant et après. `folder` : un dossier au choix, hors de la bibliothèque."""
        if not folder:
            ts = self._heavy(genre, uids)
            styles: dict = {}
            for t in self._heavy():
                styles[t.genre or self.s.unknown_genre] = styles.get(t.genre or self.s.unknown_genre, 0) + 1
            return {**convertir.weigh(ts, bitrate), "styles": sorted(styles.items(), key=lambda x: -x[1])}
        from .studio import UserError
        if not Path(folder).is_dir():
            raise UserError("Ce dossier n'existe plus.")
        found = convertir.in_folder(Path(folder))
        now = sum(convertir.size_of(p) for p in found)
        ratio, seen = 0.0, 0
        for p in found[::max(1, len(found) // 40)]:                        # (un échantillon suffit pour estimer la place)
            try:
                d, n = tags.read_track(p).duration, convertir.size_of(p)
            except Exception:                                              # noqa: BLE001  (un fichier abîmé : la conversion le dira)
                continue
            if d and n:
                ratio, seen = ratio + d * bitrate * 125 / n, seen + 1
        return {"n": len(found), "now": now, "then": int(now * (ratio / seen if seen else 0.3)), "styles": []}

    def api_convert(self, where: str = "copy", folder: str = "", genre: str = "", uids: list | None = None, out: str = "", bitrate: int = 320) -> dict:
        """`where` : « copy » (les MP3 vont dans `out`) ou « replace » (ils prennent la place des originaux dans la bibliothèque)."""
        from .studio import UserError
        if not media.available():
            raise UserError(media.why_unavailable())
        bitrate = bitrate if bitrate in media.QUALITIES else 320
        root = Path(self.s.dest_dir) if self.s.dest_dir else None
        if folder:
            base = Path(folder)
            if not base.is_dir():
                raise UserError("Ce dossier n'existe plus.")
            todo = [(None, p) for p in convertir.in_folder(base)]
        else:
            base = Path(self._need_library())
            todo = [(t, Path(t.path)) for t in self._heavy(genre, uids)]
        if not todo:
            raise UserError("Aucun FLAC, WAV ou AIFF à convertir ici.")
        if where == "replace" and folder:
            raise UserError("Choisis un dossier où ranger les MP3.")
        target = Path(out) if out else None
        if where != "replace":
            if target is None:
                raise UserError("Choisis un dossier où ranger les MP3.")
            if root is not None and files.inside(target, root):
                raise UserError("Choisis un dossier en dehors de ta bibliothèque : ces copies s'y mélangeraient.")
            try:
                target.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise UserError(f"Je ne peux pas écrire dans ce dossier : {e}") from e
        need, room = self.api_convert_plan(folder, genre, uids, bitrate)["then"], files.free(target or base)
        if 0 <= room < need + 200_000_000:
            raise UserError(f"Pas assez de place sur ce disque : il faut environ {max(0.1, need / 1e9):.1f} Go.")

        def job(job):
            lib = Library(root) if where == "replace" and root else None
            journal = Journal(lib, kind="mp3") if lib else None
            a = history.begin("convertir") if lib is None else None
            lock, done, bad, skip, won, moved, taken, again = threading.Lock(), [0], [], [0], [0, 0], {}, set(), []
            self._held.clear()

            def one(x, last: bool = False) -> None:
                t, src = x
                if job.stop.is_set():
                    return
                try:
                    before = convertir.size_of(src)
                    if lib is not None:
                        new = convertir.in_place(t, lib, journal, bitrate, taken, lock, self._hands_off, job.stop)
                        with self.lock:
                            self.lib_uid[os.path.normcase(str(new.path))] = t.uid
                            moved[os.path.normcase(str(src))] = new
                            t.path, t.size, t.mtime, t.bitrate, t.lossless = new.path, new.size, new.mtime, new.bitrate, False       # (à écouter tout de suite)
                        after = new.size
                    else:
                        d = t or tags.read_track(src)
                        made = convertir.beside(src, target / (src.relative_to(base) if base in src.parents else src.name), d, bitrate, taken, lock, job.stop)
                        if made is None:
                            skip[0] += 1
                            return
                        with lock:
                            a.record("create", src, made)
                        after = convertir.size_of(made)
                    with lock:
                        won[0] += before
                        won[1] += after
                except convertir.Stopped:
                    return
                except convertir.Busy as e:                                                    # (en cours de lecture : on le refait à la fin)
                    (bad if last else again).append({"file": src.name, "why": str(e)} if last else x)
                except Exception as e:                                                         # noqa: BLE001
                    log_error(f"Conversion {src}", e)
                    self.log(f"⚠ {src.name} : {e}")
                    bad.append({"file": src.name, "why": str(e)})
                finally:
                    with lock:
                        done[0] += not last
                    self.progress(job, done[0], len(todo), f"Conversion : {src.name}")
            with ThreadPoolExecutor(max_workers=max(1, calme.many())) as ex:
                list(ex.map(one, todo))
            for x in again:
                one(x, last=True)
            self._held.clear()
            n = len(todo) - len(bad) - skip[0] if not job.stop.is_set() else len(moved) if lib is not None else a.count
            if a is not None:
                a.finish(f"{n} fichier(s) converti(s) en MP3")
            if moved:
                self._carry_on(moved)
            self.emit("converted", **{"n": n, "bad": bad[:200], "skip": skip[0], "won": won[0] - won[1], "size": won[1], "where": where, "out": str(target or ""), "stopped": job.stop.is_set()})
            return ""
        self.start("convertir", "Conversion en MP3", job)
        return {"n": len(todo)}

    def _carry_on(self, moved: dict) -> None:
        """Des morceaux ont changé de fichier ({ancien chemin: morceau}) : la bibliothèque, les playlists et la liste suivent."""
        for t in self.tracks:                                              # (le même morceau, dans la liste « Trier »)
            m = moved.get(os.path.normcase(str(t.path)))
            if m is not None:
                t.path = t.dest = m.path
        self.load_library()
        self._align()
        self._write_playlists()

    def _align(self) -> None:
        """Les morceaux de la liste « Trier » déjà rangés décrivent le fichier qui est vraiment là (un FLAC devenu MP3, ou l'inverse)."""
        here = {os.path.normcase(str(t.path)): t for t in self.lib}
        for t in self.tracks:
            m = here.get(os.path.normcase(str(t.path)))
            if m is not None and m.size and (t.size, t.bitrate, t.lossless) != (m.size, m.bitrate, m.lossless):
                t.size, t.mtime, t.bitrate, t.lossless, t.sample_rate, t.quality_info = m.size, m.mtime, m.bitrate, m.lossless, m.sample_rate, m.quality_info
                self.touch(t)

    # ==================================================================================
    # Serato, Traktor, VirtualDJ
    # ==================================================================================
    OTHERS = {"serato": "Serato", "traktor": "Traktor", "virtualdj": "VirtualDJ"}

    def _dj_groups(self) -> list:
        """[(famille, [(nom, morceaux)])] : une liste par style, par playlist intelligente et par set enregistré."""
        by, styles = {t.uid: t for t in self.lib}, {}
        for t in self.lib:
            styles.setdefault(DOUBTS_DIR if t.doubt else t.genre or self.s.unknown_genre, []).append(t)
        rank = {g: i for i, g in enumerate(self.s.style_order or [])}
        rows = self.rows()
        return list(zip(autres.FAMILIES, (
            [(g, sorted(ts, key=lambda t: ((t.artist or "").lower(), (t.title or "").lower()))) for g, ts in sorted(styles.items(), key=lambda x: (rank.get(x[0], len(rank)), x[0].lower()))],
            [(p["name"], [by[r["uid"]] for r in smart.select(p, rows) if r["uid"] in by]) for p in smart.load_all()],
            listes.sets_in(self.s.dest_dir, self.lib))))

    def api_others(self) -> dict:
        """Ce qui peut partir vers les autres logiciels, et ceux qui sont sur ce PC."""
        root = self.s.dest_dir
        shown = lambda t: bool((t.rb or {}).get("marks") or structure.visible(t.cues, self.s.cue_kinds, self.s.auto_cues))                   # noqa: E731
        d, v = serato.folder(root) if root else None, autres.virtualdj_home()
        return {"n": len(self.lib), "cues": sum(map(shown, self.lib)), "deaf": sum(1 for t in self.lib if t.ext not in serato.TAKES and shown(t)),
                "lists": [[f, len(x)] for f, x in self._dj_groups()] if self.lib else [], "written": autres.cues_written(), "grid": self.s.rb_grid,
                "serato": {"found": serato.found() and d is not None, "dir": str(d or "")}, "traktor": {"found": autres.traktor_found()}, "virtualdj": {"found": v is not None, "dir": str(v or "")}}

    @contextmanager
    def _alone(self, t):
        """Le temps d'écrire dans un fichier, l'écoute en arrière-plan n'y touche pas."""
        self._hands_off([t])
        try:
            yield
        finally:
            self._held.discard(os.path.normcase(str(t.path)))

    def api_others_send(self, to: str, over: bool = False) -> dict:
        """`over` : mettre nos repères à la place de ceux qui étaient déjà dans les fichiers."""
        from .studio import UserError
        if to not in self.OTHERS:
            raise UserError("Logiciel inconnu.")
        root, name = Path(self._need_library()), self.OTHERS[to]
        if not self.lib:
            raise UserError("Ta bibliothèque est vide.")
        where = serato.folder(root) if to == "serato" else autres.virtualdj_home() if to == "virtualdj" else root
        if where is None:
            raise UserError("Serato ne garde pas de caisses pour un dossier réseau." if to == "serato" else "Je ne trouve pas VirtualDJ sur ce PC. Lance-le une fois, puis reviens.")
        if to != "traktor" and autres.running("serato dj" if to == "serato" else "virtualdj"):
            raise UserError(f"Ferme {name} d'abord : il remettrait ses listes d'avant en se fermant.")

        def job(job):
            groups, tracks, opts, r = self._dj_groups(), list(self.lib), cue_options(self.s), {}
            tell = lambda i, n, t: self.progress(job, i, n, f"{name} : {t.title or Path(t.path).stem}")                                       # noqa: E731
            if to == "traktor":
                d, n = autres.to_traktor(groups, tracks, root, opts, job.stop, tell)
                r = {"dir": str(d), "cues": sum(1 for t in tracks if autres.marks_of(t, opts))}
            else:
                got = autres.cues_to_files(tracks, opts, job.stop, tell, self._alone, bool(over))
                for b in got["bad"]:
                    log_error(f"Repères pour {name} : {b['file']}", b.pop("err"))
                n = 0 if job.stop.is_set() else autres.to_crates(groups, where) if to == "serato" else autres.to_virtualdj(groups, where)
                r = {"dir": str(where), "cues": got["fait"] + got["pareil"], "new": got["fait"], "kept": got["d'avant"], "deaf": got["format"], "bad": got["bad"][:200]}
            history.note("export", f"Bibliothèque envoyée vers {name}", f"{len(tracks)} morceaux")
            self.emit("others", to=to, n=len(tracks), lists=n, stopped=job.stop.is_set(), **r)
            return ""
        self.start("autres", f"Envoi vers {name}", job)
        return {"n": len(self.lib)}

    def api_others_clean(self) -> dict:
        """Retire des fichiers les repères que MusicSorter y a mis pour Serato et VirtualDJ."""
        self._need_library()

        def job(job):
            n = autres.cues_out_of_files(list(self.lib), job.stop, lambda i, k, t: self.progress(job, i, k, t.title), self._alone)
            self.emit("others", to="", n=n)
            return f"Repères de Serato retirés de {n} fichier(s)"
        self.start("autres", "Je retire les repères de Serato", job)
        return {}
