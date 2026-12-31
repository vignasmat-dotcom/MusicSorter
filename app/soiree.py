"""Soirée : tes écoutes, ton année en images, le plein écran et les ampoules au rythme de la musique."""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path

from core import ampoules, annee, ecoutes, marks, smart
from core.config import APP_NAME, data_dir
from core.errlog import log_error
from core.library import Library
from core.textutil import safe_component


def pictures() -> Path:
    """Le vrai dossier « Images » de Windows (il est parfois dans OneDrive)."""
    if os.name == "nt":
        try:
            import ctypes
            import uuid
            guid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("{33E28130-4E1E-4676-835A-98395C3BC3BB}").bytes_le)
            out = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0:
                p = Path(out.value or "")
                ctypes.windll.ole32.CoTaskMemFree(out)
                if p.is_dir():
                    return p
        except Exception as e:                                            # noqa: BLE001
            log_error("Dossier Images", e)
    p = Path.home() / "Pictures"
    return p if p.is_dir() else Path.home()


class Soiree:
    def _setup_party(self) -> None:
        self._lamps = ampoules.load()
        self._show: ampoules.Show | None = None
        self._show_lock = threading.RLock()
        self._score: tuple = ("", None)                                   # ce qui joue : (nom, ses temps)

    # ==================================================================================
    # Écoutes
    # ==================================================================================
    def plays_of(self, t) -> tuple[int, float]:
        """(écoutes, dernière), avec celles que rekordbox a comptées."""
        n, last = ecoutes.get().of(t.artist, t.title)
        rb = t.rb or {}
        try:
            n = max(n, int(float(rb.get("PlayCount") or 0)))
        except (TypeError, ValueError):
            pass
        if not last and n and re.match(r"\d{4}-\d\d-\d\d", str(rb.get("LastPlayed") or "")):
            try:
                last = time.mktime(time.strptime(str(rb["LastPlayed"])[:10], "%Y-%m-%d"))
            except (ValueError, OverflowError):
                pass
        return n, last

    def api_play_note(self, items: list) -> dict:
        """[[morceau, secondes écoutées, écoute complète ?], …]"""
        for uid, sec, count in items or []:
            t = self.by_uid.get(int(uid))
            if t is not None and ecoutes.get().note(t.artist, t.title, sec, bool(count)) and count:
                self.touch(*[x for x in self.lib + self.tracks if x is t or marks.key_of(x.artist, x.title) == marks.key_of(t.artist, t.title)])
                if any(r.get("f") == "plays" for p in smart.load_all() for r in p.get("rules") or []):
                    self.emit("playlists", items=self._playlists())
        return {}

    def api_play_seen(self, uids: list) -> dict:
        """« Je le connais » : il sort de la liste des oubliés."""
        ts = self.many(uids)
        for t in ts:
            ecoutes.get().seen(t.artist, t.title)
        self.touch(*ts)
        return {"n": len(ts)}

    # ==================================================================================
    # Ton année
    # ==================================================================================
    def api_year(self, year: int = 0) -> dict:
        root = self._need_library()
        lib = Library(root)
        annee.rel_paths(self.lib, root)
        arrived = annee.arrivals(self.lib, lib.all(), annee.sources_of(lib))
        ys, now = annee.years(arrived), time.localtime()
        y = int(year) or (now.tm_year - 1 if now.tm_mon == 1 and now.tm_year - 1 in ys else now.tm_year)
        return {**annee.recap(self.lib, y, arrived, ecoutes.get()), "years": [x for x in ys if x > 1990][:12], "since": ecoutes.get().since}

    def api_images_keep(self, files: list, folder: str = "", names: list | None = None) -> dict:
        """Range des images dessinées par la page dans ton dossier Images."""
        from .studio import UserError
        box = data_dir() / "depot"
        out = pictures() / safe_component(folder or APP_NAME)
        done = []
        try:
            out.mkdir(parents=True, exist_ok=True)
            for i, f in enumerate(files or []):
                src = Path(f)
                if src.parent != box or not src.is_file():
                    continue
                name = safe_component(Path((names or [])[i] if names and i < len(names) else src.name).stem) + src.suffix.lower()
                dst = out / name
                dst.write_bytes(src.read_bytes())
                src.unlink(missing_ok=True)
                done.append(str(dst))
        except OSError as e:
            raise UserError(f"Impossible d'enregistrer les images : {e}") from e
        if not done:
            raise UserError("Aucune image à enregistrer.")
        return {"path": str(out), "files": done}

    # ==================================================================================
    # Ampoules
    # ==================================================================================
    def lamps_json(self) -> dict:
        d = self._lamps
        return {"lamps": [{"mac": x.mac, "name": x.name, "ip": x.ip, "on": x.on, "ok": x.ok, "color": x.color, "locked": x.locked} for x in d["lamps"]],
                "live": self._show is not None, "mode": d["mode"], "pal": d["pal"], "power": round(d["power"], 2), "delay": round(d["delay"], 2),
                "key": bool(self.s.wiz_key), "bad": self._bad_key()}

    def _bad_key(self) -> bool:
        return bool(self.s.wiz_key) and any(x.locked for x in self._lamps["lamps"])

    def _tell_lamps(self) -> None:
        self.emit("lamps", lamps=self.lamps_json())

    def _keep_lamps(self) -> dict:
        ampoules.save(self._lamps)
        self._tell_lamps()
        return self.lamps_json()

    def api_lamps(self) -> dict:
        return self.lamps_json()

    def api_lamps_find(self) -> dict:
        """Cherche les ampoules du réseau (quelques secondes)."""
        live = self._show is not None
        if live:
            self.api_lamps_live(False)
        self._lamps["lamps"] = ampoules.merge(self._lamps["lamps"], ampoules.find(known=[x.ip for x in self._lamps["lamps"]]))
        r = self._keep_lamps()
        if live:
            self.api_lamps_live(True)
        return r

    def api_lamps_test(self, mac: str) -> dict:
        x = next((x for x in self._lamps["lamps"] if x.mac == mac), None)
        ok = bool(x) and ampoules.blink(x, self.s.wiz_key)
        self._keep_lamps()
        return {"ok": ok, "locked": bool(x and x.locked)}

    def api_lamps_set(self, changes: dict) -> dict:
        """Réglages du spectacle, et par ampoule : {"mac": …, "on": …, "name": …}"""
        d, again = self._lamps, False
        c = changes or {}
        if c.get("mode") in ampoules.MODES:
            d["mode"] = c["mode"]
        if c.get("pal") in (*ampoules.PALETTES, "style", "pochette"):
            d["pal"] = c["pal"]
        if "power" in c:
            d["power"] = min(1.0, max(0.1, float(c["power"] or 0)))
        if "delay" in c:
            d["delay"] = min(1.0, max(-0.5, float(c["delay"] or 0)))
        for x in d["lamps"]:
            if x.mac == c.get("mac"):
                again = "on" in c and bool(c["on"]) != x.on
                x.on = bool(c.get("on", x.on))
                x.name = str(c.get("name") or x.name).strip()[:40]
        if c.get("forget"):
            d["lamps"] = [x for x in d["lamps"] if x.mac != c["forget"]]
            again = True
        with self._show_lock:
            if self._show is not None:
                self._show.tune(mode=d["mode"], pal=d["pal"], power=d["power"], delay=d["delay"])
        if again and self._show is not None:
            self.api_lamps_live(False)
            self.api_lamps_live(True)
        return self._keep_lamps()

    def api_lamps_live(self, on: bool = True) -> dict:
        """Les ampoules suivent la musique, ou reviennent comme avant."""
        from .studio import UserError
        with self._show_lock:
            old, self._show = self._show, None
            if old is not None:
                old.stop()
            if on:
                mine = [x for x in self._lamps["lamps"] if x.on]
                if not mine:
                    raise UserError("Cherche d'abord tes ampoules, et coches-en au moins une.")
                d = self._lamps
                show = ampoules.Show(mine, self.s.wiz_key, d["mode"], d["pal"], d["power"], d["delay"], on_change=self._tell_lamps).start()
                if not show.states and not any(x.ok for x in mine):
                    show.stop()
                    self._tell_lamps()
                    raise UserError("Aucune ampoule ne répond. Sont-elles allumées à l'interrupteur, et sur le même réseau que ce PC ?")
                if old is not None:
                    show.follow(old.score, old.now() + old.delay * old.rate, old.playing, old.colors, old.rate)
                self._show = show
        return self._keep_lamps()

    def api_lamps_follow(self, name: str = "", uid: int = 0, pos: float = 0.0, playing: bool = False, colors: list | None = None, rate: float = 1.0) -> dict:
        """Ce qui joue, et où on en est. `name` : « mix:… » pour un mix, sinon le morceau `uid`."""
        show = self._show
        if show is None:
            return {"live": False}
        k = f"{name}|{uid}"
        t = self.by_uid.get(int(uid or 0))
        if t is not None:
            k += f"|{len(t.cues or [])}|{t.bpm}"
        if self._score[0] != k:
            m = self.mixes.get(name[4:]) if name.startswith("mix:") else None
            self._score = (k, ampoules.Score.of_mix(m.describe()) if m is not None else ampoules.Score.of_track(t.duration, t.cues) if t is not None
                           else ampoules.Score([ampoules.Part(0.0, 1e9)]))
        show.follow(self._score[1], pos, playing, colors, rate)
        return {"live": True}

    def api_lamps_key(self, path: str = "") -> dict:
        """Clé locale des ampoules récentes, lue dans le fichier exporté par l'appli WiZ. Elle ne quitte pas ce PC."""
        from .studio import UserError
        key = ""
        if path:
            try:
                key = ampoules.read_key(path)
            except OSError as e:
                raise UserError(f"Fichier illisible : {e}") from e
            if not key:
                raise UserError("Je ne trouve pas la clé dans ce fichier. C'est bien celui que l'appli WiZ a exporté ?")
        self.s.wiz_key = key
        self.s.save()
        self.emit("settings", settings=self.settings_json())
        for x in self._lamps["lamps"]:
            x.locked = False
        if self._show is not None:
            self.api_lamps_live(False)
            self.api_lamps_live(True)
        return self._keep_lamps()

    def _close_party(self) -> None:
        with self._show_lock:
            if self._show is not None:
                self._show.stop()
                self._show = None
        ecoutes.get().save()
