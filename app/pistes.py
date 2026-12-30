"""Pistes séparées : la file d'attente, la progression, et ce que la platine peut couper en direct.
Le calcul est dans core/separation.py (et dans un programme à part, core/separateur.py)."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from core import analysis, history, separation, tags
from core.errlog import log_error
from core.library import Library
from core.config import META_DIR, STEMS_DIR
from core.model import ST_ERROR, ST_PENDING, ST_WORKING, Track


class Pistes:
    # ------------------------------------------------------------------ ce qui existe
    def stems_dir(self, t: Track) -> Path | None:
        if not t.stems:
            return None
        p = Path(t.stems)
        return p if p.is_absolute() else Path(self.s.dest_dir) / p if self.s.dest_dir else None

    def stems_json(self, t: Track) -> dict | None:
        d = self.stems_dir(t)
        s = separation.read(d) if d else None
        if not s:
            return None
        return {"files": [{"k": k, "label": separation.LABELS[k], "name": s["files"][k]} for k in separation.KINDS if k in s["files"]],
                "live": [{"k": k, "label": separation.LABELS[k]} for k in separation.live(s)], "dir": str(d)}

    def stems_sound(self, uid: int) -> "separation.Sound | None":
        t = self.by_uid.get(uid)
        d = self.stems_dir(t) if t else None
        s = separation.read(d) if d else None
        return separation.Sound(d, s) if separation.live(s) else None

    # ------------------------------------------------------------------ demandes de l'interface
    def api_stems(self) -> dict:
        """Où en est la séparation, et ce qu'il reste à télécharger la première fois."""
        return {"supported": separation.supported(), "ready": separation.ready(), "size": separation.to_download() if separation.supported() else 0,
                "kinds": [{"k": k, "label": separation.LABELS[k]} for k in separation.KINDS], "keep": [k for k in self.s.stems_kinds if k in separation.KINDS] or list(separation.KINDS),
                "fmt": self.s.stems_format, "dir": STEMS_DIR, "now": self._split_state()}

    def _split_state(self) -> dict:
        return {**self._split_now, "queue": [t.uid for t, _k, _f in self._split_queue]} if "separer" in self.jobs else {}

    def api_stems_split(self, uids: list, kinds: list | None = None, fmt: str = "") -> dict:
        from .studio import UserError
        ts = [t for t in self.many(uids) if not t.is_video and t.status not in (ST_ERROR, ST_PENDING, ST_WORKING) and 0 < (t.duration or 0) <= analysis.LONG_TRACK]
        if not ts:
            raise UserError("Rien à séparer : choisis des morceaux déjà analysés, de moins de 20 minutes.")
        if not separation.supported():
            raise UserError("La séparation a besoin de MusicSorter installé avec son installateur, sur Windows 64 bits.")
        self._need_disk(ts)
        kinds = [k for k in separation.KINDS if k in (kinds or self.s.stems_kinds)]
        fmt = fmt if fmt in separation.FORMATS else self.s.stems_format
        if not kinds:
            raise UserError("Choisis au moins une piste à garder.")
        if kinds != self.s.stems_kinds or fmt != self.s.stems_format:
            self.s.stems_kinds, self.s.stems_format = kinds, fmt
            self.s.save()
        waiting = {t.uid for t, _k, _f in self._split_queue}
        new = [(t, kinds, fmt) for t in ts if t.uid not in waiting]
        self._split_queue += new
        if "separer" not in self.jobs:
            self._split_now = {}
            self.start("separer", "Séparation", self._split_all)
        self._tell_split()
        return {"n": len(new)}

    def api_stems_stop(self, uid: int = 0) -> dict:
        """Arrête tout, ou retire un seul morceau de la file."""
        j = self.jobs.get("separer")
        if uid and uid != self._split_now.get("uid"):
            self._split_queue = [x for x in self._split_queue if x[0].uid != uid]
        elif uid and len(self._split_queue) > 1:
            self._split_skip = uid
        else:
            self._split_queue = self._split_queue[:1]
            if j:
                j.stop.set()
        self._tell_split()
        return {}

    def api_stems_delete(self, uid: int) -> dict:
        """Efface les pistes d'un morceau (jamais le morceau)."""
        t = self.get(uid)
        d = self.stems_dir(t)
        s = separation.read(d) if d else None
        n = 0
        if s:
            for name in [*s["files"].values(), separation.SHEET]:
                try:
                    (d / name).unlink()
                    n += name != separation.SHEET
                except OSError as e:
                    log_error("Effacer des pistes", e)
            try:
                d.rmdir()
            except OSError:
                pass                                          # (d'autres fichiers sont dedans : le dossier reste)
        t.stems = ""
        self._keep_stems(t)
        return {"n": n}

    def api_stems_open(self, uid: int) -> dict:
        from .studio import show_in_explorer
        t = self.get(uid)
        s = self.stems_json(t)
        if s:
            show_in_explorer(Path(s["dir"]) / s["files"][0]["name"])
        return {}

    def api_stems_forget(self) -> dict:
        """Efface le module téléchargé."""
        from .studio import UserError
        if "separer" in self.jobs:
            raise UserError("Attends la fin de la séparation en cours.")
        return {"mo": round(separation.remove() / 1e6)}

    # ------------------------------------------------------------------ le travail
    def _tell_split(self) -> None:
        self.emit("split", now=self._split_state())

    def _keep_stems(self, t: Track) -> None:
        root = Path(self.s.dest_dir) if self.s.dest_dir else None
        if root and getattr(t, "_from_library", False) and (root / META_DIR / "library.db").exists():
            with self.lock:
                Library(root).update(t.path, stems=t.stems)
        self.touch(t)

    def _split_all(self, job) -> str:
        from .studio import UserError
        done, wrong = 0, ""
        try:
            if not separation.ready():
                self._split_now = {"phase": "module", "pct": 0.0}

                def load(n, total):
                    self._split_now["pct"] = round(n / max(1, total), 3)
                    self.progress(job, n // 1000, total // 1000, "Téléchargement du module de séparation")
                    self._tell_now()
                separation.install(load, job.stop)
            while self._split_queue and not job.stop.is_set():
                t, kinds, fmt = self._split_queue[0]
                try:
                    self._split_one(job, t, kinds, fmt)
                    done += 1
                except separation.Stopped:
                    if job.stop.is_set():
                        break
                except separation.CannotSplit as e:
                    if str(e) == "REDIST":
                        self.emit("redist", url=separation.REDIST)
                        raise UserError("Il manque un composant de Microsoft sur ce PC (Visual C++). Installe-le, puis relance la séparation.") from e
                    wrong = str(e)
                    log_error(f"Séparation {t.path}", e)
                    self.toast(f"« {t.display_name} » : {wrong}", "error")
                finally:
                    self._split_queue = [x for x in self._split_queue if x[0].uid != t.uid]
        except separation.Stopped:
            pass
        except separation.CannotSplit as e:
            raise UserError(str(e)) from e
        finally:
            self._split_queue, self._split_now = [], {}
            self.emit("split", now={})
        return f"{done} morceau(x) séparé(s)" if done else ""

    def _tell_now(self) -> None:
        import time
        now = time.monotonic()
        if now - getattr(self, "_split_told", 0) > 0.25:
            self._split_told = now
            self._tell_split()

    def _split_one(self, job, t: Track, kinds: list, fmt: str) -> None:
        import threading
        root = Path(self.s.dest_dir) if self.s.dest_dir and not self.lib_away and Path(self.s.dest_dir).is_dir() else Path(t.path).parent
        d, base = separation.place(root, t.artist, t.title or Path(t.path).stem)
        mine, k = self.stems_dir(t), 2
        while d != mine and (s := separation.read(d)) and s.get("source") != str(t.path):          # un autre morceau du même nom
            d, k = d.with_name(f"{base} ({k})"), k + 1
        self._split_now = {"phase": "separe", "uid": t.uid, "pct": 0.0, "left": 0, "device": ""}
        self._tell_split()
        stop = threading.Event()

        def step(pct: float, left: float, device: str) -> None:
            self._split_now.update(pct=pct, left=round(left), device=device)
            self.progress(job, int(pct * 1000), 1000, f"Séparation : {t.display_name}")
            self._tell_now()
            if job.stop.is_set() or getattr(self, "_split_skip", 0) == t.uid:
                stop.set()
        guard = threading.Thread(target=self._watch_stop, args=(job, t.uid, stop), daemon=True)
        guard.start()
        try:
            r = separation.split(Path(t.path), d, base, kinds, fmt, step, stop)
        finally:
            stop.set()
            if getattr(self, "_split_skip", 0) == t.uid:
                self._split_skip = 0
        cover = tags.get_embedded_cover(t.path) if Path(t.path).exists() else None
        for kind, name in r["made"].items():
            try:
                one = replace(t, title=f"{t.title or base} ({separation.LABELS[kind]})", path=d / name, comment="", rb={}, cues=[])
                tags.write_track(d / name, one, cover, replace_cover=True)
            except Exception as e:                            # (le son est là : des infos en moins ne sont pas un échec)
                log_error(f"Infos de {name}", e)
        try:
            t.stems = d.relative_to(Path(self.s.dest_dir)).as_posix() if self.s.dest_dir else str(d)
        except ValueError:
            t.stems = str(d)
        for o in {id(x): x for x in (t, self.by_uid.get(t.uid)) if x is not None}.values():
            o.stems = t.stems
            self._keep_stems(o)
        history.note("separer", f"« {t.display_name} » séparé en {len(r['made'])} pistes", str(d))

    @staticmethod
    def _watch_stop(job, uid: int, stop) -> None:
        while not stop.wait(0.2):
            if job.stop.is_set():
                stop.set()
