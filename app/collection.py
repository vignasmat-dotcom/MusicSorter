"""Ta collection : les oubliés et les archives, tous les remixes d'un titre, les playlists importées, la sauvegarde."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core import ecoutes, files, history, listes, marks, remixes, sauvegarde
from core.config import data_dir
from core.errlog import log_error
from core.library import archive
from core.model import ST_DONE, ST_DUP_DONE, ST_UNCHANGED


class Collection:
    def _setup_collection(self) -> None:
        self._backup_again = False
        self._backup_told = ""

    # ==================================================================================
    # Archives
    # ==================================================================================
    def api_archive(self, uids: list) -> dict:
        """Met des morceaux de côté dans « _Archives » : gardés, mais plus dans la bibliothèque. Annulable."""
        from .studio import UserError
        root = self._need_library()
        rels = []
        for t in self.many(uids):
            if getattr(t, "_from_library", False) and files.inside(t.path, root):
                rels.append(os.path.relpath(t.path, root).replace(os.sep, "/"))
        if not rels:
            raise UserError("Choisis des morceaux de ta bibliothèque.")
        n = archive(root, rels, self.log)
        self.load_library()
        self._write_playlists()
        return {"n": n}

    # ==================================================================================
    # Tri éclair
    # ==================================================================================
    def api_flash(self) -> dict:
        """Ce que tu as déjà décidé : uid -> « g » (gardé) ou « x » (mis de côté)."""
        said = marks.get().flash()
        out = {}
        if said:
            for t in self.lib + self.tracks:
                v = said.get(marks.key_of(t.artist, t.title))
                if v:
                    out[t.uid] = v
        return {"seen": out}

    def api_flash_say(self, uid: int, v: str = "", genre: str | None = None, rating: int | None = None, excl: bool | None = None) -> dict:
        """Une décision (« g », « x », ou rien pour l'effacer), avec le style ou les étoiles si tu les as changés.
        Un morceau de la bibliothèque mis de côté ne bouge pas encore : il part dans « _Archives » à la fin."""
        t = self.get(uid)
        lib = getattr(t, "_from_library", False)
        if genre:
            self.api_edit([t.uid], {"genre": genre})
        elif v == "g" and not lib and t.doubt and t.genre and t.genre != self.s.unknown_genre:
            self.api_confirm([t.uid])                                      # (gardé tel quel : le style proposé est le bon)
        if rating is not None:
            self.api_mark([t.uid], rating=rating)
        if not lib and (excl is not None or v == "x"):
            self.api_exclude([t.uid], v == "x" if excl is None else excl)
        marks.get().set_flash(t.artist, t.title, v if v in ("g", "x") else "")
        if v == "g":
            ecoutes.get().seen(t.artist, t.title)
            self.touch(t)
        return {}

    def api_flash_apply(self, uids: list) -> dict:
        """Archive ce que tu as mis de côté, d'un coup (et annulable d'un coup)."""
        ts = self.many(uids)
        names = [(t.artist, t.title) for t in ts]
        r = self.api_archive(uids)
        for a, b in names:
            marks.get().set_flash(a, b, "")
        return r

    # ==================================================================================
    # Remixes
    # ==================================================================================
    def api_remixes(self, uid: int) -> dict:
        from .studio import UserError
        t = self.get(uid)
        if not (t.artist and t.title):
            raise UserError("Il me faut un artiste et un titre pour chercher ses remixes.")
        e = self._enricher()
        k = versions_key(t)
        mine = [x for x in {id(x): x for x in self.lib + [y for y in self.tracks if y.status not in (ST_DONE, ST_DUP_DONE, ST_UNCHANGED)]}.values() if versions_key(x) == k]
        try:
            items = remixes.search(t, e.deezer, e.itunes if self.s.use_itunes else None, mine)
        except ConnectionError as ex:
            raise UserError(str(ex)) from ex
        return {"items": items, "title": remixes.identity.version(t.title)["base"] or t.title, "artist": t.artist}

    # ==================================================================================
    # Playlists importées
    # ==================================================================================
    def _mine(self) -> list:
        """Ta bibliothèque, et ce qui attend d'être rangé."""
        return self.lib + [t for t in self.tracks if t.title and not t.is_video and t.status not in (ST_DONE, ST_DUP_DONE, ST_UNCHANGED)]

    def _list_json(self, x: dict) -> dict:
        items = listes.compare(x["items"], self._mine())
        return {"id": x["id"], "name": x["name"], "url": x["url"], "t": x["t"], "items": items}

    def api_lists(self) -> dict:
        ix = listes.Index(self._mine())
        out = []
        for x in listes.load_all():
            have = sum(1 for i in x["items"] if ix.find(i)[0] == "ok")
            out.append({"id": x["id"], "name": x["name"], "n": len(x["items"]), "have": have, "t": x["t"], "url": bool(x["url"])})
        return {"items": out}

    def api_list(self, id: str) -> dict:                                                      # noqa: A002
        from .studio import UserError
        x = listes.get(id)
        if x is None:
            raise UserError("Cette playlist n'est plus là.")
        return self._list_json(x)

    def api_list_import(self, text: str = "", path: str = "", id: str = "") -> dict:          # noqa: A002
        """Un lien Deezer, une liste collée, ou un fichier. `id` : relire une playlist déjà importée depuis son lien."""
        from .studio import UserError
        old = listes.get(id) if id else None
        text = (old["url"] if old else text or "").strip()
        url = ""
        try:
            if path:
                items, name = listes.read_file(path)
            elif re.match(r"^(?:https?://|www\.)\S+$", text):
                d, http = self._enricher().deezer, self.http()
                d.http.wake()
                http.wake()
                got = listes.deezer_id(text, http)
                if got is None:
                    raise listes.CannotRead(listes.why_not(text))
                items, name = listes.from_deezer(*got, d)
                url = text
            else:
                items, name = listes.read_text(text)
        except listes.CannotRead as e:
            raise UserError(str(e)) from e
        except ConnectionError as e:
            raise UserError(str(e)) from e
        except OSError as e:
            raise UserError(f"Fichier illisible : {e}") from e
        if not items:
            raise UserError("Je n'ai trouvé aucun titre. Écris un titre par ligne : « Artiste - Titre ».")
        x = listes.put({"id": old["id"] if old else "", "name": old["name"] if old else name or f"Playlist du {time.strftime('%d/%m')}", "url": url, "items": items})
        return self._list_json(x)

    def api_list_edit(self, id: str, name: str = "") -> dict:                                 # noqa: A002
        x = listes.get(id)
        if x and name.strip():
            listes.put({**x, "name": name.strip()})
        return {}

    def api_list_delete(self, id: str) -> dict:                                               # noqa: A002
        listes.delete(id)
        return {}

    def api_list_find(self, id: str) -> dict:                                                 # noqa: A002
        """Pochette, extrait et lien de ce qui manque (une liste collée n'en a pas)."""
        from .studio import UserError
        x = listes.get(id)
        if x is None:
            raise UserError("Cette playlist n'est plus là.")
        ix = listes.Index(self._mine())
        todo = [i for i in x["items"] if not i.get("l") and not i.get("no") and ix.find(i)[0] != "ok"][:400]

        def job(job):
            d, done = self._enricher().deezer, [0]

            def one(i: dict) -> None:
                if job.stop.is_set():
                    return
                try:
                    r = remixes.lookup(i["a"], i["t"], d)
                except Exception as e:                                                        # noqa: BLE001
                    log_error("Playlist importée", e)
                    return
                if r:
                    i.update(c=r["c"], p=r["p"], l=r["l"], d=i.get("d") or r["d"])
                elif not d.http.offline:
                    i["no"] = 1
                done[0] += 1
                self.progress(job, done[0], len(todo))
                if done[0] % 8 == 0:
                    self.emit("list", list=self._list_json(x))
            with ThreadPoolExecutor(max_workers=6) as ex:
                list(ex.map(one, todo))
            now = listes.get(id)
            if now is not None:
                listes.put({**x, "name": now["name"]})
                self.emit("list", list=self._list_json(x))
        if todo:
            self.start("liste", "Recherche de ce qui te manque", job)
        return {"n": len(todo)}

    # ==================================================================================
    # Sauvegarde
    # ==================================================================================
    def _backup_note(self, d: dict | None = None) -> dict:
        """Ce qu'on savait de la sauvegarde la dernière fois (son disque est peut-être débranché)."""
        p = data_dir() / "sauvegarde.json"
        if d is not None:
            try:
                p.write_text(json.dumps(d), encoding="utf-8")
            except OSError:
                pass
            return d
        try:
            x = json.loads(p.read_text(encoding="utf-8"))
            return x if isinstance(x, dict) else {}
        except (OSError, ValueError):
            return {}

    def api_backup(self) -> dict:
        s = self.s
        base = sauvegarde.locate(s.backup_dir, s.backup_id) if s.backup_dir else None
        mark = self._backup_note()
        if base is not None and (m := sauvegarde.read_mark(base)):
            mark = self._backup_note({k: m.get(k) for k in ("last", "n", "size", "wrong", "held", "checked", "bad", "id")})
        return {"dir": s.backup_dir, "here": base is not None, "path": str(base or ""), "drive": files.drive(base or s.backup_dir), "auto": s.backup_auto, "days": s.backup_days,
                "stems": s.backup_stems, "free": files.free(base.parent) if base is not None else 0, "running": next((n for n in ("sauvegarde", "controle", "restaurer") if n in self.jobs), ""),
                **{k: mark.get(k) or 0 for k in ("last", "n", "size", "wrong", "held", "checked", "bad")}, "lib": len(self.lib), "root": s.dest_dir}

    def api_backup_choose(self, path: str) -> dict:
        from .studio import UserError
        root = self._need_library()
        d = Path(path)
        if not files.reach(d):
            raise UserError("Ce dossier n'est pas accessible.")
        base = sauvegarde.home(d)
        if files.inside(base, root) or files.inside(root, base):
            raise UserError("Choisis un dossier en dehors de ta bibliothèque, sur un autre disque.")
        self.s.backup_dir, self.s.backup_id = str(d), str(sauvegarde.read_mark(base).get("id") or "")
        self.s.save()
        self._backup_note({})
        self.emit("settings", settings=self.settings_json())
        return {**self.api_backup(), "same": files.same_drive(d, root)}

    def api_backup_run(self, drop: bool | None = None, silent: bool = False) -> dict:
        """Met la sauvegarde à jour. `drop` : retirer aussi ce qui a disparu d'un coup de ta bibliothèque."""
        from .studio import UserError
        root = self._need_library()
        base = sauvegarde.locate(self.s.backup_dir, self.s.backup_id)
        if base is None:
            raise UserError("Le disque de sauvegarde n'est pas branché." if self.s.backup_dir else "Choisis d'abord où sauvegarder.")
        if self.busy():
            raise UserError(f"Un instant : « {self.busy().label} » est en cours.")

        def job(job):
            try:
                r = sauvegarde.run(root, base, lambda a, b, name: self.progress(job, a // 1000, b // 1000, f"Sauvegarde : {name}"), job.stop.is_set, self.s.backup_stems, drop)
            except sauvegarde.Stopped:
                return "Sauvegarde arrêtée. Ce qui est copié est gardé."
            except sauvegarde.CannotSave as e:
                raise UserError(str(e)) from e
            finally:
                self.emit("backup")
            if self.s.backup_id != r["id"]:
                self.s.backup_id = r["id"]
                self.s.save()
            self._backup_note({k: sauvegarde.read_mark(base).get(k) for k in ("last", "n", "size", "wrong", "held", "checked", "bad", "id")})
            self.emit("backup")
            if r["copied"] or r["moved"] or r["aside"]:
                history.note("sauvegarder", f"Sauvegarde : {r['copied']} fichier(s) copié(s)", str(base))
            if r["held"]:
                self.toast(f"{r['held']} morceaux ne sont plus dans ta bibliothèque. Je les garde dans la sauvegarde : regarde dans Outils › Sauvegarde.", "info")
            if silent:
                return ""
            return f"Sauvegarde à jour : {r['copied']} fichier(s) copié(s), {r['n']} en tout" if r["copied"] or r["moved"] else f"Rien de neuf : tes {r['n']} fichiers sont déjà sauvegardés"
        self.start("sauvegarde", "Sauvegarde", job, silent=silent)
        return {}

    def api_backup_check(self) -> dict:
        from .studio import UserError
        root, base = self._need_library(), sauvegarde.locate(self.s.backup_dir, self.s.backup_id)
        if base is None or not (base / "contenu.db").exists():
            raise UserError("Il n'y a pas encore de sauvegarde à vérifier, ou son disque n'est pas branché.")

        def job(job):
            try:
                r = sauvegarde.check(root, base, lambda a, b, name: self.progress(job, a // 1000, b // 1000, f"Vérification : {name}"), job.stop.is_set)
            except sauvegarde.Stopped:
                return ""
            except sauvegarde.CannotSave as e:
                raise UserError(str(e)) from e
            finally:
                self.emit("backup")
            if not r["bad"]:
                return f"Sauvegarde parfaite : {r['n']} fichiers relus, aucun abîmé"
            return f"{r['bad']} copie(s) abîmée(s) : {r['fixed']} réparée(s)" + (f", {len(r['lost'])} à refaire à la prochaine sauvegarde" if r["lost"] else "")
        self.start("controle", "Vérification de la sauvegarde", job)
        return {}

    def api_backup_missing(self) -> dict:
        """Ce qui est dans la sauvegarde et plus chez toi."""
        from .studio import UserError
        base = sauvegarde.locate(self.s.backup_dir, self.s.backup_id)
        if base is None or not (base / "contenu.db").exists():
            raise UserError("Le disque de sauvegarde n'est pas branché, ou il est encore vide.")
        ps = sauvegarde.missing(Path(self.s.dest_dir), base)
        return {"n": len(ps), "items": ps[:300]}

    def api_backup_restore(self) -> dict:
        """Remet ce qui manque dans ta bibliothèque, sans jamais remplacer un fichier présent."""
        from .studio import UserError
        base = sauvegarde.locate(self.s.backup_dir, self.s.backup_id)
        root = Path(self.s.dest_dir) if self.s.dest_dir else None
        if base is None or root is None:
            raise UserError("Le disque de sauvegarde n'est pas branché.")

        def job(job):
            try:
                r = sauvegarde.restore(root, base, None, lambda a, b, name: self.progress(job, a // 1000, b // 1000, f"Restauration : {name}"), job.stop.is_set)
            except sauvegarde.Stopped:
                return "Restauration arrêtée"
            except sauvegarde.CannotSave as e:
                raise UserError(str(e)) from e
            finally:
                self._after_restore(root)
                self.emit("backup")
            history.note("sauvegarder", f"{r['n']} fichier(s) remis depuis la sauvegarde", str(root))
            return f"{r['n']} fichier(s) remis dans ta bibliothèque" + (f", {len(r['wrong'])} impossible(s) à lire" if r["wrong"] else "")
        self.start("restaurer", "Restauration", job)
        return {}

    def _after_restore(self, root: Path) -> None:
        """Les morceaux revenus reprennent leurs infos dans la base de la bibliothèque."""
        from core.library import Library, rows_of
        try:
            base = sauvegarde.locate(self.s.backup_dir, self.s.backup_id)
            db = base / sauvegarde.PREFS / "library.db" if base else None
            if db and db.exists() and files.reach(root):
                lib = Library(root)
                have = {r["path"] for r in lib.all()}
                back = [r for r in rows_of(db) if r["path"] not in have and (root / r["path"]).exists()]
                if back:
                    from core.library import COLUMNS
                    with lib._db() as c:
                        c.executemany(f"INSERT OR IGNORE INTO tracks ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})", [[r.get(k) for k in COLUMNS] for r in back])
        except Exception as e:                                                                # noqa: BLE001
            log_error("Infos des morceaux restaurés", e)
        self.load_library()

    def watch_backup(self) -> None:
        """Toutes les dix minutes : si le disque est là et que c'est le moment, la sauvegarde se fait toute seule."""
        def loop() -> None:
            wait = 150.0
            while not self.closing:
                end = time.monotonic() + wait
                while time.monotonic() < end and not self.closing:
                    time.sleep(1)
                wait = 600.0
                if self.closing:
                    return
                try:
                    self._backup_due()
                except Exception as e:                                                        # noqa: BLE001
                    log_error("Sauvegarde automatique", e)
        threading.Thread(target=loop, daemon=True, name="sauvegarde-auto").start()

    def _backup_due(self) -> bool:
        s = self.s
        if not (s.backup_dir and s.backup_auto and self.lib) or self.busy() or "sauvegarde" in self.jobs or self.away.get(s.dest_dir):
            return False
        if not self._backup_again and time.time() - float(self._backup_note().get("last") or 0) < max(1, s.backup_days) * 86400 - 3600:
            return False
        if sauvegarde.locate(s.backup_dir, s.backup_id) is None:
            return False
        self._backup_again = False
        self.api_backup_run(silent=True)
        return True


def versions_key(t) -> str:
    from core.versions import song_key
    return song_key(t.artist, t.title)
