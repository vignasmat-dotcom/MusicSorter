"""Autour d'un morceau et d'un artiste : ta note, ceux qui ont le même kick, la radio qui s'enchaîne toute seule, et la fiche d'un artiste."""
from __future__ import annotations

import os
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core import analysis, artists as A, calme, concerts, fiche, kick, listes, marks, memo, radio, structure
from core.errlog import log_error
from core.library import Library
from core.model import ST_ERROR
from core.voisins import Offline, base_of


class Autour:
    # ==================================================================================
    # Ta note sur un morceau
    # ==================================================================================
    def api_note(self, uid: int, text: str = "") -> dict:
        """Gardée pour le morceau lui-même (artiste + titre), comme les étoiles : elle suit le fichier, et tes autres PC."""
        from .studio import UserError
        t, store = self.get(uid), marks.get()
        k = marks.key_of(t.artist, t.title)
        if not k:
            raise UserError("Donne d'abord un titre à ce morceau.")
        if store.set_note(t.artist, t.title, text):
            twins = [x for x in self.lib + self.tracks if marks.key_of(x.artist, x.title) == k]
            self.touch(*twins)
            if self.s.notes_in_comment:
                self._write_notes([x for x in self._writable(twins)[1]])
        return {"note": store.note(t.artist, t.title)}

    def _write_notes(self, ts: list) -> None:
        """Dans le commentaire des fichiers rangés (réglage) : rekordbox et les platines des clubs la montrent."""
        from core import tags

        def write():
            for t in ts:
                try:
                    t._labels_in_comment, t._note_in_comment = self.s.labels_in_comment, self.s.notes_in_comment
                    tags.write_marks(t.path, t)
                    t.size = t.path.stat().st_size
                except Exception as e:                                        # noqa: BLE001
                    log_error(f"Note {t.path}", e)
        if ts:
            threading.Thread(target=write, daemon=True).start()

    # ==================================================================================
    # Même kick
    # ==================================================================================
    def _mute(self) -> list:
        """Ceux dont la grosse caisse n'a pas encore son portrait (rangés par une ancienne version)."""
        return [t for t in self._mine() if not t.thud and t.status != ST_ERROR and 0 < (t.duration or 0) <= analysis.LONG_TRACK and structure.grid_of(t.cues)]

    def _thud(self, t) -> bool:
        """Écoute la grosse caisse d'un morceau, et s'en souvient."""
        k = os.path.normcase(str(t.path))
        if k in self._held:                                                  # (en train d'être déplacé)
            return False
        self._opened[k] = 1
        try:
            key = memo.audio_key(t.path)
            t.thud = memo.get(key).get("thud") or kick.hear(t.path, t.cues, float(t.duration or 0))
            memo.put(key, thud=t.thud)
        except Exception as e:                                                # noqa: BLE001
            if not os.path.exists(t.path):
                return False                                                  # (disque débranché : ce sera pour une autre fois)
            log_error(f"Kick {t.path}", e)
            t.thud = "-"
        finally:
            self._opened.pop(k, None)
        if getattr(t, "_from_library", False) and self.s.dest_dir:
            with self.lock:
                Library(Path(self.s.dest_dir)).update(t.path, thud=t.thud)
        return True

    def _same_kick(self, t) -> dict:
        b = base_of(t.title)
        pool = {x.uid: x for x in self._mine() if x.uid != t.uid and not (b and base_of(x.title) == b)}      # (un autre remix du même titre ne t'apprend rien)
        rows = kick.same(t.thud, [(x.uid, x.thud) for x in pool.values()])

        def at(x) -> float:
            """Là où il tape : son premier drop."""
            return round(next((float(c["pos"]) for c in x.cues or [] if structure.kind_of(c) == "drop"), (x.duration or 0) * 0.35), 2)
        return {"shape": kick.shape(t.thud), "heard": bool(kick.shape(t.thud)), "at": at(t), "less": len(self._mute()),
                "items": [{"uid": u, "near": n, "shape": kick.shape(pool[u].thud), "at": at(pool[u])} for u, n in rows]}

    def api_kicks(self, uid: int, listen: bool = True) -> dict:
        """Ceux de ta musique qui tapent pareil. `listen` : écouter derrière ceux qui n'ont pas encore de portrait."""
        t = self.get(uid)
        if not t.thud and (listen or memo.get(memo.audio_key(t.path)).get("thud")):
            self._thud(t)
        todo = [x for x in self._mute() if x.uid != t.uid] if listen else []
        if todo and "kicks" not in self.jobs:
            def job(job):
                done, last = [0], [time.time()]

                def one(x):
                    if job.stop.is_set():
                        return
                    self._thud(x)
                    done[0] += 1
                    self.progress(job, done[0], len(todo))
                    if time.time() - last[0] > 2.5:
                        last[0] = time.time()
                        self.emit("kicks")
                with ThreadPoolExecutor(max_workers=calme.few()) as ex:
                    list(ex.map(one, todo))
                self.emit("kicks")
                return ""
            self.start("kicks", "J'écoute tes kicks", job, silent=True)
        return self._same_kick(t)

    # ==================================================================================
    # La radio sans fin
    # ==================================================================================
    def api_radio(self, seed: int, now: int = 0, played: list | None = None, n: int = 10) -> dict:
        """Les prochains morceaux, du départ `seed` et de celui qui joue (`now`)."""
        s = self.get(seed)
        cur = self.by_uid.get(int(now or 0)) or s
        pool = [t for t in self.pool() if 45 <= (t.duration or 0) <= analysis.LONG_TRACK and not (getattr(t, "_absent", False))]
        return {"items": radio.following(s, cur, pool, [int(u) for u in played or []], max(1, min(30, int(n))))}

    # ==================================================================================
    # La fiche d'un artiste
    # ==================================================================================
    def _counts(self) -> dict[str, int]:
        return Counter(k for t in self._mine() for k in {A.key(n) for n in A.split(t.artist or "")})

    def api_artist(self, name: str) -> dict:
        """Ce qu'on trouve en ligne sur lui, morceau par morceau (évènement « artist »). Ce que tu as de lui, la page le sait déjà."""
        name = " ".join(str(name or "").split())[:120]
        town = self._town()
        out = {"name": name, "online": bool(self.s.online_lookup and name), "key": bool(self.s.ticketmaster_key), "town": town[0] if town else ""}
        if not out["online"]:
            return out
        self.cancel("artiste", 3)
        self.http().wake()

        def job(job):
            tell = lambda **k: None if job.stop.is_set() else self.emit("artist", name=name, **k)          # noqa: E731
            dz = self.seeker.deezer
            try:
                me = fiche.who(name, dz)
            except Offline as e:
                return tell(why=str(e), done=True) or ""
            if me is None:
                tell(why="Deezer ne connaît pas ce nom : je montre ce que tu as de lui.", top=[], out=[], kin=[])
            else:
                tell(me=me)
                ix, have = listes.Index(self._mine()), self._counts()

                def part(k, f):
                    try:
                        tell(**{k: f()})
                    except Exception as e:                                    # noqa: BLE001  (un site qui répond mal ne vide pas la fiche)
                        log_error(f"Fiche d'artiste, {k}", e)
                        tell(**{k: []})
                with ThreadPoolExecutor(max_workers=3) as ex:
                    for k, f in (("top", lambda: fiche.hits(me["id"], dz, ix.find)), ("out", lambda: fiche.releases(me["id"], me["name"], dz)), ("kin", lambda: fiche.kin(me["id"], dz, have))):
                        ex.submit(part, k, f)
            if self.s.ticketmaster_key and not job.stop.is_set():
                try:
                    tell(gigs=fiche.dates(name, self.agenda(), self.s.ticketmaster_key, town))
                except (concerts.Refused, ConnectionError) as e:
                    tell(gigs=[], gigsWhy=str(e))
            tell(done=True)
            return ""
        self.start("artiste", "Fiche d'artiste", job, silent=True)
        return out

    def api_artist_stop(self) -> dict:
        self.cancel("artiste")
        return {}
