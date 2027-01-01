"""Les résultats d'un morceau : ce que l'analyse sait déjà s'affiche tout de suite, puis chaque site s'ajoute dès qu'il
répond, et enfin le son des extraits est comparé à celui du fichier. Chaque résultat a un numéro qui ne change jamais :
« C'est lui » vise toujours le bon, même si la liste a bougé entre-temps. Et « Réanalyser » : tout refaire de zéro."""
from __future__ import annotations

import hashlib
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from core.errlog import log_error
from core.http import HttpClient
from core.model import ST_ERROR, ST_PENDING, ST_READY, ST_WORKING, Track
from core.online import Enricher, real_artist
from core.pipeline import Pipeline, resolve_style
from core.reconnaissance import HAVE_CLIP, clip_of

KEEP = 40                        # recherches gardées : rouvrir l'onglet est immédiat
FRESH = 45 * 60                  # au-delà, on redemande
LISTEN = 10                      # extraits comparés d'office


def match_id(m) -> str:
    """Numéro stable d'un résultat."""
    for k in ("deezer_track", "itunes_track", "youtube", "audius", "spotify", "mb_recording"):
        if m.ids.get(k):
            return f"{m.source}:{m.ids[k]}"
    if m.video:
        return f"{m.source}:{m.video}"
    return f"{m.source}:" + hashlib.sha1(f"{m.artist}|{m.title}|{m.album}|{m.duration:.0f}".encode()).hexdigest()[:12]


class Found:
    """Une recherche : ses résultats se complètent à mesure que les sites répondent."""

    def __init__(self, uid: int, q: str, name: str):
        self.uid, self.q, self.name = uid, q, name
        self.items: list = []
        self.busy: list[str] = []
        self.silent: list[str] = []                # sites qui n'ont pas répondu
        self.listening = False
        self.done = False
        self.ts = time.time()
        self.lock = threading.RLock()

    def add(self, enr, found: list, dur: float) -> None:
        with self.lock:
            for c in found:
                hit = next((o for o in self.items if enr._same(o, c)), None)
                if hit is None:
                    self.items.append(c)
                    continue
                for f in ("thumb", "preview", "link"):          # l'analyse n'avait gardé que l'utile
                    if not getattr(hit, f):
                        setattr(hit, f, getattr(c, f))
                hit.score = max(hit.score, c.score)
            self.sort(dur)

    def sort(self, dur: float) -> None:
        def rank(m):
            close = bool(dur and m.duration and abs(dur - m.duration) <= 3)
            sound = {"oui": 0, "non": 2}.get(m.heard, 1)
            return (not m.used and not self.q, sound, -(round(m.score, 2) + (0.15 if close else 0)))
        with self.lock:
            self.items.sort(key=rank)
            head, apart = [m for m in self.items if m.source != "Spotify"], [m for m in self.items if m.source == "Spotify"]
            self.items = head[:40] + apart                      # (Spotify veut ses résultats à part, avec son nom)


class Resultats:
    def _setup_results(self) -> None:
        self._found: OrderedDict[tuple, Found] = OrderedDict()
        self._found_lock = threading.Lock()
        self._seeker: tuple[str, Enricher] | None = None

    # ------------------------------------------------------------------ chercher
    @property
    def seeker(self) -> Enricher:
        """Client internet des résultats : tu attends devant l'écran, il passe devant l'analyse et rien ne l'arrête."""
        s = self.s
        sig = repr([s.spotify_id, s.spotify_secret, s.use_spotify, s.itunes_country, s.cover_size, s.acoustid_key, s.audd_token, s.discogs_token, s.contact_email, id(self.mapper)])
        with self._found_lock:
            if self._seeker is None or self._seeker[0] != sig:
                http = HttpClient(s.contact_email, self._enricher().http.cache)
                http.urgent = True
                self._seeker = (sig, Enricher(s.copy(), self.mapper, http))
            enr = self._seeker[1]
        enr.s = s.copy()
        return enr

    def _match_json(self, enr, m, tubes: list) -> dict:
        d = {"id": match_id(m), "source": m.source, "artist": m.artist, "title": m.title, "album": m.album, "year": m.year, "dur": m.duration, "score": round(m.score, 2),
             "thumb": m.thumb or (m.cover_urls[0] if m.cover_urls else ""), "preview": m.preview, "link": m.link, "used": m.used, "approx": m.approx,
             "style": enr.style_of(m), "label": m.label, "whole": [] if m.video else enr.youtube.among(m, tubes)}
        if m.heard:
            d.update(heard=m.heard, at=m.at, speed=m.speed)
        return d

    def _found_json(self, f: Found, enr) -> dict:
        with f.lock:
            items = list(f.items)
            busy, silent, listening = list(f.busy), list(f.silent), f.listening
        tubes = [m for m in items if m.video]
        sp = enr.spotify
        return {"items": [self._match_json(enr, m, tubes) for m in items], "busy": busy, "silent": silent, "listening": listening, "q": f.name,
                "youtube": enr.youtube.available, "spotify": {"ready": sp.ready, "why": sp.why if sp.ready and self.s.use_spotify else ""},
                "why": [w for w in (enr.acoustid.why, enr.audd.why) if w]}

    def api_matches(self, uid: int, q: str = "", again: bool = False, wait: bool = False) -> dict:
        """Résultats trouvés en ligne pour ce morceau (homonymes compris). `q` : chercher ce texte. La suite arrive par
        l'événement « results ». `again` : redemander aux sites."""
        t = self.get(uid)
        enr, q = self.seeker, " ".join(str(q or "").split())[:120]
        if again or q:
            enr.deezer.http.wake()
        name = " ".join(f"{real_artist(t.artist)} {t.title or t.path.stem}".split())
        with self._found_lock:
            f = self._found.get((uid, q))
            if f is None or again or f.name != name and not q or time.time() - f.ts > FRESH or f.done and not f.items:
                f = self._found[(uid, q)] = Found(uid, q, name)
                fresh = True
            else:
                fresh = False
            self._found.move_to_end((uid, q))
            while len(self._found) > KEEP:
                self._found.popitem(last=False)
        if fresh:
            used = [m for m in getattr(t, "_matches", None) or [] if m.title]
            for m in used:
                m.used = True
            if not q:
                f.add(enr, used + list(getattr(t, "_cands", None) or []), t.duration or 0)
            jobs = enr.sites(t, q, enough=not again)
            f.busy = [j[0] for j in jobs]
            th = threading.Thread(target=self._seek, args=(t, f, enr, jobs, used), daemon=True, name="résultats")
            th.start()
            if wait:
                th.join()
        return self._found_json(f, enr)

    def _tell(self, f: Found, enr) -> None:
        if self._found.get((f.uid, f.q)) is f:
            self.emit("results", uid=f.uid, search=f.q, **self._found_json(f, enr))

    def _seek(self, t: Track, f: Found, enr, jobs: list, used: list) -> None:
        def one(j) -> None:
            got = []
            try:
                got = j[1](*j[2:]) or []
            except Exception as e:                                         # noqa: BLE001   (un site en panne n'arrête pas les autres)
                log_error(f"Résultats {j[0]}", e)
                f.silent.append(j[0])
            for m in got:
                hit = next((u for u in used if enr._same(u, m)), None)
                m.used = hit is not None
                if f.q:
                    m.score = max(m.score, 0.9 * _alike(f.q, f"{m.artist} {m.title}"))
            f.add(enr, got, t.duration or 0)
            with f.lock:
                f.busy = [b for b in f.busy if b != j[0]]
            self._tell(f, enr)
        try:
            if jobs:
                with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
                    list(ex.map(one, jobs))
            self._compare(t, f, enr)
        finally:
            f.busy, f.listening, f.done = [], False, True
            self._tell(f, enr)

    def _compare(self, t: Track, f: Found, enr) -> None:
        """Même son que le fichier ? Les plus probables d'abord ; la liste se remet en ordre à la fin."""
        if not self.s.check_sound or (t.duration or 0) > 1200:
            return
        with f.lock:
            todo = [m for m in f.items if m.source in HAVE_CLIP and not m.heard and clip_of(m)][:LISTEN]
        if not todo:
            return
        f.listening = True
        self._tell(f, enr)
        last = [0.0]

        def one(m) -> None:
            if self.closing or self._found.get((f.uid, f.q)) is not f:
                return
            enr._try("Comparaison du son", enr.sound.check, t, m)
            if m.heard and time.monotonic() - last[0] > 0.3:
                last[0] = time.monotonic()
                self._tell(f, enr)
        with ThreadPoolExecutor(max_workers=5) as ex:
            list(ex.map(one, todo))
        f.sort(t.duration or 0)

    def _forget_results(self, *uids: int) -> None:
        with self._found_lock:
            for k in [k for k in self._found if k[0] in uids]:
                self._found.pop(k)

    # ------------------------------------------------------------------ « C'est lui »
    def _pick_match(self, t: Track, id: str):                              # noqa: A002
        pools = [f.items for (u, _q), f in reversed(list(self._found.items())) if u == t.uid] + [getattr(t, "_matches", None) or [], getattr(t, "_cands", None) or []]
        return next((m for p in pools for m in list(p) if match_id(m) == id), None)

    def api_use(self, uid: int, id: str, parts: list) -> dict:             # noqa: A002
        from .studio import UserError
        t = self.get(uid)
        m = self._pick_match(t, id)
        if m is None:
            raise UserError("Ce résultat n'est plus là. Relance la recherche.")
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours.")
        self._need_disk([t])
        enr, src, picked = self.seeker, "", m
        if m.source == "Spotify":                                          # ses infos ne se copient pas : on prend celles du même
            m = enr.twin(m)                                                # enregistrement sur un autre site
            if m is None:
                raise UserError("Celui-là n'existe que sur Spotify, qui interdit de copier ses infos. Tu peux les écrire toi-même : touche F2.")
            src = {"iTunes": "Apple Music"}.get(m.source, m.source)
        done = enr.use_match(t, m, set(parts or ["cover", "album", "style"]))
        if t.cover_file and (self.s.embed_cover_on_analysis or getattr(t, "_from_library", False)):
            (self.pipe or Pipeline(self.s.copy())).embed_cover(t)
        if "style" in (parts or []) and t.genre:
            self._learn([t], t.genre)
        t._idea = ""                                                       # type: ignore[attr-defined]
        name = " ".join(f"{real_artist(t.artist)} {t.title or t.path.stem}".split())
        for (u, _q), f in list(self._found.items()):                       # la liste reste en place : seul le choix change
            if u == uid:
                for x in f.items:
                    x.used = x is m or x is picked
                f.name = name
                self._tell(f, enr)
        self._commit([t])
        return {"done": done, "track": self.detail(t), "from": src}

    def api_idea(self, uid: int, ok: bool) -> dict:
        """« Au son, on dirait X – Y » : oui (ses infos sont reprises) ou non."""
        t = self.get(uid)
        cands = getattr(t, "_cands", None) or []
        if ok and cands:
            return self.api_use(uid, match_id(cands[0]), ["identity", "album", "cover", "style"])
        t._idea = ""                                                       # type: ignore[attr-defined]
        self._commit([t])
        return {}

    # ------------------------------------------------------------------ écouter
    def excerpt(self, source: str, id: str, artist: str = "", title: str = "", dur: float = 0):          # noqa: A002
        """Extrait de 30 s, redemandé au site à chaque fois : (son, type) ou None."""
        return self.seeker.sound.extraits.get(source, id, artist, title, dur)

    def excerpt_wave(self, source: str, id: str, artist: str = "", title: str = "", dur: float = 0):     # noqa: A002
        try:
            return self.seeker.sound.extraits.wave(source, id, artist, title, dur)
        except Exception as e:                                             # noqa: BLE001
            log_error("Forme d'onde d'un extrait", e)
            return None

    def api_video(self, artist: str = "", title: str = "", dur: float = 0, whole: bool = False) -> dict:
        """La vidéo YouTube d'un morceau : {"id", "title", …} ou {}. `whole` : seulement cette version précise, en entier
        (les autres vidéos possibles sont dans "more") ; sinon, la plus proche."""
        if not self.s.use_youtube or not title:
            return {}
        yt = self.seeker.youtube
        if whole:
            vs = yt.whole(artist, title, float(dur or 0))
            return {"id": vs[0]["id"], "title": vs[0]["title"], "more": [v["id"] for v in vs[1:]]} if vs else {}
        m = yt.search(artist, title, float(dur or 0))
        return {"id": m.video, "title": f"{m.artist} - {m.title}".strip(" -"), "approx": m.approx} if m else {}

    # ------------------------------------------------------------------ « Réanalyser »
    def api_reanalyze(self, uids: list, keep: bool = True) -> dict:
        """Refait toute l'analyse (son, nom, style, pochette, repères) sans rien reprendre de la précédente.
        `keep` : ce que tu as corrigé à la main reste."""
        from .studio import UserError
        ts = [t for t in self.many(uids) if t.status not in (ST_WORKING, ST_PENDING) and not t.is_video]
        if not ts:
            raise UserError("Aucun morceau à réanalyser.")
        self._need_disk(ts)

        def job(job) -> str:
            p = Pipeline(self.s.copy(), log=self.log, stop_event=job.stop)
            p.mapper, p.redo = self.mapper, True
            p.s.overwrite_tags = p.s.overwrite_tags or not keep               # (de zéro : les infos en ligne remplacent les anciennes)
            http = HttpClient(self.s.contact_email, self._enricher().http.cache, stop=job.stop)
            http.fresh = http.urgent = True
            p._enricher = Enricher(p.s, p.mapper, http)
            sorted_ = {t.uid for t in self._writable(ts)[1]}
            moved, bad, n = [], 0, [0]

            def one(t: Track):
                if job.stop.is_set():
                    return t, None
                try:
                    return t, p.redo_one(t, keep)
                except Exception as e:                                     # noqa: BLE001
                    log_error(f"Réanalyse {t.path}", e)
                    return t, None
            with ThreadPoolExecutor(max_workers=min(4, len(ts))) as ex:
                for t, new in ex.map(one, ts):
                    n[0] += 1
                    self.progress(job, n[0], len(ts))
                    if new is None or new.status == ST_ERROR and t.status != ST_ERROR:
                        bad += 1
                        continue
                    self._put_back(t, new, t.uid in sorted_, keep)
                    self._forget_results(t.uid)
                    if t.uid in sorted_:
                        moved.append(t)
                    self.touch(t)
            if moved and not job.stop.is_set():
                self._rewrite(moved, label="Réanalyser")
                self.touch(*moved)
            self.replan(force=True)
            self.emit("redone", uids=[t.uid for t in ts])
            if bad:
                return f"{len(ts) - bad} morceau(x) réanalysé(s), {bad} impossible(s) à lire"
            return f"{len(ts)} morceau(x) réanalysé(s)"
        self.start("approfondir", "Réanalyse", job)
        return {}

    def _put_back(self, t: Track, new: Track, sorted_: bool, keep: bool = True) -> None:
        """Le morceau garde sa place et son numéro ; tout le reste est neuf."""
        old = t.__dict__
        d = dict(new.__dict__)
        for k in ("uid", "excluded", "_from_library", "_added", "_src", "_origin", "_ruled"):
            if k in old:
                d[k] = old[k]
        if sorted_:
            d["status"], d["dest"] = old["status"], old["dest"]
            d["edited"] = bool(keep and old.get("edited"))
        t.__dict__ = d
        if not sorted_ and t.status == ST_READY and getattr(t, "_ruled", None):
            resolve_style(t, self.s, self.mapper)


def _alike(q: str, name: str) -> float:
    from core.textutil import norm, similarity
    return similarity(norm(q), norm(name))
