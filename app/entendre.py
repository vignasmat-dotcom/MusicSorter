"""Entendre : « C'est quoi ce morceau ? » (micro, ou ce que joue le PC) et la tracklist d'un mix. On cherche d'abord dans ta musique,
sans rien envoyer ; puis en ligne chez AudD, seulement avec ta clé."""
from __future__ import annotations

import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from core import analysis, calme, empreinte, entendus, listes, media, memo, remixes, tracklist, waves
from core.annuaire import Annuaire
from core.empreinte import FPS, SR
from core.errlog import log_error
from core.marks import key_of
from core.model import ST_ERROR

IDLE = 600                       # secondes sans servir avant de rendre la mémoire
PLAIN = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".flac": "audio/flac", ".ogg": "audio/ogg", ".opus": "audio/ogg", ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".m4v": "audio/mp4",
         ".mov": "audio/mp4", ".webm": "audio/webm"}           # ce que la fenêtre sait lire toute seule


class Ear:
    """Ce que le micro a entendu jusqu'ici, et ce qu'on en a tiré."""
    # à ces moments-là, on compare avec ta musique. La part du son qui doit venir du morceau pour en être sûr baisse avec le temps
    # (mesuré sur de vrais morceaux dans le bruit d'une salle : aucun faux à ces seuils)
    AT, NEED, MAYBE = (4.0, 6.5, 9.0, 12.0, 15.0, 18.0, 22.0), (0.28, 0.22, 0.2, 0.19, 0.17, 0.155, 0.145), 0.11

    def __init__(self, rate: int, src: str):
        self.id, self.rate, self.src = uuid.uuid4().hex[:12], int(rate), src
        self.parts: list[np.ndarray] = []
        self.n = self.step = 0
        self.state, self.best, self.quiet, self.t = "listen", None, False, time.time()
        self.seen: list = []                                              # le morceau proposé à chaque essai, et où il en était au début de l'écoute

    def again(self, uid, start: float) -> bool:
        """Ce morceau revient, au même endroit : un hasard ne fait pas ça."""
        return sum(u == uid and abs(s - start) < 1.5 for u, s in self.seen) > 1

    def end(self) -> None:
        self.state = "maybe" if self.best and self.again(self.best["uid"], self.best["at0"]) else "none"

    @property
    def sec(self) -> float:
        return self.n / self.rate

    def add(self, raw: bytes) -> None:
        y = np.frombuffer(raw[:len(raw) // 2 * 2], "<i2").astype(np.float32) / 32768
        self.parts.append(y)
        self.n += len(y)

    def sound(self) -> np.ndarray:
        y = np.concatenate(self.parts) if self.parts else np.zeros(0, np.float32)
        self.parts = [y]
        return y


class Entendre:
    def _setup_hear(self) -> None:
        self._book: Annuaire | None = None                                 # ta musique, prête à être reconnue
        self._book_sig, self._book_keys, self._book_less, self._book_used = 0, {}, [], 0.0
        self._book_mute: set = set()                                       # les fichiers illisibles : on ne réessaie pas à chaque fois
        self._book_lock, self._book_end = threading.RLock(), None
        self._ear: Ear | None = None
        self._ear_lock = threading.Lock()

    # ==================================================================================
    # Ta musique, prête à être reconnue
    # ==================================================================================
    def _hearable(self) -> list:
        """Ta bibliothèque, et ce qui attend d'être rangé. Les mix entiers n'en font pas partie."""
        seen, out = set(), []
        for t in self.lib + self.tracks:
            k = os.path.normcase(str(t.path))
            if k not in seen and not t.is_video and 15 < (t.duration or 0) < 1500 and t.status != ST_ERROR:
                seen.add(k)
                out.append(t)
        return out

    @staticmethod
    def _sign(ts: list) -> int:
        return hash(tuple((t.uid, str(t.path), t.size, int(t.mtime or 0), round(t.bpm or 0, 1)) for t in ts))

    def _open_book(self, tell=lambda i, n: None) -> Annuaire:
        """L'annuaire de ta musique d'aujourd'hui. Les morceaux dont on n'a pas encore l'empreinte sont notés à part."""
        with self._book_lock:
            ts = self._hearable()
            sig = self._sign(ts)
            if self._book is None or self._book_sig != sig:
                def one(t):
                    k = memo.audio_key(t.path)
                    return t, k, empreinte.load(k)
                songs, keys, less = [], {}, []
                with ThreadPoolExecutor(max_workers=6) as ex:
                    for i, (t, k, p) in enumerate(ex.map(one, ts)):
                        keys[t.uid] = k
                        if p is None:
                            if k not in self._book_mute:
                                less.append(t)
                        else:
                            songs.append((t.uid, p, t.bpm or 0))
                        if i % 100 == 0:
                            tell(i, len(ts))
                self._book = Annuaire(songs)
                self._book_sig, self._book_keys, self._book_less = sig, keys, less
            self._book_used = time.time()
            self._shut_later()
            return self._book

    def _shut_later(self) -> None:
        if self._book_end is not None:                                     # (un seul réveil à la fois)
            return

        def shut():
            with self._book_lock:
                self._book_end = None
                if self._book is None or self.closing:
                    return
                if time.time() - self._book_used > IDLE - 5 and "tracklist" not in self.jobs:
                    self._book = None
                else:
                    self._shut_later()
        self._book_end = threading.Timer(IDLE, shut)
        self._book_end.daemon = True
        self._book_end.start()

    def _prints(self, uid) -> np.ndarray | None:
        return empreinte.load(self._book_keys.get(uid) or "")

    def api_hear_ready(self) -> dict:
        """Prépare ta musique, puis prend l'empreinte des morceaux qui n'en ont pas encore. Rend la main tout de suite, et ne refait
        rien si tout est prêt."""
        ts = self._hearable()
        if "annuaire" not in self.jobs and (self._book is None or self._book_less or self._book_sig != self._sign(ts)):
            def job(job):
                self._open_book(lambda i, n: self.progress(job, i, n, "Je prépare ta musique"))
                less = list(self._book_less)
                self.emit("hear", ready=self._book.n, less=len(less))
                done, lock = [0], threading.Lock()

                def one(t) -> None:
                    if job.stop.is_set() or self.closing:
                        return
                    k = self._book_keys.get(t.uid) or ""
                    try:
                        empreinte.of_file(t.path, k)
                    except (analysis.AnalysisError, OSError):
                        self._book_mute.add(k)
                    with lock:
                        done[0] += 1
                    self.progress(job, done[0], len(less), "J'apprends à reconnaître tes morceaux")
                if less:
                    with calme.quiet(), ThreadPoolExecutor(max_workers=calme.few()) as ex:
                        list(ex.map(one, less))
                    with self._book_lock:
                        self._book_sig = 0                                 # (relu avec les nouvelles empreintes)
                    self._open_book()
                    self.emit("hear", ready=self._book.n, less=len(self._book_less))
                return ""
            self.start("annuaire", "Je prépare ta musique", job, silent=True)
        audd = self.seeker.audd
        return {"n": len(ts), "ready": self._book.n if self._book else 0, "less": len(self._book_less) if self._book else 0, "online": audd.available, "why": self._why_not(),
                "key": bool(self.s.audd_token)}

    def _why_not(self) -> str:
        """Pourquoi la recherche en ligne ne peut pas se faire ("" : elle peut, ou il manque la clé)."""
        a = self.seeker.audd
        return a.why or (f"J'ai déjà fait {a.PER_RUN} recherches depuis l'ouverture : relance MusicSorter pour continuer." if a.token and a.used >= a.PER_RUN else "")

    # ==================================================================================
    # C'est quoi ce morceau ?
    # ==================================================================================
    def api_hear_start(self, rate: int, src: str = "micro") -> dict:
        with self._ear_lock:
            self._ear = Ear(rate, "pc" if src == "pc" else "micro")
            return {"id": self._ear.id}

    def hear_feed(self, id: str, raw: bytes) -> dict:                                         # noqa: A002
        """Un paquet de son du micro (16 bits, mono). Rend où on en est."""
        e = self._ear
        if e is None or e.id != id:
            return {"state": "off"}
        with self._ear_lock:
            e.add(raw)
            if e.state == "listen" and e.step < len(Ear.AT) and e.sec >= Ear.AT[e.step]:
                while e.step < len(Ear.AT) and e.sec >= Ear.AT[e.step]:
                    e.step += 1
                try:
                    self._hear_try(e)
                except Exception as x:                                                        # noqa: BLE001
                    log_error("Écoute du micro", x)
                if e.state == "listen" and e.step >= len(Ear.AT):
                    e.end()
                if e.state in ("found", "maybe"):
                    t = self.by_uid.get(e.best["uid"])
                    if t is not None and e.state == "found":
                        self._heard(t.artist, t.title or Path(t.path).stem, e.src, "toi")
            return {"state": e.state, "sec": round(e.sec, 1), "quiet": e.quiet, "best": e.best}

    def _hear_try(self, e: Ear) -> None:
        y = e.sound()
        last = y[-3 * e.rate:]
        e.quiet = float(np.sqrt(np.mean(last ** 2))) < 0.0015 if len(last) else True
        if e.quiet:
            return
        z = analysis.resample(y, e.rate, SR)
        pts, sec = empreinte.points(z, SR), len(z) / SR
        clip = pts[pts[:, 0] >= max(0.0, sec - 13) * FPS]
        r = self._open_book().ask(clip, analysis.tempo(z[-16 * SR:], SR) if sec >= 11 else 0.0, deep=sec >= 8)
        if r is None or not r.maybe:
            return
        p = self._prints(r.key)
        if p is None:
            return
        h = tracklist.follow(tracklist._Trail(p), pts, clip[0, 0] / FPS, r.at, r.speed, r.pitched)
        if h is None:
            return
        part, start = len(h.mine) / max(1, len(pts)), h.at - h.start * h.speed                # (il doit tenir tout le long, pas un instant)
        if part < Ear.MAYBE:
            return
        e.seen.append((r.key, start))
        if e.best is not None and part < e.best["share"] and r.key != e.best["uid"]:
            return
        e.best = {"uid": r.key, "at": round(start + sec * h.speed, 2), "speed": round(h.speed, 4), "share": round(part, 3), "at0": start}
        if part >= float(np.interp(sec, Ear.AT, Ear.NEED)):
            e.state = "found"

    def api_hear_stop(self, id: str) -> dict:                                                 # noqa: A002
        """Tu as arrêté d'écouter : on répond avec ce qu'on a."""
        e = self._ear
        if e is None or e.id != id:
            return {"state": "off"}
        with self._ear_lock:
            if e.state == "listen":
                if e.sec >= 3:
                    self._hear_try(e)
                if e.state == "listen":
                    e.end()
            return {"state": e.state, "sec": round(e.sec, 1), "quiet": e.quiet, "best": e.best}

    def api_hear_online(self, id: str) -> dict:                                               # noqa: A002
        """Le même son, demandé à AudD (douze secondes, un essai de ta clé)."""
        from .studio import UserError
        e, enr = self._ear, self.seeker
        if e is None or e.id != id or e.sec < 3:
            raise UserError("Je n'ai plus ce son : réécoute-le.")
        if not enr.audd.available:
            raise UserError(self._why_not() or "Il me faut une clé AudD pour chercher en ligne.")
        enr.audd.http.wake()
        m, went = enr.audd.ask(e.sound()[-12 * e.rate:], e.rate)
        if m is None:
            if not went:
                raise UserError(enr.audd.why or "AudD ne répond pas : réessaie dans un instant.")
            return {"found": None}
        return {"found": self._heard_json(self._heard(m.artist, m.title, e.src, "AudD", m))}

    def _heard(self, artist: str, title: str, src: str, by: str, m=None) -> dict:
        """Gardé dans « Ce que tu as entendu » (une seule fois si c'est le même, tout de suite après)."""
        s = entendus.shelf("entendus")
        k = key_of(artist, title)
        if s.items and s.items[0].get("k") == k and time.time() - s.items[0]["t"] < 600:
            return s.items[0]
        x = {"k": k, "a": artist, "b": title, "src": src, "by": by}
        if m is not None:
            x.update(self._facts(m))
        s.put(x)
        self.emit("heard")
        return x

    @staticmethod
    def _facts(m) -> dict:
        x = {"c": m.thumb or (m.cover_urls[0] if m.cover_urls else ""), "p": m.preview, "l": m.link, "d": int(m.duration or 0), "y": m.year, "lb": m.label}
        return {k: v for k, v in x.items() if v}

    def _heard_json(self, x: dict, find=None, ix=None) -> dict:
        find, ix = find or self._set_finder(), ix or listes.Index(self._mine())
        t = find({"k": x["k"], "p": x.get("path") or ""})
        st, ts = ("ok", [t]) if t is not None else ix.find({"a": x["a"], "t": x["b"], "d": x.get("d") or 0})
        return {"id": x["id"], "t": x["t"], "artist": x["a"], "title": x["b"], "src": x.get("src") or "", "by": x.get("by") or "", "cover": x.get("c") or "", "preview": x.get("p") or "",
                "link": x.get("l") or "", "dur": x.get("d") or 0, "year": x.get("y") or "", "label": x.get("lb") or "", "st": st, "uids": [y.uid for y in ts[:3]]}

    def api_hear_list(self) -> dict:
        s = entendus.shelf("entendus")
        find, ix = (self._set_finder(), listes.Index(self._mine())) if s.items else (None, None)
        return {"items": [self._heard_json(x, find, ix) for x in s.items]}

    def api_hear_drop(self, id: str) -> dict:                                                # noqa: A002
        entendus.shelf("entendus").drop(id)
        return self.api_hear_list()

    # ==================================================================================
    # La tracklist d'un mix
    # ==================================================================================
    def api_tl_start(self, path: str = "", again: bool = False, uid: int = 0) -> dict:
        """Retrouve les morceaux d'un mix, d'un set ou d'une vidéo. `uid` : un long fichier déjà dans la liste."""
        from .studio import UserError
        t = self.by_uid.get(uid) if uid else None
        f = Path(t.path if t is not None else path)
        if not f.is_file():
            raise UserError("Ce fichier n'existe plus.")
        if not media.available():
            raise UserError(media.why_unavailable())
        st, s = f.stat(), entendus.shelf("tracklists")
        old = next((x for x in s.items if os.path.normcase(x["f"]) == os.path.normcase(str(f)) and x["size"] == st.st_size), None)
        if old is not None and not again:
            return {"id": old["id"], "old": True}
        x = {"id": old["id"] if old else uuid.uuid4().hex[:12], "f": str(f), "size": st.st_size, "name": old["name"] if old else f.stem}

        def job(job):
            def reading(sec):
                self.progress(job, min(24, sec / (total or 3600) * 24), 100, "Je lis le mix")
            total = media.probe(f).get("duration") or 0
            try:
                mix = tracklist.open_mix(f, job.stop.is_set, reading)
            except tracklist.Unreadable as e:
                raise UserError(f"« {f.name} » : {e}") from e
            try:
                if job.stop.is_set():
                    return ""
                self.progress(job, 24, 100, "Je prépare ta musique")
                book = self._open_book()
                seen = [0]

                def tell(part, hits):
                    self._book_used = time.time()
                    self.progress(job, 25 + 74 * min(1, part), 100, "Je cherche dans ta musique")
                    if len(hits) != seen[0]:
                        seen[0] = len(hits)
                        self.emit("tl", id=x["id"], part=round(part, 3), n=len(hits))
                hits = tracklist.find(mix, book, self._prints, job.stop.is_set, tell)
                if sum(h.long for h in hits) < 0.15 * mix.dur and not job.stop.is_set():       # filmé au téléphone, dans le bruit ?
                    more = tracklist.find(mix, book, self._prints, job.stop.is_set, tell, noisy=True)
                    hits = tracklist.tidy(hits + [h for h in more if all(h.key != g.key for g in hits)], True)
                if job.stop.is_set() and not hits:
                    return ""
                rows = []
                for h in hits:
                    t = self.by_uid.get(h.key)
                    if t is None:
                        continue
                    rows.append({"s": round(h.start, 1), "e": round(h.end, 1), "a": t.artist or "", "b": t.title or Path(t.path).stem, "k": key_of(t.artist, t.title), "p": str(t.path),
                                 "at": round(h.at, 2), "x": round(h.speed, 4), "q": round(float(h.share), 2), "sure": bool(h.sure), "by": "toi"})
                mine = [r for r in (old or {}).get("rows") or [] if r["by"] != "toi" and not any(r["s"] < y["e"] and y["s"] < r["e"] - 5 for y in rows)]
                x.update(d=round(mix.dur, 1), rows=sorted(rows + mine, key=lambda r: r["s"]), less=len(self._book_less))
                waves.save("lu-" + x["id"], mix.wave)
                s.put(x)
            finally:
                mix.close()
            self.emit("tl", id=x["id"], done=True, n=len(x["rows"]))
            return ""
        self.start("tracklist", f"Tracklist de « {f.stem} »", job)
        return {"id": x["id"]}

    def _tl(self, id: str) -> dict:                                                           # noqa: A002
        from .studio import UserError
        x = entendus.shelf("tracklists").get(id)
        if x is None:
            raise UserError("Cette tracklist n'est plus là.")
        return x

    def _tl_json(self, x: dict, full: bool = True) -> dict:
        find = self._set_finder()
        rows = []
        for r in x["rows"]:
            t = find({"k": r["k"], "p": r.get("p") or ""})
            rows.append({"s": r["s"], "e": r["e"], "artist": r["a"], "title": r["b"], "uid": t.uid if t is not None else 0, "at": r.get("at") or 0, "speed": r.get("x") or 1, "sure": r.get("sure", True),
                         "by": r["by"], "cover": r.get("c") or "", "preview": r.get("pv") or "", "link": r.get("l") or "", "dur": r.get("d") or 0})
        gaps = [[round(a, 1), round(b, 1)] for a, b in tracklist._gaps([(r["s"], r["e"]) for r in x["rows"]], x["d"]) if b - a >= min(tracklist.HOLE, x["d"] * 0.5)]
        f = Path(x["f"])
        out = {"id": x["id"], "t": x["t"], "less": x.get("less") or 0, "title": x["name"], "path": x["f"], "file": f.name, "here": f.is_file(), "d": x["d"], "n": len(rows), "gaps": gaps,
               "covers": [r["uid"] for r in rows if r["uid"]][:5]}
        if full:
            out["rows"] = rows
            out["tries"] = [self._tries(a, b) for a, b in gaps]
        return out

    def api_tls(self) -> dict:
        return {"items": [self._tl_json(x, False) for x in entendus.shelf("tracklists").items]}

    def api_tl(self, id: str) -> dict:                                                        # noqa: A002
        return self._tl_json(self._tl(id))

    def _tl_put(self, x: dict, row: dict | None = None, drop: float | None = None) -> dict:
        """Ajoute ou enlève un morceau. Une ligne au même endroit est remplacée."""
        rows = [r for r in x["rows"] if (drop is None or abs(r["s"] - drop) > 0.05) and (row is None or abs(r["s"] - row["s"]) > 0.05)]
        x["rows"] = sorted(rows + ([row] if row else []), key=lambda r: r["s"])
        entendus.shelf("tracklists").save()
        return x

    def api_tl_name(self, id: str, s: float, e: float, text: str) -> dict:                    # noqa: A002
        """Écrit toi-même le nom d'un passage (« Artiste - Titre »)."""
        from .studio import UserError
        got = listes.line(text.strip()) if text.strip() else None
        if not got or not got.get("t"):
            raise UserError("Écris « Artiste - Titre ».")
        x = self._tl(id)
        old = next((r for r in x["rows"] if abs(r["s"] - s) < 0.05), {})
        row = {**{k: v for k, v in old.items() if k in ("at", "x")}, "s": round(float(s), 1), "e": round(float(e), 1), "a": got.get("a") or "", "b": got["t"], "k": key_of(got.get("a") or "", got["t"]), "by": "main"}
        return self._tl_json(self._tl_put(x, row))

    def api_tl_edit(self, id: str, name: str | None = None, drop: float | None = None, start: list | None = None) -> dict:      # noqa: A002
        """Renommer la tracklist, enlever une ligne, ou déplacer le début d'un morceau ([ancien, nouveau])."""
        x = self._tl(id)
        if name is not None and name.strip():
            x["name"] = name.strip()[:120]
        if start:
            r = next((r for r in x["rows"] if abs(r["s"] - start[0]) < 0.05), None)
            if r is not None:
                new = round(min(max(0.0, float(start[1])), r["e"] - 1), 1)
                r["at"] = round((r.get("at") or 0) + (new - r["s"]) * (r.get("x") or 1), 2)
                r["s"] = new
        return self._tl_json(self._tl_put(x, drop=drop))

    def api_tl_delete(self, id: str) -> dict:                                                 # noqa: A002
        entendus.shelf("tracklists").drop(id)
        return self.api_tls()

    @staticmethod
    def _tries(a: float, b: float) -> int:
        """Combien d'essais de ta clé pour ce passage : un par morceau qu'il peut contenir."""
        return max(1, min(8, round((b - a) / 200)))

    def api_tl_online(self, id: str, s: float | None = None) -> dict:                         # noqa: A002
        """Cherche en ligne les passages sans nom (ou celui qui commence à `s`)."""
        from .studio import UserError
        x, enr = self._tl(id), self.seeker
        if not enr.audd.available:
            raise UserError(self._why_not() or "Il me faut une clé AudD pour chercher en ligne.")
        f = Path(x["f"])
        if not f.is_file():
            raise UserError("Le fichier du mix n'est plus à sa place.")
        gaps = [g for g in self._tl_json(x)["gaps"] if s is None or abs(g[0] - s) < 0.1]
        todo = [(a + (b - a) * (k + 0.5) / n, a + (b - a) * k / n, a + (b - a) * (k + 1) / n) for a, b in gaps for n in [self._tries(a, b)] for k in range(n)]
        enr.audd.http.wake()
        if not todo:
            raise UserError("Aucun passage sans nom ici.")

        def job(job):
            found: list[dict] = []
            for i, (mid, a, b) in enumerate(todo):
                if job.stop.is_set() or not enr.audd.available:
                    break
                self.progress(job, i, len(todo), "Je cherche en ligne")
                y = tracklist.piece(f, max(a, mid - 6), 12)
                m, went = enr.audd.ask(y, SR) if len(y) > 3 * SR else (None, True)
                if not went:
                    break
                if m is None:
                    continue
                last, k = found[-1] if found else None, key_of(m.artist, m.title)
                if last is not None and last["k"] == k and a - last["e"] < 1:
                    last["e"] = round(b, 1)                                # (le même morceau continue)
                else:
                    g = self._facts(m)
                    found.append({"s": round(a, 1), "e": round(b, 1), "a": m.artist, "b": m.title, "k": k, "by": "AudD", "sure": True, **{n: g[o] for n, o in (("c", "c"), ("pv", "p"), ("l", "l"), ("d", "d")) if g.get(o)}})
                self._tl_put(x, found[-1])
                self.emit("tl", id=x["id"], n=len(x["rows"]))
            self.emit("tl", id=x["id"], done=True, n=len(x["rows"]))
            if enr.audd.why:
                raise UserError(enr.audd.why)
            return f"{len(found)} morceau(x) trouvé(s) en ligne" if found else "AudD ne connaît aucun de ces passages."
        self.start("enligne", "Je cherche en ligne", job)
        return {"n": len(todo)}

    def api_tl_cover(self, id: str) -> dict:                                                  # noqa: A002
        """Pochette, extrait et lien des morceaux écrits à la main (chez Deezer)."""
        x, n = self._tl(id), 0
        if not self.s.online_lookup:
            return {"n": 0}
        d = self._enricher().deezer
        for r in x["rows"]:
            if r["by"] == "main" and not r.get("l") and not r.get("no") and r["a"]:
                try:
                    g = remixes.lookup(r["a"], r["b"], d)
                except Exception as e:                                                        # noqa: BLE001
                    log_error("Tracklist", e)
                    break
                r.update({"c": g["c"], "pv": g["p"], "l": g["l"], "d": g["d"]} if g else {"no": True})
                n += 1
        if n:
            entendus.shelf("tracklists").save()
        return {"n": n}

    def _tl_lines(self, x: dict) -> list[dict]:
        """Les lignes de la tracklist : les morceaux, et « ID - ID » pour les passages sans nom."""
        rows = [{"s": r["s"], "a": r["a"], "b": r["b"]} for r in x["rows"]] + [{"s": a, "a": "", "b": ""} for a, b in self._tl_json(x, False)["gaps"]]
        return sorted(rows, key=lambda r: r["s"])

    def api_tl_text(self, id: str) -> dict:                                                   # noqa: A002
        return {"text": entendus.text(self._tl_lines(self._tl(id)))}

    def api_tl_save(self, id: str, kind: str = "txt") -> dict:                                # noqa: A002
        """Un fichier texte, ou une feuille CUE, à côté du mix (sinon avec ta musique)."""
        from .studio import UserError
        x = self._tl(id)
        f, rows = Path(x["f"]), self._tl_lines(x)
        data = entendus.cue(rows, f, x["name"]) if kind == "cue" else entendus.text(rows)
        for d in (f.parent, Path(self.s.dest_dir) if self.s.dest_dir else Path.home() / "Music", Path.home()):
            out = d / f"{f.stem}.{'cue' if kind == 'cue' else 'txt'}"
            try:
                out.write_text(data, encoding="utf-8-sig" if kind == "cue" else "utf-8", newline="")
                return {"path": str(out)}
            except OSError:
                continue
        raise UserError("Je n'ai trouvé aucun endroit où écrire ce fichier.")

    def tl_file(self, id: str) -> tuple[Path, str] | None:                                    # noqa: A002
        """Le mix à écouter, et sa sorte si la fenêtre sait le lire seule (sinon "")."""
        x = entendus.shelf("tracklists").get(id)
        f = Path(x["f"]) if x else None
        return (f, PLAIN.get(f.suffix.lower(), "")) if f is not None and f.is_file() else None

    def tl_wave(self, id: str) -> bytes | None:                                               # noqa: A002
        return waves.load("lu-" + id)
