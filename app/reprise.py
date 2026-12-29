"""Le travail en cours survit à tout : fermeture, plantage, disque débranché, dossier déplacé.

- La liste analysée est écrite au fur et à mesure (core/travail.py) et rouverte au lancement suivant, sans avoir
  besoin que la musique soit accessible.
- Une veille discrète suit les deux dossiers (celui à trier, la bibliothèque) : s'il en manque un, rien n'est
  effacé ni recréé ; quand il revient, tout reprend."""
from __future__ import annotations

import os
import sqlite3
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core import calme, files, travail
from core.config import META_DIR, VERSION, data_dir
from core.errlog import log_error
from core.library import Library, copy_db, rows_of, tracks_of
from core.model import ST_DONE, ST_DUP_DONE, ST_ERROR, ST_PENDING, ST_READY, ST_WORKING, Track
from core.pipeline import music, recover, reserve_uids

DONE = (ST_DONE, ST_DUP_DONE)
_key = os.path.normcase


def _k(p) -> str:
    return _key(str(p))


def short(p: str) -> str:
    """« M:\\contenu\\musique electro » -> « musique electro »."""
    p = str(p).rstrip("\\/")
    return os.path.basename(p) or p


class Reprise:
    def _setup_work(self) -> None:
        self.work: travail.Work | None = None
        self.left: dict[str, str] = {}                 # fichiers pas encore (complètement) analysés
        self.roots: list[str] = []                     # dossiers d'où vient la liste
        self.skipped: set[str] = set()                 # retirés de la liste : on ne les repropose pas
        self.fresh: list[str] = []                     # arrivés dans le dossier depuis l'analyse
        self.away: dict[str, bool] = {}                # dossier -> injoignable en ce moment
        self.lib_away = False                          # bibliothèque montrée d'après sa copie
        self.restored: dict = {}                       # ce qui vient d'être repris (message d'accueil)
        self._refined = self._cut = False
        self._saved_left: set[str] = set()
        self._unsaved: dict[int, Track] = {}
        self._unsaved_gone: set[int] = set()
        self._save_wake = threading.Event()
        self._save_lock = threading.RLock()
        self._save_error = ""
        self._moved_since = False
        self._shown: dict = {}
        self._look_lock = threading.Lock()
        self._look_wake = threading.Event()
        self._look_hard = False                        # la prochaine veille vérifie vraiment les dossiers
        self._letters: set[str] | None = None
        self._last_check = self._last_backup = 0.0
        self._lib_copied: object = None
        self._waking = threading.Event()
        self._waking.set()
        threading.Thread(target=self._saver, daemon=True, name="travail").start()

    # ==================================================================================
    # Enregistrer
    # ==================================================================================
    def _saver(self) -> None:
        while not self.closing:
            self._save_wake.wait()
            time.sleep(1.0)                            # (groupe les changements)
            self._save_wake.clear()
            self._moved_since = True
            if not self.closing:
                self.save_work()

    def save_work(self, full: bool = False) -> bool:
        """Écrit ce qui a changé. `full` : relit toute la liste, au cas où un détail aurait bougé sans prévenir."""
        with self._save_lock:
            w = self.work
            if w is None:
                return True
            with self._dirty_lock:
                items, self._unsaved = self._unsaved, {}
                gone, self._unsaved_gone = self._unsaved_gone, set()
            with self.lock:
                tracks, left = list(self.tracks), set(self.left.values())
            mine = {t.uid for t in tracks}
            todo = tracks if full else [t for u, t in items.items() if u in mine]
            try:
                w.save(todo, gone - mine, (left - self._saved_left, self._saved_left - left), source=self.source, roots=self.roots,
                       skipped=sorted(self.skipped), counts=travail.counts(tracks), refined=self._refined, version=VERSION)
                self._saved_left, bad = left, ""
            except (sqlite3.Error, OSError) as e:
                bad = "le disque est plein" if files.full(e) or "full" in str(e) else str(e)
                with self._dirty_lock:                 # on réessaiera
                    self._unsaved = {**items, **self._unsaved}
                    self._unsaved_gone |= gone
                if not self._save_error:
                    log_error("Enregistrement du travail", e)
                    self.toast(f"Le travail n'a pas pu être enregistré : {bad}", "error")
            self._save_error = bad
            if not bad and time.monotonic() - self._last_backup > 300:
                self._last_backup = time.monotonic()
                w.backup()
        self.tell_work()
        return not bad

    def work_json(self) -> dict:
        w, src = self.work, self._away_roots()
        absent = sum(1 for t in self.tracks if getattr(t, "_absent", False))
        return {"id": w.id if w else "", "name": (w.info.get("name") if w else "") or short(self.source), "saved": (w.info.get("saved") or 0) if w else 0,
                "error": self._save_error, "left": len(self.left), "fresh": len(self.fresh), "absent": absent, "away": src,
                "awayName": short(src[0]) if src else "", "drive": files.drive(src[0]) if src else "",
                "lib": self.s.dest_dir if self.away.get(self.s.dest_dir) else "", "libDrive": files.drive(self.s.dest_dir), "libCopy": self.lib_away}

    def tell_work(self) -> None:
        """Prévient l'interface, seulement s'il y a du neuf."""
        j = self.work_json()
        if j != self._shown:
            self._shown = j
            self.emit("work", work=j)

    def _put_away(self) -> None:
        """Range le travail en cours (il reste dans « Travaux enregistrés »)."""
        self.save_work(full=True)
        with self._save_lock:
            w, self.work = self.work, None
            if w is not None:
                keep = bool(w.info.get("counts", {}).get("n"))
                if keep:
                    w.backup()
                w.close()
                if not keep:
                    travail.delete(w.id)
            self._saved_left, self.left, self.roots, self.skipped, self.fresh = set(), {}, [], set(), []
            self._refined = self._cut = False

    def _put_away_quietly(self) -> None:
        """À la fermeture : tout est écrit, et il se rouvrira au prochain lancement."""
        self.save_work(full=True)
        with self._save_lock:
            if self.work is not None:
                self.work.backup()
                self.work.close()
                self.work = None
        self._copy_library()

    def _new_work(self, source: str, roots: list[str]) -> None:
        """Commence un travail. L'ancien du même dossier s'en va s'il ne contient aucune correction."""
        self._put_away()
        old = [w["id"] for w in travail.works() if w["source"] == source and not w.get("seen") and not w.get("done") and not w.get("broken")]
        try:
            with self._save_lock:
                self.work = travail.Work()
                self.work.save(source=source, name=short(source))
        except (sqlite3.Error, OSError) as e:                              # disque plein, dossier protégé : on travaille sans filet
            log_error("Nouveau travail", e)
            self._save_error = str(e)
            self.toast(f"Le travail ne pourra pas être enregistré : {e}", "error")
            return
        self.roots = roots
        for i in old:
            travail.delete(i)
        travail.current(self.work.id)
        travail.tidy(self.work.id)

    def _expect(self, paths: list) -> None:
        """Fichiers à analyser : ils restent notés tant que leur analyse n'est pas complète."""
        with self.lock:
            self.left.update({_k(p): str(p) for p in paths})
        self._save_wake.set()

    @staticmethod
    def half_done(t: Track) -> bool:
        """Analyse pas finie, et rien corrigé à la main : il attend, au lieu de partir dans un mauvais dossier."""
        return bool(getattr(t, "_partial", False)) and not t.edited and t.status not in DONE

    def _analysed(self, t: Track) -> None:
        if self.left and t.status in DONE:                                 # rangé sans attendre la fin : c'est ton choix
            t._partial = False                                             # type: ignore[attr-defined]
            self.left.pop(_key(getattr(t, "_src", "") or str(t.path)), None)
        if self.left and t.status not in (ST_PENDING, ST_WORKING) and not getattr(t, "_partial", False):
            self.left.pop(_k(t.path), None)
            src = getattr(t, "converted_from", None)
            if src:
                self.left.pop(_k(src), None)

    # ==================================================================================
    # Reprendre
    # ==================================================================================
    def wake(self) -> None:
        """Au lancement : rouvre le dernier travail (sans attendre les disques), puis la veille commence."""
        try:
            i = travail.current()
            if i:
                self._open_work(i)
        except FileNotFoundError:
            travail.current("")
        except Exception as e:                                             # noqa: BLE001
            log_error("Reprise du travail", e)
            travail.current("")
            self.toast("Ton dernier travail n'a pas pu être rouvert. Regarde dans « Travaux enregistrés ».", "error")
        finally:
            self._waking.set()

    def _open_work(self, id: str) -> int:                                  # noqa: A002
        w, tracks, left, spare = travail.open_work(id)
        if self.work is not None and self.work.id == id:                   # (déjà ouvert)
            w.close()
            return len(self.tracks)
        self._put_away()
        self._clear_session()
        keep, back, gone = {}, {_k(p): p for p in left}, []
        for t in tracks:
            if t.status in (ST_PENDING, ST_WORKING):                       # coupé pendant son analyse
                back[_k(t.path)] = str(t.path)
                gone.append(t.uid)
            else:
                old = keep.get(_k(t.path))
                if old is not None:
                    gone.append(old.uid)
                keep[_k(t.path)] = t
                if t.status in DONE:
                    back.pop(_key(getattr(t, "_src", "") or ""), None)
        tracks = sorted(keep.values(), key=lambda t: t.uid)
        top = max((t.uid for t in tracks), default=0)
        shift = reserve_uids(top)                                          # numéros déjà pris par une autre liste : on décale
        if gone or shift:
            w.renumber(gone, shift)
            for t in tracks:
                t.uid += shift
        with self._save_lock, self.lock:
            self.work, self.left, self._saved_left = w, back, set(left)
            self.source, self.roots = w.info.get("source") or "", list(w.info.get("roots") or [])
            self.skipped, self._refined = set(w.info.get("skipped") or []), bool(w.info.get("refined"))
            self.tracks = tracks
            self.by_uid.update({t.uid: t for t in tracks})
            self._last_backup = time.monotonic()
        travail.current(id)
        c = travail.counts(tracks)
        self.restored = {**c, "left": len(back), "name": w.info.get("name") or short(self.source), "saved": w.info.get("saved") or 0, "spare": spare}
        if spare:
            self.log("Le fichier du travail était abîmé : copie de secours reprise.")
        self.emit("source", source=self.source, total=len(tracks))
        self.touch(*tracks)
        self.tell_work()
        return len(tracks)

    def catch_up(self) -> None:
        """Une fois la liste affichée : vérifie les dossiers et reprend ce qui se fait tout seul en arrière-plan."""
        n = recover(self.tracks, self.log)
        if n is not None:
            self.load_library()
            self.touch(*self.tracks)
            ready = travail.counts(self.tracks)["ready"]
            if n and ready:
                self.toast(f"Le rangement avait été coupé : {n} déjà rangé(s), il en reste {ready}. Clique sur Ranger pour finir.", "info")
        self.look(force=True)
        if self.tracks and not self.busy():
            self._fresh_styles()
            self.replan()
            if not self._away_roots():
                self._quiet_work()

    def _quiet_work(self) -> None:
        """Précisions en ligne et écoute des voix pas finies la dernière fois."""
        if self.closing or self.busy() or not self.tracks:
            return
        if not self._refined and not self.left and self.s.online_lookup and any(t.status == ST_READY for t in self.tracks):
            from .studio import Job
            self._refine(self.new_pipe(Job("affiner", "")))
        self._listen([t for t in self.tracks if not getattr(t, "_absent", False)])

    def api_work_list(self) -> dict:
        self.save_work()
        now = self.work.id if self.work else ""
        return {"items": [{**w, "now": w["id"] == now, "here": files.reach(w["source"], 1.5) if w["source"] and os.path.isabs(w["source"]) else True}
                          for w in travail.works()]}

    def api_work_save(self) -> dict:
        ok = self.save_work(full=True)
        if ok and self.work:
            with self._save_lock:
                self.work.backup()
        return {"ok": ok, "n": len(self.tracks)}

    def api_work_open(self, id: str) -> dict:                              # noqa: A002
        from .studio import UserError
        self._free_hands()
        try:
            n = self._open_work(id)
        except Exception as e:                                             # noqa: BLE001
            log_error("Reprise du travail", e)
            raise UserError("Ce travail est abîmé et sa copie de secours aussi : il ne peut pas être rouvert.") from e
        if self.roots and self.roots[0] == self.source and self.source != self.s.source_dir:
            self.api_settings_set({"source_dir": self.source})
        threading.Thread(target=self.catch_up, daemon=True).start()
        return {"n": n}

    def api_work_rename(self, id: str, name: str) -> dict:                 # noqa: A002
        name = " ".join(str(name).split())[:80]
        if name:
            if self.work and self.work.id == id:
                with self._save_lock:
                    self.work.save(name=name)
                self.tell_work()
            elif any(w["id"] == id and not w["broken"] for w in travail.works()):
                w = travail.Work(id)
                try:
                    w.save(name=name)
                finally:
                    w.close()
        return {}

    def api_work_delete(self, id: str) -> dict:                            # noqa: A002
        if self.work and self.work.id == id:
            self.api_clear(forget=True)
        travail.delete(id)
        return {}

    def _free_hands(self) -> None:
        from .studio import UserError
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours (ou arrête-la).")
        self._paused = None
        for n in ("affiner", "voix"):
            self.cancel(n, 6)

    def api_resume(self) -> dict:
        """Reprend une analyse coupée : seulement ce qui manque."""
        from .studio import UserError
        if not self.left:
            return {"n": 0}
        gone = self._away_roots()
        if gone:
            raise UserError(f"« {short(gone[0])} » n'est pas accessible. Branche le disque, l'analyse reprendra où elle en était.")
        return self.api_analyze(append=True, resume=True)

    def api_fresh_add(self) -> dict:
        """Ajoute à la liste les fichiers arrivés dans le dossier depuis l'analyse."""
        paths, self.fresh = self.fresh, []
        return self.api_analyze(paths=paths, append=True) if paths else {}

    def api_fresh_skip(self) -> dict:
        self.skipped |= {_k(p) for p in self.fresh}
        self.fresh = []
        self.save_work()
        self.tell_work()
        return {}

    # ==================================================================================
    # La veille des dossiers
    # ==================================================================================
    def watch_disks(self) -> None:
        def loop():
            while not self.closing:
                self._look_wake.wait(3)
                self._look_wake.clear()
                try:
                    hard, self._look_hard = self._look_hard, False
                    self.look(force=hard)
                    if time.monotonic() - self._last_check > 120:
                        self._last_check = time.monotonic()
                        self._copy_library()
                        if self._moved_since:                              # un détail a pu changer sans prévenir
                            self._moved_since = False
                            self.save_work(full=True)
                except Exception as e:                                     # noqa: BLE001
                    log_error("Veille des dossiers", e)
        threading.Thread(target=loop, daemon=True, name="veille").start()

    def _away_roots(self) -> list[str]:
        return [r for r in self.roots if self.away.get(r)]

    def _ours(self) -> list[str]:
        out = list(self.roots) if self.tracks or self.left else []
        d = self.s.dest_dir
        if d and self._known(d):                                           # (une bibliothèque pas encore créée ne « manque » pas)
            out.append(d)
        return list(dict.fromkeys(out))

    def look(self, force: bool = False) -> None:
        """Les dossiers sont-ils là ? Tant que rien ne bouge, aucun disque n'est dérangé."""
        with self._look_lock:
            letters, lost, back = files.drives(), [], []
            for r in self._ours():
                was, d = self.away.get(r, False), files.drive(r)
                if letters is not None and d:
                    if d[0] not in letters:
                        now = True
                    elif was or force:
                        now = not files.reach(r, 15)               # (un disque dur endormi met du temps à démarrer)
                    else:
                        now = False
                else:
                    now = not files.reach(r)
                if now and (not was or force or letters != self._letters):
                    twin = self._twin(r, letters)
                    if twin:
                        self._follow(r, twin)
                        self.toast(f"« {short(r)} » a changé de place : je l'ai retrouvé dans {twin}", "ok")
                        back.append(twin)
                        continue
                self.away[r] = now
                if now and not was:
                    lost.append(r)
                elif was and not now:
                    back.append(r)
            self._letters = letters
            for r in [r for r in self.away if r not in self._ours()]:
                self.away.pop(r)
            dest = self.s.dest_dir
            if lost:
                self.log("⚠ Plus accessible : " + ", ".join(lost) + ". Ton travail est gardé.")
                if any(r in self.roots for r in lost) and "analyse" in self.jobs:
                    self._cut = True                                       # (on n'use pas les fichiers restants en erreurs)
                    self.cancel("analyse")
            if dest in lost:
                self.load_library()
            if dest in back:
                recover(self.tracks, self.log)                             # (un rangement avait pu être coupé par la coupure)
                self.load_library()
                self.replan()
            if force or any(r in self.roots for r in back):
                self._check_files()
            if back and not force:
                self.toast(f"« {short(back[0])} » est de retour, tout reprend.", "ok")
        self.tell_work()
        if back and self._cut and self.left and not self.busy() and not self._away_roots():
            self._cut = False
            self.api_resume()
        elif back and not force and not self._away_roots():
            self._quiet_work()                                             # (l'écoute en arrière-plan reprend aussi)

    def api_look(self) -> dict:
        """« Réessayer », ou retour sur la fenêtre : regarde à nouveau les dossiers."""
        if not self.busy():
            self.look(force=True)
        return self.work_json()

    def _twin(self, r: str, letters: set[str] | None) -> str:
        """Même dossier sous une autre lettre (clé ou disque rebranché ailleurs) ?"""
        d = files.drive(r)
        if not d or not letters:
            return ""
        for x in sorted(letters - {d[0]}):
            cand = x + r[1:]
            if files.reach(cand, 1.5) and self._looks_like(r, cand):
                return cand
        return ""

    def _looks_like(self, old: str, new: str) -> bool:
        """Une douzaine de morceaux connus y sont-ils ?"""
        if _k(old) == _k(self.s.dest_dir):
            known = [t for t in self.lib if files.inside(t.path, old)]
        else:
            known = [t for t in self.tracks if t.status not in DONE and files.inside(t.path, old)]
        pick = known[::max(1, len(known) // 12)][:12]
        there = sum(1 for t in pick if os.path.exists(files.moved(old, new, t.path)))
        return bool(pick) and there >= 0.8 * len(pick)

    def _follow(self, old: str, new: str) -> None:
        """Le dossier a changé de place : les chemins suivent, le reste ne bouge pas."""
        with self.lock:
            for t in self.tracks:
                for k in ("path", "dest", "converted_from", "_src"):
                    v = getattr(t, k, None)
                    if v:
                        n = files.moved(old, new, v)
                        if n != str(v):
                            setattr(t, k, Path(n) if isinstance(v, Path) else n)
            self.left = {_k(p): p for p in (files.moved(old, new, p) for p in self.left.values())}
            self.skipped = {_k(files.moved(old, new, p)) for p in self.skipped}
            self.roots = [files.moved(old, new, r) for r in self.roots]
            self.source = files.moved(old, new, self.source)
        self.away.pop(old, None)
        self.away[new] = False
        if old == self.s.dest_dir:
            copy = self._lib_copy(old)
            if copy.exists():
                os.replace(copy, self._lib_copy(new))
            copy.with_suffix(".connue").unlink(missing_ok=True)
            self.lib_uid = {_k(files.moved(old, new, p)): u for p, u in self.lib_uid.items()}
        change = {k: new for k in ("source_dir", "dest_dir") if getattr(self.s, k) == old}
        if change:
            self.api_settings_set(change)
        self.emit("source", source=self.source, total=len(self.tracks))
        self.touch(*self.tracks)
        self.save_work(full=True)

    def api_relocate(self, folder: str, old: str = "") -> dict:
        """« Où est-il ? » : le dossier à trier (ou la bibliothèque) est maintenant ici."""
        from .studio import UserError
        self._free_hands()
        new = str(Path(folder))
        old = old or next(iter(self._away_roots()), "") or (self.roots[0] if self.roots else "")
        if not old:
            raise UserError("Aucun dossier à retrouver.")
        if not files.reach(new):
            raise UserError("Ce dossier n'est pas accessible.")
        if old == self.s.dest_dir:
            if not (Path(new) / META_DIR / "library.db").exists():
                raise UserError("Ce dossier ne contient pas ta bibliothèque MusicSorter. Choisis celui qui contient tes dossiers de styles.")
            self._follow(old, new)
            self.load_library()
            self.replan()
            self.look(force=True)
            return {"n": len(self.lib)}
        mine = [t for t in self.tracks if t.status not in DONE and files.inside(t.path, old)]
        snap = self._snapshot(new)
        names = {(os.path.basename(p).lower(), size) for p, size, _m in snap.values()}
        n = sum(1 for t in mine if _k(files.moved(old, new, t.path)) in snap or (t.path.name.lower(), t.size) in names)
        n += sum(1 for p in self.left.values() if _k(files.moved(old, new, p)) in snap)
        if not n:
            raise UserError("Je ne retrouve aucun de tes morceaux dans ce dossier.")
        self._follow(old, new)
        self.look(force=True)
        return {"n": n}

    def _snapshot(self, root: str, recursive: bool = True) -> dict[str, tuple[str, int, float]]:
        out = {}
        try:
            for p, e in music(root, self.s.dest_dir, recursive):
                try:
                    st = e.stat()
                    out[_k(p)] = (p, st.st_size, st.st_mtime)
                except OSError:
                    continue
        except OSError:
            pass
        return out

    def _check_files(self) -> None:
        """Compare la liste au contenu du dossier : renommés ou déplacés (retrouvés), modifiés (à réécouter),
        disparus (gardés, en gris), nouveaux (proposés)."""
        roots = [r for r in self.roots if not self.away.get(r)]
        if not roots or self.busy():
            return
        whole = len(self.roots) == 1 and _k(self.source) == _k(self.roots[0])
        snap: dict = {}
        for r in roots:
            snap.update(self._snapshot(r, self.s.recursive if whole else False))
        with self.lock:
            tracks = list(self.tracks)
        claimed = {_k(t.path) for t in tracks} | {_k(t.path) for t in self.lib} | set(self.left) | self.skipped
        for t in tracks:
            claimed |= {_k(x) for x in (getattr(t, "_src", None), getattr(t, "converted_from", None), getattr(t, "_moved_from", None)) if x}
        free = {k: v for k, v in snap.items() if k not in claimed}
        by_name = {(os.path.basename(p).lower(), size): k for k, (p, size, _m) in free.items()}
        by_date = {(size, round(m)): k for k, (p, size, m) in free.items()}
        changed, found, touched = [], 0, []
        for t in tracks:
            if t.status in DONE:
                continue
            k, was = _k(t.path), getattr(t, "_absent", False)
            hit = snap.get(k)
            if hit is None and not any(files.inside(t.path, r) and self.away.get(r) for r in self.roots):
                near = by_name.get((t.path.name.lower(), t.size)) or by_date.get((t.size, round(t.mtime))) if t.size else None
                if near and near in free:
                    t.path = Path(free.pop(near)[0])
                    t._clean_need = None                                   # type: ignore[attr-defined]
                    found += 1
                    touched.append(t)
                    hit = snap[_k(t.path)]
                elif os.path.exists(t.path):
                    hit = (str(t.path), t.size, t.mtime)
            t._absent = hit is None                                        # type: ignore[attr-defined]
            if t._absent != was:                                           # type: ignore[attr-defined]
                touched.append(t)
            late = abs(hit[2] - t.mtime) if hit and t.mtime else 0          # (à une heure près : clés USB et heure d'été)
            if hit and t.size and (hit[1] != t.size or late > 2 and abs(late - 3600) > 2) and not t.is_video:
                if t.edited:                                               # tes corrections restent
                    t.size, t.mtime = hit[1], hit[2]
                elif t.status != ST_ERROR or hit[1] != t.size:
                    t._partial = True                                      # type: ignore[attr-defined]
                    changed.append(t)
        with self.lock:
            self.left = {k: p for k, p in self.left.items() if k in snap or any(self.away.get(r) for r in self.roots) or os.path.exists(p)}
            self.left.update({_k(t.path): str(t.path) for t in changed})
        self.fresh = sorted((p for p, _s, _m in free.values()), key=str.lower) if whole and not (len(roots) < len(self.roots)) else []
        if found:
            self.log(f"{found} fichier(s) renommé(s) ou déplacé(s) retrouvé(s).")
        if found or changed:
            self._save_wake.set()
        self.touch(*touched)

    def api_absent_drop(self) -> dict:
        """Retire de la liste les fichiers introuvables."""
        return self.api_remove([t.uid for t in self.tracks if getattr(t, "_absent", False)])

    # ==================================================================================
    # La bibliothèque quand son disque n'est pas là
    # ==================================================================================
    @staticmethod
    def _lib_copy(root) -> Path:
        return data_dir() / "bibliotheques" / f"{zlib.crc32(_k(root).encode('utf-8')):08x}.db"

    def _known(self, root) -> bool:
        """Cette bibliothèque a-t-elle déjà existé ? (Sinon, son absence est normale : elle reste à créer.)"""
        return self._lib_copy(root).exists() or self._lib_copy(root).with_suffix(".connue").exists() or self.away.get(root, False)

    def _note_library(self, root) -> None:
        f = self._lib_copy(root).with_suffix(".connue")
        if not f.exists():
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(str(root), encoding="utf-8")
            except OSError as e:
                log_error("Bibliothèque connue", e)

    def _copy_library(self, now: bool = False) -> None:
        """Garde une copie de la base (pas de la musique), si elle a changé."""
        d = self.s.dest_dir
        db = Path(d) / META_DIR / "library.db" if d else None
        if db is None or self.lib_away or self.away.get(d) or self.busy() and not now or not self.lib:
            return
        try:
            st = os.stat(db)
            state = (str(db), st.st_size, st.st_mtime_ns)
            if state != self._lib_copied:
                copy_db(db, self._lib_copy(d))
                self._lib_copied = state
        except (OSError, sqlite3.Error) as e:
            log_error("Copie de la bibliothèque", e)

    def _read_library(self, root: str) -> list[Track]:
        """Morceaux rangés. Disque absent : ce qu'on savait ; base abîmée : la copie la remplace."""
        self.lib_away = False
        db, copy = Path(root) / META_DIR / "library.db", self._lib_copy(root)
        if not files.reach(root):
            self.lib_away = copy.exists()
            self.away[root] = self._known(root)
            return tracks_of(rows_of(copy), Path(root), check=False) if self.lib_away else []
        self.away.pop(root, None)
        if not db.exists() and not copy.exists():
            return []
        self._note_library(root)
        try:
            if not db.exists():
                if not tracks_of(rows_of(copy), Path(root)):                # (dossier vidé exprès : on repart de zéro)
                    os.replace(copy, copy.with_suffix(".ancien"))
                    return []
                raise sqlite3.DatabaseError("base disparue")
            return Library(Path(root)).tracks()
        except sqlite3.DatabaseError as e:
            if isinstance(e, sqlite3.OperationalError) or not copy.exists():
                raise
            log_error("Base de la bibliothèque abîmée, copie reprise", e)
            db.parent.mkdir(exist_ok=True)
            if db.exists():
                os.replace(db, db.with_suffix(".abime"))
            copy_db(copy, db)
            self.toast("La base de ta bibliothèque était abîmée : je l'ai remise d'après ma copie.", "ok")
            return Library(Path(root)).tracks()

    def api_library_new(self) -> dict:
        """Repart d'une bibliothèque vide au même endroit (l'ancienne a été effacée exprès)."""
        d = self.s.dest_dir
        if d and not files.reach(d):
            try:
                Path(d).mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise OSError(f"Impossible de créer ce dossier : {e}") from e
            copy = self._lib_copy(d)
            if copy.exists():
                os.replace(copy, copy.with_suffix(".ancien"))
            copy.with_suffix(".connue").unlink(missing_ok=True)
            self.away.pop(d, None)
            self.load_library()
            self.replan()
            self.tell_work()
        return {}

    def _need_disk(self, tracks: list[Track] = (), any_: bool = False) -> None:
        """Refuse poliment de corriger un morceau rangé dont le disque n'est pas là, avant d'avoir rien changé."""
        from .studio import UserError
        d = self.s.dest_dir
        if d and self.away.get(d) and (any_ or any(getattr(t, "_from_library", False) or t.status in DONE for t in tracks)):
            raise UserError(f"Ta bibliothèque n'est pas accessible{' (disque ' + files.drive(d) + ')' if files.drive(d) else ''}. "
                            "Rebranche-la pour modifier des morceaux déjà rangés.")

    def finish_partial(self, p, tracks: list[Track]) -> None:
        """Morceaux corrigés à la main avant la fin de leur analyse : on écoute le reste sans toucher aux corrections."""
        def one(t: Track) -> None:
            if p.stop.is_set():
                return
            keep = {k: getattr(t, k) for k in ("title", "artist", "genre", "genre_raw", "album", "year", "label", "bpm", "key", "energy", "folder")}
            p.listen(t)
            for k, v in keep.items():
                if v:
                    setattr(t, k, v)
            if not p.stop.is_set():
                t._partial = False                                         # type: ignore[attr-defined]
                self._on_track(t)
        with ThreadPoolExecutor(max_workers=calme.many()) as ex:
            list(ex.map(one, tracks))
