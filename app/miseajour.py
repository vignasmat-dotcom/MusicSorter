"""Côté application : chercher les nouvelles versions, les préparer sans gêner, et redémarrer quand tu veux."""
from __future__ import annotations

import threading
import time
from pathlib import Path

from core import majour
from core.config import VERSION
from core.errlog import log_error

EVERY = 4 * 3600


class MiseAJour:
    def _setup_update(self) -> None:
        self._up: dict = {"state": "", "version": "", "news": {}, "progress": 0.0, "error": "", "file": "", "heavy": False, "checked": 0.0}
        self._up_offer: dict | None = None
        self._up_ready: Path | None = None                # installateur complet, prêt à lancer
        self._up_lock = threading.Lock()

    def update_json(self) -> dict:
        r = majour.root()
        return {**self._up, "failed": majour.failed(), "installed": r is not None, "channel": bool(majour.channel()), "back": majour.previous(), "auto": self.s.maj_auto}

    def _tell_update(self, **k) -> None:
        self._up.update(k)
        self.emit("update", update=self.update_json())

    def watch_updates(self) -> None:
        """Au démarrage puis de temps en temps. Sans adresse de mise à jour, il ne se passe rien."""
        def loop():
            v = majour.waiting()
            if v:
                self._tell_update(state="prete", version=v)
            time.sleep(12)
            while not self.closing:
                try:
                    if majour.channel() and self._up["state"] not in ("prete", "charge", "fichier"):
                        self.find_update()
                except Exception as e:                    # noqa: BLE001   (pas d'internet : on réessaiera, sans déranger)
                    log_error("Recherche de mise à jour", e)
                end = time.monotonic() + EVERY
                while time.monotonic() < end and not self.closing:
                    time.sleep(5)
        threading.Thread(target=loop, daemon=True, name="mises à jour").start()

    def find_update(self, manual: bool = False) -> dict | None:
        o = majour.look()
        self._up["checked"] = time.time()
        if o is None or (not manual and majour.refused(o["version"])):     # (tu étais revenu en arrière : on ne la remet pas dans ton dos)
            self._tell_update(state="", version="", error="")
            return None
        self._up_offer = o
        self._tell_update(state="dispo", version=o["version"], news=o["news"], heavy=o["heavy"], error="")
        if self.s.maj_auto and majour.root() is not None:
            self.get_update()
        return o

    def get_update(self) -> None:
        """Télécharge et installe à côté. Rien ne change avant le redémarrage."""
        o = self._up_offer
        if o is None or not self._up_lock.acquire(blocking=False):
            return
        try:
            self._tell_update(state="charge", progress=0.0, error="")
            last = [0.0]

            def step(f: float) -> None:
                if time.monotonic() - last[0] > 0.25:
                    last[0] = time.monotonic()
                    self._tell_update(progress=round(f, 3))
            p = majour.fetch(o, step)
            if o["heavy"]:
                self._up_ready = p
            else:
                majour.install(p)
            self._tell_update(state="prete", progress=1.0)
            self.log(f"MusicSorter {o['version']} est prêt" + (" : clique sur « Mise à jour » pour l'installer." if o["heavy"] else " : il s'installe au prochain démarrage."))
        except Exception as e:                            # noqa: BLE001
            log_error("Mise à jour", e)
            self._tell_update(state="dispo", error=str(e) if isinstance(e, majour.BadUpdate) else "le téléchargement a été coupé, je réessaierai")
        finally:
            self._up_lock.release()

    # ------------------------------------------------------------------ depuis l'interface
    def api_update_check(self) -> dict:
        from .studio import UserError
        if not majour.channel():
            raise UserError("Les mises à jour automatiques ne sont pas encore branchées. En attendant, ouvre le fichier .msmaj que tu as reçu.")
        if self._up["state"] in ("charge", "prete"):
            return self.update_json()
        try:
            self.find_update(manual=True)
        except Exception as e:                            # noqa: BLE001
            raise UserError(f"Impossible de vérifier : {e}" if isinstance(e, majour.BadUpdate) else "Impossible de vérifier : pas de connexion au serveur de mises à jour.") from e
        return self.update_json()

    def api_update_get(self) -> dict:
        threading.Thread(target=self.get_update, daemon=True).start()
        return {}

    def api_update_peek(self, path: str) -> dict:
        """Un fichier .msmaj vient d'être ouvert ou déposé : on montre ce qu'il contient avant d'installer."""
        from .studio import UserError
        try:
            d = majour.peek(Path(path))
            if majour.number(d["version"]) <= majour.number(VERSION):
                raise majour.BadUpdate(f"ce fichier contient la version {d['version']}, tu as déjà la {VERSION}")
        except majour.BadUpdate as e:
            raise UserError(f"Mise à jour refusée : {e}.") from e
        self._tell_update(state="fichier", version=d["version"], news=d.get("nouveautes") or {}, file=str(path), error="", heavy=False)
        return self.update_json()

    def api_update_open(self, path: str) -> dict:
        """Double-clic sur un .msmaj dans Windows : la fenêtre ouverte montre la mise à jour, ou dit pourquoi elle est refusée."""
        from .studio import UserError
        try:
            return self.api_update_peek(path)
        except UserError as e:
            self.toast(str(e), "error")
            return {}

    def api_update_file(self, path: str = "") -> dict:
        from .studio import UserError
        try:
            v = majour.install(Path(path or self._up["file"]))
        except (majour.BadUpdate, OSError) as e:
            self._tell_update(state="", file="")
            raise UserError(f"Mise à jour refusée : {e}.") from e
        self._up_ready = None
        self._tell_update(state="prete", version=v, file="", heavy=False)
        return self.update_json()

    def api_update_later(self) -> dict:
        o = self._up_offer if self._up_ready else None                   # (un installateur complet attendait déjà)
        v = o["version"] if o else majour.waiting()
        self._tell_update(state="prete" if v else "", version=v, news=o["news"] if o else {}, heavy=bool(o), file="")
        return {}

    def api_update_restart(self) -> dict:
        """Ferme et rouvre sur la nouvelle version. Le travail est enregistré avant."""
        from .studio import UserError
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours, puis redémarre.")
        try:
            if self._up_ready is not None:
                self.save_work(full=True)
                majour.run_installer(self._up_ready)
            else:
                majour.spawn()
        except (majour.BadUpdate, OSError) as e:
            raise UserError(f"Impossible de redémarrer : {e}. Ferme MusicSorter et rouvre-le.") from e
        self._leave()
        return {}

    def api_update_back(self) -> dict:
        from .studio import UserError
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours.")
        try:
            v = majour.go_back()
            majour.spawn()
        except (majour.BadUpdate, OSError) as e:
            raise UserError(f"Impossible : {e}.") from e
        self._leave()
        return {"version": v}

    def api_quit(self) -> dict:
        """Demandé par l'installateur, pour remplacer les fichiers."""
        self._leave()
        return {}

    def _leave(self) -> None:
        def go():
            time.sleep(0.4)                               # (le temps que la réponse parte)
            self.emit("quit")
            time.sleep(0.2)
            if self.desktop is not None:
                self.desktop.quit()
        threading.Thread(target=go, daemon=True).start()
