"""Le « cerveau » de l'application : tout ce que l'interface peut demander (analyser, ranger, corriger,
mixer…). Aucune dépendance à l'affichage : l'interface web appelle les méthodes api_* et reçoit des
événements par emit()."""
from __future__ import annotations

import hashlib
import io
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import asdict, fields
from pathlib import Path

from core import ambiance, analysis, bords, calme, covers, djtools, files, history, identity, keys, kick, learn, listes, longues, marks, media, memo, mixer, news, oreille, pubs
from core import fond, mp3, quality, regles, rekordbox, reorg, samesound, smart, structure, sync, tags, tonalite, versions, voix, waves
from core import majour, mashup as mashups, travail
from core.cleaner import apply_renames, needs_cleaning, plan_renames
from core.config import (APP_DIR, APP_NAME, CUE_KINDS, DOUBTS_DIR, META_DIR, MIX_DIR, NAME_FORMATS, SORT_LEVELS, TEMPLATE_FIELDS, TEMPLATES,
                         PLAYLISTS_DIR, VERSION, Settings, data_dir)
from core.errlog import log_error
from core.genres import GenreMapper
from core.http import HttpCache, HttpClient
from core.library import Away, Library, duplicate_groups, isolate_duplicates, row_quality
from core.model import (ST_DONE, ST_DUP_DONE, ST_DUPLICATE, ST_ERROR, ST_PENDING, ST_READY, ST_UNCHANGED, ST_VIDEO,
                        ST_WORKING, Track)
from core.online import Deezer
from core.organizer import main_artist
from core.pipeline import Pipeline, _inside, artist_keys, export_rekordbox, fresh_style, resolve_style, review, style_doubt, summary
from core.textutil import accord, safe_component

from .accueil import Accueil
from .atelier import Atelier
from .autour import Autour
from .casque import Casque
from .collection import Collection
from .emporter import Emporter
from .decouvrir import Decouvrir
from .entendre import Entendre
from .miseajour import MiseAJour
from .pistes import Pistes
from .resultats import Resultats
from .reprise import Reprise, short
from .scene import Scene
from .soiree import Soiree
from .sorties import Sorties

STATUS = {ST_PENDING: "wait", ST_WORKING: "work", ST_READY: "ready", ST_DUPLICATE: "dup", ST_DUP_DONE: "dupdone",
          ST_ERROR: "error", ST_DONE: "done", ST_UNCHANGED: "same", ST_VIDEO: "video"}
SECRETS = ("acoustid_key", "audd_token", "lastfm_key", "discogs_token", "spotify_id", "spotify_secret", "wiz_key", "ticketmaster_key")
REPLAN = {"sort_by", "sort_then", "name_format", "template", "artist_min", "dest_dir", "organize", "detect_duplicates",
          "unknown_genre", "version_folders", "version_plain", "color_mode", "comment_mode", "replace_colors", "doubts_apart"}


class UserError(Exception):
    """Message à montrer tel quel."""


class Job:
    def __init__(self, name: str, label: str):
        self.name, self.label = name, label
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None
        self.done = self.total = 0
        self.started = time.time()
        self._last = 0.0


class Studio(Reprise, Resultats, MiseAJour, Pistes, Soiree, Sorties, Collection, Scene, Emporter, Entendre, Decouvrir, Accueil, Autour, Atelier, Casque):
    def __init__(self, emit=lambda ev: None):
        self._emit = emit
        # mémoire de l'interface (volume, vues, tri, mix en cours) : la page change d'adresse à chaque
        # lancement, le navigateur oublierait tout
        self.ui_file = data_dir() / "interface.json"
        self.upgraded = Settings.path().exists() and not self.ui_file.exists()      # vient d'une version 5
        self._packs: dict[int, Track] = {}                                          # copies corrigées, en attente de ton accord
        self._packs_seen = False
        self._ear_kept: tuple = (None, None)
        self._paused = None                                                         # écoute des voix à reprendre
        self._split_queue: list[tuple] = []                                         # morceaux à séparer : (morceau, pistes, format)
        self._split_now: dict = {}
        self._held: set[str] = set()                                                # fichiers à ne pas ouvrir en ce moment
        self._opened: dict[str, int] = {}                                           # fichiers en cours d'écoute
        self._longs: longues.Finder | None = None
        self.ui = self._load_ui()
        self.s = Settings.load()
        self.mapper = GenreMapper()
        self.lock = threading.RLock()
        self.tracks: list[Track] = []
        self.by_uid: dict[int, Track] = {}
        self.source = ""                               # dossier analysé
        self.lib: list[Track] = []
        self.lib_root = ""
        self.lib_uid: dict[str, int] = {}
        self._neg = itertools.count(-1, -1)
        self.pipe: Pipeline | None = None
        self.jobs: dict[str, Job] = {}
        self.mixes: dict[str, mixer.Mix] = {}
        self._mix_turn: object = None
        self._mash_lock = threading.Lock()
        self.renders: dict[str, tuple] = {}
        self._live: dict[str, str] = {}                                 # ce qu'on écoute, par étagère
        self._gone: dict[int, Path] = {}                # sortis de la liste : celui qu'on écoute continue de jouer
        self.desktop = None                            # fenêtre et boîtes de dialogue (app/desktop.py)
        mixer.locate = lambda uid: getattr(self.by_uid.get(uid), "path", None)
        self._dirty: dict[int, Track] = {}
        self._removed: list[int] = []
        self._dirty_lock = threading.Lock()
        self._wake = threading.Event()
        self._http = None
        self._news = None
        self.logs: list[dict] = []
        self.closing = False
        self._base = ("", "")                          # (dossier de la bibliothèque, tel qu'il commence les chemins)
        self._setup_work()
        self._setup_update()
        self._setup_results()
        self._setup_party()
        self._setup_collection()
        self._setup_scene()
        self._setup_hear()
        self._setup_find()
        self._setup_bench()
        threading.Thread(target=self._flusher, daemon=True, name="envois").start()

    # ==================================================================================
    # Événements vers l'interface
    # ==================================================================================
    def emit(self, ev: str, **data) -> None:
        try:
            self._emit({"ev": ev, **data})
        except Exception:
            pass

    def log(self, msg: str) -> None:
        e = {"t": round(time.time(), 1), "m": accord(str(msg))}
        self.logs.append(e)
        del self.logs[:-3000]
        self.emit("log", **e)

    def toast(self, msg: str, kind: str = "info", **extra) -> None:
        self.emit("toast", msg=accord(msg), kind=kind, **extra)

    def touch(self, *tracks: Track) -> None:
        """Signale des morceaux modifiés : envoyés ensemble quelques ms plus tard."""
        with self._dirty_lock:
            for t in tracks:
                self._dirty[t.uid] = t
                if t.uid > 0:
                    self._unsaved[t.uid] = t
        self._wake.set()
        if self._unsaved:
            self._save_wake.set()

    def _flusher(self) -> None:
        while not self.closing:
            self._wake.wait()
            time.sleep(0.12)                            # assez court pour paraître immédiat, assez long pour grouper
            self._wake.clear()
            with self._dirty_lock:
                items, self._dirty = list(self._dirty.values()), {}
                gone, self._removed = self._removed, []
            if items or gone:
                try:
                    self.emit("tracks", items=[self.tj(t) for t in items], gone=gone)
                except Exception as e:
                    log_error("Envoi à l'interface", e)

    # ==================================================================================
    # Tâches
    # ==================================================================================
    MAIN = ("analyse", "ranger", "reorganiser", "annuler", "convertir", "renommer", "autres")
    HEAVY = {"analyse", "ranger", "reorganiser", "convertir", "oreille", "voix", "bords", "qualite", "reperes", "exporter", "tracklist"}      # le PC garde la priorité

    def busy(self) -> Job | None:
        return next((self.jobs[n] for n in self.MAIN if n in self.jobs), None)

    def start(self, name: str, label: str, fn, silent: bool = False) -> Job:
        """Lance fn(job) dans un fil. Une seule tâche principale à la fois."""
        if name in self.MAIN and not self.busy() and "voix" in self.jobs:          # l'écoute des voix lui laisse la place…
            self._paused = getattr(self.jobs.get("voix"), "again", None)
            self.cancel("voix", 8)
        if name in self.MAIN and not self.busy() and "sauvegarde" in self.jobs:    # la sauvegarde aussi : elle reprendra où elle en était
            self._backup_again = True
            self.cancel("sauvegarde", 8)
        with self.lock:
            b = self.busy()
            if name in self.MAIN and b:
                raise UserError(f"Un instant : « {b.label} » est en cours.")
            if name in self.jobs:
                raise UserError(f"« {self.jobs[name].label} » est déjà en cours.")
            job = Job(name, label)
            self.jobs[name] = job

        def run():
            state, msg = "end", ""
            try:
                with calme.quiet() if name in self.HEAVY else nullcontext():
                    msg = fn(job) or ""
                if job.stop.is_set():
                    state = "stopped"
            except UserError as e:
                state, msg = "error", str(e)
            except Exception as e:
                log_error(label, e)
                state, msg = "error", f"{type(e).__name__} : {e}"
            with self.lock:
                self.jobs.pop(name, None)
            self.emit("job", id=name, label=label, state=state, msg=accord(msg) if isinstance(msg, str) else "",
                      done=job.done, total=job.total, silent=silent)
            if state == "error":
                self.toast(msg, "error")
            if name in self.MAIN and self._paused:                                 # … et reprend ensuite
                again, self._paused = self._paused, None
                self._later(again)
        job.thread = threading.Thread(target=run, daemon=True, name=name)
        self.emit("job", id=name, label=label, state="run", done=0, total=0, silent=silent)
        job.thread.start()
        return job

    def progress(self, job: Job, done: int, total: int, label: str = "") -> None:
        job.done, job.total = int(done), int(total)
        now = time.monotonic()
        if done < total and now - job._last < 0.15:
            return
        job._last = now
        self.emit("job", id=job.name, label=label or job.label, state="run", done=int(done), total=int(total))

    def cancel(self, name: str, wait: float = 0.0) -> None:
        job = self.jobs.get(name)
        if job:
            job.stop.set()
            if job.thread is threading.current_thread():
                return
            end = time.monotonic() + wait                    # (son fil vient peut-être d'être créé : on regarde la tâche, pas le fil)
            while time.monotonic() < end and self.jobs.get(name) is job:
                time.sleep(0.01)

    # ------------------------------------------------------------------ fenêtre
    def api_focus(self) -> dict:
        if self.desktop:
            self.desktop.focus()
        self.emit("focus")
        return {}

    def api_window(self, action: str, bg: str = "") -> dict:
        d = self.desktop
        if action == "mini":
            return {"native": bool(d and d.toggle_mini())}
        if action in ("platines", "platines-fin", "platines-plein"):
            return {"native": bool(d and d.decks_window(action))}
        if action == "theme" and d:
            d.theme(bg)
        if action in ("full", "normal"):
            return {"native": bool(d and d.fullscreen(action == "full"))}
        if action == "sound" and sys.platform.startswith("win"):              # le panneau « Son » de Windows, à l'onglet Lecture
            subprocess.Popen(["control.exe", "mmsys.cpl,,0"], creationflags=0x08000000)
        return {}

    def api_backdrop(self, path: str = "") -> dict:
        """Ta photo en fond. Sans `path` : on l'enlève."""
        if path:
            try:
                self.s.backdrop = fond.keep(path)
            except (OSError, ValueError) as e:
                log_error("Photo de fond", e)
                raise UserError("Cette image ne s'ouvre pas. Essaie avec un JPG ou un PNG.") from e
        else:
            fond.forget()
            self.s.backdrop = ""
        self.s.save()
        self.emit("settings", settings=self.settings_json())
        return {"id": self.s.backdrop}

    def api_relay(self, msg: dict) -> dict:
        """Message d'une fenêtre à l'autre (mini-lecteur <-> fenêtre principale)."""
        self.emit("relay", msg=msg)
        return {}

    def api_stop(self, job: str = "") -> dict:
        for n in ([job] if job else [n for n in list(self.jobs) if n != "surveiller"]):
            self.cancel(n)
        return {}

    # ==================================================================================
    # Morceaux -> JSON
    # ==================================================================================
    def tj(self, t: Track) -> dict:
        lib = getattr(t, "_from_library", False)
        root = self.s.dest_dir
        if self._base[0] != root:
            self._base = (root, os.path.join(str(Path(root)), "") if root else "")
        base = self._base[1]
        path = str(t.path)
        folder, name = os.path.split(path)

        def rel(p: str) -> str:
            """Chemin dans la bibliothèque ("" s'il n'y est pas)."""
            return p[len(base):].replace("\\", "/") if base and p.startswith(base) else ""
        dest = (rel(str(t.dest)) or str(t.dest) if root else Path(t.dest).name) if t.dest and not lib else ""
        q = t.quality_info or {}
        d = {
            "uid": t.uid, "path": path, "file": name, "dir": os.path.basename(folder),
            "title": t.title, "artist": t.artist, "main": getattr(t, "_artist_folder", "") or main_artist(t), "album": t.album,
            "year": t.year, "genre": t.genre, "bpm": round(t.bpm, 2) if t.bpm else 0, "key": t.key, "cam": t.camelot,
            "energy": t.energy, "dur": round(t.duration, 2), "br": t.bitrate, "ext": t.ext.lstrip("."), "ll": t.lossless,
            "st": STATUS.get(t.status, "done" if lib else "wait"), "rating": t.rating, "labels": list(t.labels),
            "cv": self._cover_version(t), "q": q.get("verdict", ""), "ver": versions.of_track(t), "label": t.label, "mood": t.mood,
        }
        if t.kick:
            d["kick"] = t.kick
        k = marks.key_of(t.artist, t.title)
        if getattr(t, "_mark_key", k) != k:
            marks.get().follow(t._mark_key, k)
        t._mark_key = k                                                       # type: ignore[attr-defined]
        t._nt = marks.get().note(t.artist, t.title)                           # type: ignore[attr-defined]
        if t._nt:
            d["nt"] = t._nt
        if t.stems:
            d["stems"] = True
        plays, last = self.plays_of(t)
        if plays:
            d["pl"] = plays                                                   # écoutes…
        if last:
            d["lp"] = round(last)                                             # … et la dernière
        if t.key_heard:
            other = keys.other(t.key, t.key_heard)
            if other:
                d["kh"] = [keys.camelot(*keys.parse(other[0])), other[0], round(100 * other[1])]      # j'entends une autre tonalité
            elif keys.unpack(t.key_heard)[1] < 0.5 and keys.parse(t.key) == keys.parse(keys.unpack(t.key_heard)[0]):
                d["kq"] = True                                                # (tonalité trouvée au son, sans certitude)
        if voix.heard(t.voice):
            d["vk"] = voix.kind(voix.unpack(t.voice), float(t.duration or 0), d["ver"])      # chanté ou non…
            if len(t.voice) > 2:
                d["vs"] = t.voice[2:]                                         # … et à quels moments
        elif (t.duration or 0) > analysis.LONG_TRACK:
            d["vk"] = ""                                                      # (un mix de 2 h : pas écouté)
        if getattr(t, "_mood_mine", False):
            d["mm"] = True
        if lib:
            d["lib"] = True
            d["added"] = getattr(t, "_added", "")
            d["dest"] = rel(path)
            if pubs.is_ad_album(t.album):
                d["ad"] = True                                                # (pub d'un pack à la place de l'album)
            why = t.doubt or ("style inconnu" if not t.genre or t.genre == self.s.unknown_genre else "")
        else:
            d.update(dest=dest, err=t.error, dup=t.duplicate_of, excl=t.excluded, edited=t.edited, video=t.is_video,
                     review=review(t, self.s, self.mapper))
            if self.half_done(t):
                d["part"] = True                                              # (analyse arrêtée avant la fin)
            if getattr(t, "_absent", False):
                d["away"] = True                                              # (fichier introuvable en ce moment)
            why = "" if t.is_video or t.status in (ST_ERROR, ST_PENDING, ST_WORKING) else t.doubt or style_doubt(t, self.s, self.mapper)
            if needs_cleaning(t.path) if getattr(t, "_clean_need", None) is None else t._clean_need:
                d["messy"] = True
        if getattr(t, "_sound", ""):
            d["snd"] = t._sound                                               # son comparé à l'extrait du résultat : « oui », « non »
        if getattr(t, "_idea", ""):
            d["idea"] = t._idea                                               # reconnu au son, mais le fichier porte un autre nom
        if why:
            d["doubt"] = why                                                  # pourquoi il mérite un coup d'œil
        if getattr(t, "_heard", None) and not t.edited and (why or getattr(t, "_by_ear", False)):
            d["heard"] = [[g, round(100 * p)] for g, p in t._heard]          # ce que l'oreille en pense
            d["byear"] = bool(getattr(t, "_by_ear", False))
        if q.get("verdict") in (quality.FAKE, quality.BROKEN, quality.LOW, quality.OK_):
            d["qt"] = quality.label(q)
        flaws = bords.flaws(q, t.duration, t.cues) if "net" in q else None
        if flaws:
            d["edge"] = [x[1] for x in flaws]                                 # blanc au début, fin coupée…
        return d

    @staticmethod
    def _cover_version(t: Track) -> str:
        if t.cover_file:
            return Path(t.cover_file).stem[:10]
        return f"e{t.size}" if t.has_cover else ""

    def detail(self, t: Track) -> dict:
        d = self.tj(t)
        d.update(albumartist=t.albumartist, comment=t.comment, color=t.color, remixer=t.remixer, mix=t.mix, isrc=t.isrc,
                 track=t.tracknumber, disc=t.discnumber, genreRaw=t.genre_raw, sources=list(t.sources), codec=t.codec, sr=t.sample_rate,
                 size=t.size, cues=self.cues_json(t), kbps=(t.quality_info or {}).get("kbps", 0), hz=(t.quality_info or {}).get("coupure", 0),
                 problems=(t.quality_info or {}).get("problemes", []), loud=t.loudness, keyConf=round(t.key_confidence or 0, 2),
                 coverSource=t.cover_source, original=str(getattr(t, "converted_from", "") or ""), keyFr=t.key_fr,
                 ads=getattr(t, "_ads", None) or {}, origin=Path(getattr(t, "_origin", "") or t.path).parent.name)
        r = getattr(t, "_ruled", None)
        if r is None and getattr(t, "_from_library", False):
            r = regles.decide(t, style=not regles.chosen_by_hand(t))
        d["ruled"] = (r or {}).get("by") or {}
        d["stems"] = self.stems_json(t)
        d["club"] = (self.club_json(t, brief=True) or {}).get("verdict", "") if t.club else ""
        d["moods"] = [[m, round(100 * p)] for m, p in getattr(t, "_moods", None) or []]
        return d

    def cues_json(self, t: Track) -> list[dict]:
        shown = structure.visible(t.cues, self.s.cue_kinds, self.s.auto_cues)
        out = []
        for c in shown:
            k = structure.kind_of(c)
            out.append({"kind": k, "name": c.get("name", ""), "pos": round(float(c.get("pos") or 0), 3),
                        "color": "#%02x%02x%02x" % tuple(structure.color_of(c)), "manual": bool(c.get("manual"))})
            if c.get("slot") is not None:
                out[-1]["slot"] = int(c["slot"])                              # le pad où tu l'as posé
        theirs = (t.rb or {}).get("marks") or []
        late = mp3.to_rekordbox(t.path) if theirs else 0.0                    # (rekordbox compte un peu plus de silence au début)
        for m in theirs:
            try:
                out.append({"kind": "rb", "name": m.get("Name") or "Cue", "pos": round(max(0.0, float(m.get("Start") or 0) - late), 3), "color": "#8b8bff", "manual": True})
            except (TypeError, ValueError):
                pass
        g = structure.grid_of(t.cues)
        if g:
            out.append({"kind": "grid", "pos": float(g.get("pos") or 0), "bpm": float(g.get("bpm") or 0), "beat": int(g.get("beat") or 1)})
        return sorted(out, key=lambda c: c["pos"])

    def get(self, uid) -> Track:
        t = self.by_uid.get(int(uid))
        if t is None:
            raise UserError("Ce morceau n'est plus dans la liste.")
        return t

    def many(self, uids) -> list[Track]:
        return [self.by_uid[int(u)] for u in uids or [] if int(u) in self.by_uid]

    # ==================================================================================
    # État et réglages
    # ==================================================================================
    def settings_json(self) -> dict:
        d = asdict(self.s)
        for k in SECRETS:                              # une clé enregistrée ne repasse jamais par l'écran
            d[k] = ""
            d["has_" + k] = bool(getattr(self.s, k))
        d["full_template"] = self.s.full_template
        return d

    def api_state(self) -> dict:
        from core import genres as G
        self._waking.wait(6)                           # (le dernier travail se rouvre)
        styles = list(self.mapper.canonical_names)
        with self.lock:
            tracks = [self.tj(t) for t in self.tracks]
        return {
            "app": APP_NAME, "version": VERSION, "settings": self.settings_json(), "tracks": tracks, "source": self.source,
            "library": [self.tj(t) for t in self.lib], "libRoot": self.lib_root,
            "styles": styles, "families": {n: self.mapper.family_of(n) for n in styles}, "broad": [n for n in styles if self.mapper.is_generic(n)],
            "also": {n: v for n, v in self.mapper.also.items() if v},
            "ranges": {k: list(v) for k, v in G.BPM_RANGES.items()},
            "sortLevels": list(SORT_LEVELS), "nameFormats": list(NAME_FORMATS), "templates": TEMPLATES, "templateFields": TEMPLATE_FIELDS,
            "cueKinds": [{"id": k, "label": structure.KIND_LABELS[k], "color": "#%02x%02x%02x" % tuple(structure.KIND_COLORS[k])} for k in CUE_KINDS],
            "colors": rekordbox.COLOUR_NAMES,
            "jobs": [{"id": j.name, "label": j.label, "state": "run", "done": j.done, "total": j.total} for j in self.jobs.values()],
            "playlists": self._playlists(), "smart": {"fields": {k: {"label": a, "type": b} for k, (a, b) in smart.FIELDS.items()},
                                                      "sorts": smart.SORTS, "presets": smart.PRESETS},
            "curves": djtools.CURVES, "mixKinds": mixer.KIND_LABELS, "ffmpeg": media.available(),
            "platform": sys.platform, "native": bool(self.desktop and self.desktop.native), "logs": self.logs[-200:],
            "sync": {"last": sync.last(), "pc": sync.pc_name(self.s)}, "labelsUsed": marks.get().labels(), "ear": oreille.available(),
            "moods": list(ambiance.MOODS), "kicks": list(kick.KINDS), "voices": list(voix.KINDS), "voice": voix.available(),
            "doubtsDir": DOUBTS_DIR, "rules": regles.load_all(), "ruleFields": {k: {"label": a, "type": b} for k, (a, b) in regles.FIELDS.items()},
            "mode": self.desktop.kind if self.desktop else "navigateur", "ui": dict(self.ui), "upgraded": self.upgraded,
            "lamps": self.lamps_json(), "work": self.work_json(), "restored": self.restored, "split": self._split_state(),
            "update": self.update_json(), "news": majour.news(),
        }

    def _load_ui(self) -> dict:
        try:
            d = json.loads(self.ui_file.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def api_remember(self, values: dict) -> dict:
        """Retient ce que la page veut retrouver au prochain lancement."""
        with self.lock:
            for k, v in (values or {}).items():
                if isinstance(k, str) and len(k) <= 60 and len(json.dumps(v)) <= 500_000:
                    self.ui[k] = v
            tmp = self.ui_file.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps(self.ui, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self.ui_file)
            except OSError as e:
                log_error("Mémoire de l'interface", e)
        return {}

    def api_settings_set(self, changes: dict) -> dict:
        known = {f.name for f in fields(Settings)}
        old_dest, touched = self.s.dest_dir, set()
        for k, v in (changes or {}).items():
            if k not in known:
                continue
            cur = getattr(self.s, k)
            if isinstance(cur, bool):
                v = bool(v)
            elif isinstance(cur, int):
                v = int(float(v or 0))
            elif isinstance(cur, float):
                v = float(v or 0)
            elif isinstance(cur, list):
                v = [str(x) for x in v if str(x).strip()] if isinstance(v, list) else cur
            else:
                v = str(v).strip() if k not in ("template",) else str(v)
            if cur != v:
                setattr(self.s, k, v)
                touched.add(k)
        if touched:
            self.s.save()
            sync.note_settings(self.s)
            if self.pipe is not None:
                self.pipe.s = self.s.copy()
                if self.pipe._enricher is not None:
                    self.pipe._enricher.s = self.pipe.s
            if "dest_dir" in touched and old_dest != self.s.dest_dir:
                self.load_library()
            if touched & REPLAN:
                self.replan()
            if touched & set(SECRETS):
                self.pipe = None if not self.busy() else self.pipe
        self.emit("settings", settings=self.settings_json())
        return {"changed": sorted(touched)}

    def api_example(self, **over) -> dict:
        """Aperçu du chemin obtenu avec des réglages de rangement."""
        from core.config import build_template
        from core.organizer import render
        s = self.s
        tpl = build_template(over.get("sort_by", s.sort_by), over.get("sort_then", s.sort_then), over.get("name_format", s.name_format),
                             over.get("template", s.template))
        t = next((x for x in self.tracks if x.status == ST_READY and x.artist and x.genre and x.bpm), None) or next(iter(self.lib), None)
        if t is None:
            t = Track(path=Path("exemple.mp3"), title="Losing It (Extended Mix)", artist="FISHER, Chris Lake", main_artist="FISHER", genre="Tech House",
                      bpm=125, key="Am", energy=8, year="2018", album="Losing It", label="Catch & Release")
        try:
            return {"path": render(tpl, t, s.unknown_genre).as_posix(), "template": tpl}
        except Exception as e:
            return {"path": "", "error": str(e), "template": tpl}

    # ==================================================================================
    # Dossiers
    # ==================================================================================
    def api_pick(self, kind: str = "folder", title: str = "", initial: str = "", name: str = "") -> dict:
        if not self.desktop:
            raise UserError("Aucune boîte de dialogue disponible : tape ou colle le chemin.")
        initial = initial or {"folder": self.s.source_dir}.get(kind, "") or str(Path.home())
        r = self.desktop.pick(kind, title, initial, name)
        return {"paths": [str(p) for p in r or []]}

    def api_places(self) -> dict:
        """Dossiers habituels, pour choisir sans boîte de dialogue."""
        home = Path.home()
        out = []
        for label, p in (("Téléchargements", home / "Downloads"), ("Musique", home / "Music"), ("Bureau", home / "Desktop"),
                         ("OneDrive", home / "OneDrive"), ("Ma bibliothèque", Path(self.s.dest_dir) if self.s.dest_dir else None),
                         ("Dernier dossier", Path(self.s.source_dir) if self.s.source_dir else None)):
            try:
                if p and p.is_dir():
                    out.append({"label": label, "path": str(p)})
            except OSError:
                pass
        return {"places": out}

    def api_browse(self, path: str = "") -> dict:
        """Sous-dossiers d'un dossier, avec le nombre de fichiers audio directement dedans."""
        p = Path(path or Path.home())
        if not p.is_dir():
            raise UserError("Ce dossier n'existe pas.")
        subs, n = [], 0
        from core.config import AUDIO_EXTENSIONS
        try:
            with os.scandir(p) as it:
                for e in it:
                    try:
                        if e.is_dir() and not e.name.startswith((".", "$")):
                            subs.append(e.name)
                        elif os.path.splitext(e.name)[1].lower() in AUDIO_EXTENSIONS:
                            n += 1
                    except OSError:
                        continue
        except OSError as e:
            raise UserError(f"Dossier illisible : {e}") from e
        return {"path": str(p), "parent": str(p.parent) if p.parent != p else "", "dirs": sorted(subs, key=str.lower)[:800], "audio": n}

    def api_count(self, path: str) -> dict:
        """Nombre de morceaux dans un dossier (pour la phrase d'accueil), en 1,5 s maximum."""
        from core.config import AUDIO_EXTENSIONS
        root = Path(path or "")
        if not path or not root.is_dir():
            return {"ok": False, "n": 0}
        n, t0, more = 0, time.monotonic(), False
        for d, dirs, names in os.walk(root):
            dirs[:] = [x for x in dirs if not x.startswith(".")]
            n += sum(1 for f in names if os.path.splitext(f)[1].lower() in AUDIO_EXTENSIONS)
            if not self.s.recursive:
                break
            if time.monotonic() - t0 > 1.5:
                more = True
                break
        return {"ok": True, "n": n, "more": more}

    def api_find_dropped(self, items: list) -> dict:
        """Retrouve sur le disque des fichiers déposés quand le navigateur ne donne que leur nom."""
        want = {(str(i.get("name")), int(i.get("size") or 0)): None for i in items or []}
        dirs = {str(i.get("name")) for i in items or [] if i.get("dir")}
        roots = [self.s.source_dir, str(Path.home() / "Downloads"), str(Path.home() / "Desktop"), str(Path.home() / "Music")]
        found, t0 = [], time.monotonic()
        for r in dict.fromkeys(x for x in roots if x and Path(x).is_dir()):
            if Path(r).name in dirs:
                found.append(r)
                dirs.discard(Path(r).name)
            for d, subs, names in os.walk(r):
                for x in [x for x in subs if x in dirs]:
                    found.append(os.path.join(d, x))
                    dirs.discard(x)
                for f in names:
                    for (n, size), hit in list(want.items()):
                        if hit is None and n == f and (not size or os.path.getsize(os.path.join(d, f)) == size):
                            want[(n, size)] = os.path.join(d, f)
                if time.monotonic() - t0 > 6 or (not dirs and all(want.values())):
                    break
        return {"paths": list(dict.fromkeys(found + [p for p in want.values() if p]))}

    def api_open(self, uid: int = 0, path: str = "", folder: str = "") -> dict:
        """Montre un fichier dans l'Explorateur, ou ouvre un dossier."""
        if uid:
            p = self.get(uid).path
        elif folder in ("dest", "source", "data", "log", "styles"):
            p = {"dest": Path(self.s.dest_dir or "."), "source": Path(self.s.source_dir or "."), "data": data_dir(),
                 "log": data_dir() / "erreurs.log", "styles": data_dir() / "styles.json"}[folder]
            if folder == "styles" and not p.exists():
                shutil.copy(APP_DIR / "styles.json", p)
        else:
            p = Path(path)
        if not p.exists():
            raise UserError("Introuvable : " + str(p))
        show_in_explorer(p)
        return {}

    def api_web(self, url: str) -> dict:
        """Ouvre une page web dans le navigateur habituel."""
        if not re.match(r"https://[\w.-]+/", url or ""):
            raise UserError("Adresse refusée.")
        import webbrowser
        webbrowser.open(url)
        return {}

    # ==================================================================================
    # Analyse
    # ==================================================================================
    def new_pipe(self, job: Job, s: Settings | None = None) -> Pipeline:
        """Pipeline neuf, en gardant le client internet (débit et cache partagés)."""
        old = self.pipe
        p = Pipeline(s or self.s.copy(), log=self.log, progress=lambda i, n, label: self.progress(job, i, n, label),
                     on_track=self._on_track, stop_event=job.stop)
        if old is not None and old._enricher is not None:
            p._enricher = old._enricher
            p._enricher.s, p._enricher.http.stop = p.s, job.stop
        self.pipe, self.mapper = p, p.mapper                             # (relu : la liste des styles a pu changer)
        return p

    def _on_track(self, t: Track) -> None:
        with self.lock:
            if t.uid not in self.by_uid:
                self.tracks.append(t)
                self.by_uid[t.uid] = t
        self._analysed(t)
        self.touch(t)

    def _clear_session(self) -> None:
        with self.lock:
            for t in self.tracks:
                self._gone[t.uid] = t.path
                self.by_uid.pop(t.uid, None)
            for u in list(self._gone)[:-2000]:
                self._gone.pop(u)
            self.tracks = []
        with self._dirty_lock:
            self._dirty = {k: v for k, v in self._dirty.items() if k < 0}
            self._unsaved, self._unsaved_gone = {}, set()
        self.emit("clear")

    def api_analyze(self, paths: list | None = None, folder: str = "", append: bool = False, resume: bool = False) -> dict:
        s = self.s
        if folder:
            if not files.reach(folder):
                raise UserError("Ce dossier n'est pas accessible : " + folder)
            if folder != s.source_dir:
                self.api_settings_set({"source_dir": folder})
        if not paths and not resume and not (s.source_dir and files.reach(s.source_dir)):
            raise UserError(f"« {short(s.source_dir)} » n'est pas accessible. Branche son disque, ou choisis un autre dossier." if s.source_dir
                            else "Choisis d'abord le dossier à trier.")
        self.cancel("affiner", 3)

        def job(job: Job):
            p = self.new_pipe(job)
            half: list[Track] = []
            if resume:
                sorted_ = {os.path.normcase(getattr(t, "_src", "") or str(t.path)) for t in self.tracks if t.status in (ST_DONE, ST_DUP_DONE)}
                self.left = {k: f for k, f in self.left.items() if k not in sorted_}
                todo, again = list(self.left.values()), {os.path.normcase(str(t.path)): t for t in self.tracks}
                redo = [again[k] for k in map(os.path.normcase, todo) if k in again]
                half = [t for t in redo if t.edited and t.status != ST_ERROR]            # (tes corrections ne bougent pas)
                skip = {id(t) for t in half}
                self._forget([t for t in redo if id(t) not in skip])
                done = {os.path.normcase(str(t.path)) for t in half}
                found = sorted((Path(f) for f in todo if os.path.normcase(f) not in done), key=lambda f: str(f).lower())
                p.also = list(self.tracks)
            else:
                found = self._expand(p, paths) if paths else p.scan()
                if append:
                    have = {os.path.normcase(str(x)) for t in self.tracks for x in (t.path, getattr(t, "_src", ""), getattr(t, "converted_from", "")) if x}
                    found = [f for f in found if os.path.normcase(str(f)) not in have]
            if not (found or half):
                raise UserError("Aucun fichier audio trouvé ici." if not append else "Tout est déjà dans la liste.")
            if not resume:
                source = s.source_dir if not paths else (str(paths[0]) if len(paths) == 1 else f"{len(paths)} éléments déposés")
                roots = [str(x) if os.path.isdir(x) else str(Path(x).parent) for x in paths] if paths else [s.source_dir]
                if not append or self.work is None:
                    self._new_work(source, list(dict.fromkeys(roots)))
                    if not append:
                        self._clear_session()
                    self.source = source
                else:
                    self.roots += [r for r in dict.fromkeys(roots) if r not in self.roots and not any(files.inside(r, x) for x in self.roots)]
                self._expect(found)
            now = {os.path.normcase(str(f)) for f in found}
            self.fresh = [f for f in self.fresh if os.path.normcase(f) not in now] if append else []
            self._refined = False
            p.roots = list(self.roots)
            self.emit("source", source=self.source, total=len(found) + (len(self.tracks) if append else 0))
            t0 = time.time()
            if half:
                self.finish_partial(p, half)
            tracks = p.analyze(found, refine=False)
            lost = [r for r in self.roots if not files.reach(r)]
            if lost:                                                                    # disque débranché : ce qui a raté faute de fichier est à refaire
                self._cut = True
                bad = [t for t in tracks if any(files.inside(t.path, r) for r in lost) and (t.status == ST_ERROR or getattr(t, "_partial", False) or (
                    s.audio_analysis and not t.sound and not t.is_video and (t.duration or 0) <= analysis.LONG_TRACK))]
                self._expect([t.path for t in bad])
                self._forget([t for t in bad if t.status == ST_ERROR])
                for t in bad:
                    t._partial, t.error = True, ""                                      # type: ignore[attr-defined]
            self.replan(force=True)
            ready = sum(1 for t in tracks if t.status == ST_READY)
            self.log(f"{len(tracks)} morceau(x) analysé(s) en {time.time() - t0:.0f} s.")
            history.note("analyse", f"Analyse de {len(tracks)} fichier(s)", self.source)
            self.save_work(full=True)
            if lost:
                return "Dossier inaccessible : l'analyse reprendra où elle en est"
            if not job.stop.is_set():
                self._later(lambda: self._refine(p))
                self._paused = self._paused or (lambda: self._listen(list(self.tracks)))
            return f"{ready} morceaux prêts"
        self.start("analyse", "Analyse", job)
        return {}

    def _forget(self, tracks: list[Track]) -> None:
        """Sort des morceaux de la liste (sans rien effacer du disque)."""
        gone = {t.uid for t in tracks}
        with self.lock:
            self.tracks = [t for t in self.tracks if t.uid not in gone]
            for u in gone:
                self.by_uid.pop(u, None)
        with self._dirty_lock:
            self._removed += list(gone)
            self._unsaved_gone |= gone
        self._wake.set()
        self._save_wake.set()

    def _later(self, fn) -> None:
        def go():
            for _ in range(200):                       # attend la fin de la tâche qui l'a demandé
                if not self.busy():
                    break
                time.sleep(0.02)
            try:
                fn()
            except UserError:
                pass
        threading.Thread(target=go, daemon=True).start()

    def _refine(self, p: Pipeline) -> None:
        """Précisions en arrière-plan (année, label, styles encore flous) : on peut déjà ranger."""
        with self.lock:
            tracks = list(self.tracks)

        def job(job: Job):
            p.stop = job.stop
            if p._enricher is not None:
                p._enricher.http.stop = job.stop
            p.progress = lambda i, n, label: self.progress(job, i, n, label)
            p.refine(tracks)
            if not job.stop.is_set():
                self._refined = True
                self.replan(force=True)
                self.save_work(full=True)
                threading.Thread(target=self._learn_sound, args=(p,), daemon=True).start()
        if self.s.online_lookup and self.pipe is p and tracks:
            self.start("affiner", "Précisions en ligne", job, silent=True)
        else:
            self._refined = True
            self._learn_sound(p)

    # ------------------------------------------------------------------ l'oreille (styles reconnus au son)
    def _deaf(self, every: bool = False) -> list[Track]:
        """Morceaux rangés que l'oreille n'a pas encore écoutés (rangés par une ancienne version). `every` : même sans style."""
        return [t for t in self.lib if not t.ear and (t.duration or 0) <= analysis.LONG_TRACK and (every or t.genre
                and t.genre != self.s.unknown_genre and not self.mapper.is_generic(t.genre))]

    def _learn_sound(self, p: Pipeline | None = None, every: bool = False) -> int:
        """Écoute en arrière-plan ta musique déjà rangée, pour apprendre ton classement, puis revoit
        les morceaux encore inconnus de la liste. `every` : pour comparer les sons entre eux (« Dans le même genre »)."""
        todo, styles = self._deaf(every), self.s.style_by_ear and self.s.audio_analysis
        if not (todo and (styles or every) and oreille.available()) or "oreille" in self.jobs or every and self.busy():
            return 0
        if p is not None and not any(t.status == ST_READY and not t.edited and p.is_vague(t) for t in self.tracks):
            return 0                                                 # rien à deviner : ça attendra

        def job(job: Job):
            lib, done = Library(Path(self.s.dest_dir)), [0]
            own = Pipeline(self.s.copy(), log=self.log, stop_event=job.stop)

            def one(t: Track):
                if job.stop.is_set():
                    return
                if own.give_ear(t):
                    with self.lock:
                        lib.update(t.path, ear=t.ear)
                done[0] += 1
                self.progress(job, done[0], len(todo))
            with ThreadPoolExecutor(max_workers=calme.few()) as ex:
                list(ex.map(one, todo))
            with self.lock:
                tracks = list(self.tracks)
            n = 0
            if tracks and styles and not job.stop.is_set() and not self.busy() and self.pipe is not None:
                n = self.pipe.hear(tracks)
                self.replan()
            return f"{n} style(s) reconnu(s) au son" if n else ""
        self.start("oreille", "J'apprends le son de ta bibliothèque", job, silent=True)
        return len(todo)

    # ------------------------------------------------------------------ la voix et l'ambiance
    def _moods(self, tracks: list[Track], lib: Library | None = None) -> list[Track]:
        """Met à jour l'ambiance de ces morceaux (et la base, pour ceux de la bibliothèque)."""
        changed = ambiance.fill(tracks, self.mapper)
        mine = [t for t in changed if getattr(t, "_from_library", False)]
        if mine and self.s.dest_dir and not self.lib_away:
            lib = lib or Library(Path(self.s.dest_dir))
            with self.lock, lib.batch():
                for t in mine:
                    lib.update(t.path, mood=t.mood)
        return changed

    def _unheard(self, tracks: list[Track], voice: bool = True) -> list[Track]:
        """Morceaux où la voix n'a pas encore été cherchée, ou dont le premier temps est à confirmer."""
        voice = voice and voix.available()
        return [t for t in tracks if (voice and not voix.heard(t.voice) or structure.unsure(t.cues)) and not t.is_video
                and 0 < (t.duration or 0) <= analysis.LONG_TRACK and t.status not in (ST_ERROR, ST_PENDING, ST_WORKING)]

    def _hands_off(self, tracks: list[Track]) -> None:
        """Attend que ces fichiers ne soient plus en cours d'écoute (Windows ne déplace pas un fichier ouvert)."""
        self._held |= {os.path.normcase(str(t.path)) for t in tracks}
        for _ in range(200):
            if not self._held & set(self._opened):
                return
            time.sleep(0.05)

    def _listen(self, tracks: list[Track], silent: bool = True) -> int:
        """Confirme le premier temps des morceaux où il n'était pas net, puis cherche où ça chante, en arrière-plan : le
        résultat s'affiche au fur et à mesure."""
        voice = self.s.find_voice or not silent
        todo = list({os.path.normcase(str(t.path)): t for t in self._unheard(tracks, voice)}.values())
        order = lambda t: (not structure.unsure(t.cues), getattr(t, "_from_library", False))      # (les repères, puis les nouveaux)   # noqa: E731
        todo.sort(key=order)
        if not (todo and self.s.audio_analysis) or "voix" in self.jobs:
            return 0

        def job(job: Job):
            root = Path(self.s.dest_dir) if self.s.dest_dir else None
            lib = Library(root) if root and (root / META_DIR / "library.db").exists() else None
            p, done, brain = Pipeline(self.s.copy(), log=self.log, stop_event=job.stop), [0], ambiance.model(self.mapper, self.lib + self.tracks)
            twins: dict[str, list[Track]] = {}
            seen: set[str] = set()

            def one(t: Track):
                k = os.path.normcase(str(t.path))
                seen.add(k)
                if job.stop.is_set() or k in self._held:
                    return
                self._opened[k] = 1
                try:
                    unsure = structure.unsure(t.cues)
                    got = p.give_voice(t, voice)
                finally:
                    self._opened.pop(k, None)
                if got:
                    same = {id(o): o for o in [t, self.by_uid.get(t.uid), *twins.get(k, [])] if o is not None}
                    for o in same.values():
                        o.voice, o.ear = t.voice, o.ear or t.ear
                        if unsure and structure.unsure(o.cues):
                            o.cues = [dict(c) for c in t.cues]
                    ambiance.fill(list(same.values()), self.mapper, brain=brain)
                    if lib and _inside(t.path, root):
                        with self.lock:
                            lib.update(t.path, voice=t.voice, ear=t.ear, mood=t.mood, **({"cues": json.dumps(t.cues)} if unsure else {}))
                    self.touch(*[o for o in same.values() if o.uid in self.by_uid])
                with self.lock:
                    done[0] += 1
                self.progress(job, done[0], len(todo))
            left = list(todo)
            while left and not job.stop.is_set():
                twins.clear()
                for o in self.lib + self.tracks:
                    twins.setdefault(os.path.normcase(str(o.path)), []).append(o)
                with ThreadPoolExecutor(max_workers=calme.few() if silent else calme.many()) as ex:
                    list(ex.map(one, left))
                left = [t for t in self._unheard(list(self.tracks), voice) if os.path.normcase(str(t.path)) not in seen]     # arrivés entre-temps
                todo.extend(left)
            if job.stop.is_set():
                return ""
            if "voice" in self.s.full_template or any(c.get("f") in ("voice", "mood") for r in regles.load_all() for c in r["if"]):
                self.replan()
            if any(r.get("f") in ("voice", "mood") for q in smart.load_all() for r in q.get("rules") or []):
                self._write_playlists()
                self.emit("playlists", items=self._playlists())
            sung = sum(1 for t in todo if voix.of_track(t) == voix.KINDS[2])
            return "" if silent else f"{len(todo)} morceau(x) écouté(s), {sung} chanté(s)"
        self.start("voix", "J'écoute où ça chante", job, silent=silent).again = \
            (lambda: self._listen(list(self.tracks))) if silent else (lambda: self._listen([*self.tracks, *self.lib], False))
        return len(todo)

    def _keep_voice(self, t: Track) -> None:
        """Retient ce que la seconde écoute a trouvé pour un morceau de la bibliothèque."""
        root = Path(self.s.dest_dir) if self.s.dest_dir else None
        if root and _inside(t.path, root) and (root / META_DIR / "library.db").exists():
            with self.lock:
                Library(root).update(t.path, voice=t.voice, ear=t.ear, cues=json.dumps(t.cues) if t.cues else "")
        self.touch(t)

    def api_voices(self) -> dict:
        return {"left": sum(not voix.heard(t.voice) for t in self._unheard(self.lib)), "running": "voix" in self.jobs, "ready": voix.available()}

    def api_voices_listen(self) -> dict:
        """Cherche la voix dans toute la bibliothèque."""
        self._need_library()
        self.cancel("voix", 6)
        return {"n": self._listen([*self.tracks, *self.lib], silent=False)}

    def api_mood(self, uids: list, mood: str = "") -> dict:
        """Ton choix d'ambiance ("" : revenir à l'estimation). Les morceaux qui sonnent pareil suivent."""
        if mood and mood not in ambiance.MOODS:
            raise UserError("Ambiance inconnue.")
        ts, store = self.many(uids), marks.get()
        for t in ts:
            store.set_mood(t.artist, t.title, mood)
        everyone = self.lib + [t for t in self.tracks if t.status not in (ST_ERROR, ST_PENDING, ST_WORKING)]
        changed = self._moods(everyone)
        self.replan()
        self.touch(*ts, *changed)
        if any(getattr(t, "_from_library", False) for t in changed) and any(
                r.get("f") == "mood" for q in smart.load_all() for r in q.get("rules") or []):
            self._write_playlists()
            self.emit("playlists", items=self._playlists())
        chosen = {t.uid for t in ts}
        return {"n": len(ts), "also": sum(1 for t in changed if t.uid not in chosen)}

    def api_ear_learn(self) -> dict:
        return {"n": self._learn_sound()}

    def api_ear(self) -> dict:
        """Ce que l'oreille connaît, et sa fiabilité mesurée sur ta propre musique."""
        if not oreille.available():
            return {"ready": False}
        e = oreille.Ear(self.mapper, Pipeline(self.s.copy(), log=self.log).ear_examples([]))
        return {"ready": True, "n": sum(e.count.values()), "styles": len(e.known), "right": round(e.right, 3), "said": e.said, "tested": e.n,
                "sure": e.sure, "deaf": len(self._deaf()), "top": sorted(e.count.items(), key=lambda x: -x[1])[:12]}

    @staticmethod
    def _expand(p: Pipeline, paths: list) -> list[Path]:
        out = []
        for x in paths:
            x = Path(x)
            if x.is_dir():
                out += p.scan(x)
            elif x.is_file():
                out.append(x)
        return list(dict.fromkeys(out))

    def replan(self, force: bool = False) -> None:
        """Recalcule où ira chaque morceau (après une correction ou un changement de réglage)."""
        with self.lock:
            tracks = list(self.tracks)
        if not tracks or (self.busy() and not force):
            return
        before = {t.uid: (t.dest, t.status, t.duplicate_of) for t in tracks}
        if self.pipe is None:                                            # (gardé : sinon tout serait recalculé à chaque correction)
            self.pipe = Pipeline(self.s.copy(), log=self.log)
            self.pipe.mapper = self.mapper                               # (le même partout : ce qui est retenu sert aux deux)
        p = self.pipe
        p.s = self.s.copy()
        try:
            self.relocate = p.plan(tracks, self.lib)
        except Exception as e:
            log_error("Plan de rangement", e)
            self.log(f"⚠ {e}")
            return
        self.touch(*[t for t in tracks if force or before[t.uid] != (t.dest, t.status, t.duplicate_of)])

    def api_clear(self, forget: bool = False) -> dict:
        """Vide la liste. Le travail reste dans « Travaux enregistrés » (sauf `forget`)."""
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours.")
        self.cancel("affiner", 2)
        old = self.work.id if self.work else ""
        self._put_away()
        if forget and old:
            travail.delete(old)
        travail.current("")
        self._clear_session()
        self.source = ""
        self.emit("source", source="", total=0)
        self.tell_work()
        return {"kept": bool(old and not forget)}

    def api_remove(self, uids: list) -> dict:
        """Retire des morceaux de la liste (sans toucher aux fichiers)."""
        ts = [t for t in self.many(uids) if t.uid > 0]
        for t in ts:
            for x in (t.path, getattr(t, "_src", None), getattr(t, "converted_from", None)):
                if x:
                    self.skipped.add(os.path.normcase(str(x)))                 # (« nouveaux fichiers » ne le proposera pas)
                    self.left.pop(os.path.normcase(str(x)), None)
        self._forget(ts)
        self.replan()
        return {"n": len(ts)}

    # ==================================================================================
    # Ranger
    # ==================================================================================
    def api_apply(self, uids: list | None = None) -> dict:
        s = self.s
        if s.organize and not s.dest_dir:
            raise UserError("Choisis d'abord où ranger ta musique.")
        with self.lock:
            tracks = self.many(uids) if uids else list(self.tracks)
        todo = [t for t in tracks if not t.excluded and t.status in (ST_READY, ST_DUPLICATE, ST_UNCHANGED) and (uids or not self.half_done(t))]
        if not todo:
            raise UserError("Aucun morceau à ranger pour l'instant." if not self.left else "Finis d'abord l'analyse : clique sur « Reprendre l'analyse ».")
        self.look(force=True)                                              # (les deux dossiers sont-ils bien là ?)
        gone = self._away_roots()
        if gone and not any(not any(files.inside(t.path, r) for r in gone) for t in todo):
            raise UserError(f"« {short(gone[0])} » n'est pas accessible. Branche le disque : ta liste et tes corrections sont gardées.")
        if s.organize:
            self._need_disk(any_=True)
            if not files.reach(s.dest_dir) and (self.lib or self._known(s.dest_dir)):
                raise Away(s.dest_dir)                                      # (surtout ne pas en recréer une vide)
            try:
                Path(s.dest_dir).mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise UserError(f"Impossible de créer le dossier de la bibliothèque : {e}") from e
            self._note_library(s.dest_dir)
            self._room_for(todo)
        self.cancel("affiner", 8)

        def job(job: Job):
            p = self.new_pipe(job)
            relocate = p.plan(todo if uids else tracks, self.lib)
            t0 = time.time()
            p.may_create, p.then_done, p.roots = False, True, list(self.roots)                 # (jamais de bibliothèque vide à la place d'une qui manque)
            stats = p.apply(todo, relocate)
            if self.save_work(full=True):
                p.done()
            self.log(summary(stats))
            if p.halted and s.dest_dir and not files.reach(s.dest_dir):
                self.away[s.dest_dir] = True                                # (elle existait il y a une seconde : on attend son retour)
            self.load_library()
            last = next((e for e in history.entries() if e["undoable"]), None)
            self.emit("applied", stats=stats, seconds=round(time.time() - t0, 1), undo=last["id"] if last and last["kind"] == "ranger" else "")
            threading.Thread(target=self._copy_library, args=(True,), daemon=True).start()
            left = any(getattr(t, "_pending", False) for t in tracks)
            if left:
                self.replan(force=True)
            if p.halted:
                n = sum(1 for t in self.tracks if not t.excluded and t.status in (ST_READY, ST_DUPLICATE, ST_UNCHANGED))
                self._look_hard = True
                self._look_wake.set()
                raise UserError(f"Rangement arrêté : {p.halted}. {stats['rangés']} rangé(s), il en reste {n} : rien n'est perdu, clique sur Ranger pour continuer.")
            self._paused = self._paused or (lambda: self._listen(list(self.tracks)))
            return summary(stats)
        self.start("ranger", "Rangement", job)
        return {"n": len(todo)}

    def _room_for(self, todo: list[Track]) -> None:
        """Assez de place pour tout copier ? Mieux vaut le savoir avant qu'à la moitié."""
        s, dest = self.s, Path(self.s.dest_dir)
        if s.mode == "move" and todo and files.same_drive(todo[0].path, dest):
            return
        need = sum(t.size for t in todo if not files.inside(t.path, dest))
        room = files.free(dest)
        if 0 <= room < need + 200_000_000:
            raise UserError(f"Pas assez de place : il faut {need / 1e9:.1f} Go, il reste {room / 1e9:.1f} Go sur le disque de ta bibliothèque. "
                            "Libère de la place, ou range seulement une sélection.")

    # ==================================================================================
    # Corrections
    # ==================================================================================
    EDITABLE = {"title": str, "artist": str, "albumartist": str, "album": str, "genre": str, "year": str, "label": str, "comment": str,
                "remixer": str, "key": str, "bpm": float, "energy": int, "tracknumber": int, "color": str}

    def _writable(self, tracks: list[Track]) -> tuple[list[Track], list[Track]]:
        """(morceaux encore à ranger, morceaux déjà dans la bibliothèque)."""
        root = Path(self.s.dest_dir) if self.s.dest_dir else None
        done = [t for t in tracks if getattr(t, "_from_library", False) or t.status in (ST_DONE, ST_DUP_DONE)
                or (t.status == ST_UNCHANGED and _inside(t.path, root))]
        return [t for t in tracks if t not in done], done

    def api_edit(self, uids: list, fields: dict) -> dict:
        """Corrige des attributs. Un morceau déjà rangé est réécrit (et déplacé si besoin) tout de suite."""
        from core import keys as K
        tracks = [t for t in self.many(uids) if t.status not in (ST_ERROR, ST_WORKING)]
        if not tracks:
            raise UserError("Rien à modifier (attends la fin de l'analyse).")
        self._need_disk(tracks)
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours.")
        clean = {}
        for k, v in (fields or {}).items():
            cast = self.EDITABLE.get(k)
            if not cast:
                continue
            try:
                v = cast(str(v).replace(",", ".")) if cast is not str and str(v).strip() else (cast() if cast is not str else str(v).strip())
            except ValueError as e:
                raise UserError(f"Valeur invalide : {v}") from e
            if k == "key" and v:
                pk = K.parse(v)
                if not pk:
                    raise UserError("Tonalité inconnue. Exemples : Am, F#, 8A, La mineur.")
                v = K.name(*pk)
            if k == "genre" and v:
                v = self.mapper.canonical(v) or v
            clean[k] = v
        if not clean:
            return {}
        for t in tracks:
            for k, v in clean.items():
                if k in ("artist", "title"):
                    t.from_filename.discard(k)
                if k == "artist":
                    t.main_artist, t._artist_folder = "", ""             # type: ignore[attr-defined]
                if k == "color":
                    t.color_locked = True
                if k == "comment":
                    t.comment_locked = True
                setattr(t, k, v)
                if k in ("genre", "artist"):
                    t.folder = ""                                        # (le dossier suit de nouveau le modèle)
                if k == "genre":
                    t.genre_raw, t._style_locked = v, True               # type: ignore[attr-defined]
            t.edited = True
        spread = self._learn(tracks, clean["genre"]) if clean.get("genre") else []
        self._commit(tracks, spread)
        return {"n": len(tracks), "spread": len(spread)}

    # ------------------------------------------------------------------ versions d'un même titre
    def api_versions(self) -> dict:
        """Titres présents en plusieurs versions, ta préférée en premier."""
        ts = [t for t in self.pool() if t.artist and t.title]
        store = marks.get()
        return {"items": [{"key": g["key"], "title": g["title"], "artist": g["artist"], "uids": [t.uid for t in g["tracks"]], "chosen": g["chosen"]}
                          for g in versions.families(ts, lambda t: store.preferred(t.artist, t.title), self.s.version_first)]}

    def api_prefer(self, uid: int, on: bool = True) -> dict:
        """« Ma préférée » : cette version passe devant les autres du même titre."""
        t, store = self.get(uid), marks.get()
        k = versions.song_key(t.artist, t.title)
        for o in self.pool():
            if o is not t and k and versions.song_key(o.artist, o.title) == k:
                store.prefer(o.artist, o.title, False)
        store.prefer(t.artist, t.title, bool(on))
        if any(p.get("unique") for p in smart.load_all()):
            self._write_playlists()
            self.emit("playlists", items=self._playlists())
        return self.api_versions()

    # ------------------------------------------------------------------ morceaux à vérifier
    def _ear(self) -> "oreille.Ear | None":
        """L'oreille, avec ta bibliothèque pour exemple (gardée tant que la bibliothèque ne change pas)."""
        if not (self.s.style_by_ear and oreille.available()):
            return None
        sig = (len(self.lib), sum(bool(t.ear) for t in self.lib), hash(tuple(t.genre for t in self.lib)))
        if self._ear_kept[0] != sig:
            p = self.pipe or Pipeline(self.s.copy(), log=self.log)
            self._ear_kept = (sig, oreille.Ear(self.mapper, p.ear_examples([])))
        return self._ear_kept[1]

    def api_heard(self, uids: list) -> dict:
        """« Ça sonne comme » : les styles les plus ressemblants, pour des morceaux déjà rangés aussi."""
        ear, out = self._ear(), {}
        if ear is None:
            return {"items": {}}
        p = self.pipe or Pipeline(self.s.copy(), log=self.log)
        ts = self.many(uids)[:300]
        with ThreadPoolExecutor(max_workers=calme.many()) as ex:
            list(ex.map(p.give_ear, ts))
        for t in ts:
            t._heard = getattr(t, "_heard", None) or ear.guess(t.ear, t.bpm)     # type: ignore[attr-defined]
            if t._heard:
                out[t.uid] = [[g, round(100 * x)] for g, x in t._heard]
        return {"items": out}

    def api_confirm(self, uids: list) -> dict:
        """« C'est bien ça » : garde le style proposé (ou celui que l'oreille propose, s'il est inconnu)."""
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours.")
        self._need_disk(self.many(uids))
        todo = []
        for t in self.many(uids):
            unknown = not t.genre or t.genre == self.s.unknown_genre
            style = t.genre if not unknown else (getattr(t, "_heard", None) or [("", 0)])[0][0]
            if style and t.status not in (ST_ERROR, ST_WORKING):
                t.genre = t.genre_raw = style
                t.edited, t._style_locked, t.doubt, t.folder = True, True, "", ""        # type: ignore[attr-defined]
                if self.s.learn_corrections:
                    learn.remember(t.artist, t.title, style)
                todo.append(t)
        if todo:
            self._commit(todo)
        return {"n": len(todo)}

    def api_inverted(self) -> dict:
        """Morceaux rangés dont le titre et l'artiste semblent échangés (rangés par une ancienne version)."""
        ok = set(self.ui.get("sens_ok") or [])
        return {"items": [{"uid": t.uid, "was": [t.artist, t.title], "artist": a, "title": b}
                          for t, a, b in identity.inverted(self.lib) if f"{t.artist}|{t.title}" not in ok]}

    def api_inverted_fix(self, items: list, ok: list = ()) -> dict:
        """Remet à l'endroit `items` ([{uid, artist, title}]) ; `ok` : ceux à laisser comme ils sont."""
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours.")
        self._need_disk(any_=True)
        todo = []
        for x in items or []:
            t, a, b = self.by_uid.get(int(x["uid"])), str(x.get("artist") or "").strip(), str(x.get("title") or "").strip()
            if t and getattr(t, "_from_library", False) and a and b:
                t.artist, t.title, t.edited = a, b, True
                t.main_artist = t._artist_folder = ""                    # type: ignore[attr-defined]
                todo.append(t)
        keep = [f"{t.artist}|{t.title}" for t in self.many(ok or [])]
        if keep:
            self.api_remember({"sens_ok": sorted(set(self.ui.get("sens_ok") or []) | set(keep))})
        if todo:
            self._commit(todo)
        return {"n": len(todo)}

    # ------------------------------------------------------------------ styles arrivés avec une nouvelle version
    def api_restyle(self) -> dict:
        """Morceaux rangés à qui un style ajouté depuis irait mieux (« Retro House », classés dans House ou Trance)."""
        ok, out = set(self.ui.get("style_ok") or []), []
        for t in list(self.lib):
            st, why = fresh_style(t, self.mapper)
            if st and f"{t.artist}|{t.title}|{st}" not in ok:
                out.append({"uid": t.uid, "to": st, "why": why})
        return {"items": out}

    def api_restyle_fix(self, uids: list, ok: list = ()) -> dict:
        """Passe `uids` dans leur nouveau style (déplacés et annulables) ; `ok` : ceux à laisser où ils sont."""
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours.")
        self._need_disk(any_=True)
        todo, keep = [], []
        for t in self.many(uids or []):
            st, _why = fresh_style(t, self.mapper)
            if st and getattr(t, "_from_library", False):
                t.genre = t.genre_raw = st
                t.folder, t.edited = "", True
                todo.append(t)
        for t in self.many(ok or []):
            st, _why = fresh_style(t, self.mapper)
            if st:
                keep.append(f"{t.artist}|{t.title}|{st}")
        if keep:
            self.api_remember({"style_ok": sorted(set(self.ui.get("style_ok") or []) | set(keep))})
        if todo:
            self._commit(todo)
        return {"n": len(todo)}

    def _fresh_styles(self) -> None:
        """Liste commencée avant une mise à jour : les styles arrivés depuis sont reconnus sans réanalyser. Rien n'a encore bougé."""
        hit = []
        for t in self.tracks:
            if t.status != ST_READY or t.edited or getattr(t, "_style_locked", False) or getattr(t, "_ruled", None):
                continue
            st, why = fresh_style(t, self.mapper)
            if st:
                t.genre = t.genre_raw = st
                t._style_score, t._rival = 5.0, ("", 0.0)                # type: ignore[attr-defined]
                t.folder = ""
                t.add_source(why)
                hit.append(t)
        if hit:
            self.touch(*hit)
            self.log(f"{len(hit)} morceau(x) de la liste passé(s) dans un style ajouté par la mise à jour.")

    # ------------------------------------------------------------------ tes règles de rangement
    def _rule_effects(self, rules: list[dict]) -> tuple[dict, list[Track]]:
        """({id de règle: [morceaux de la liste, morceaux rangés]}, morceaux rangés qui changeraient)"""
        n: dict[str, list[int]] = {r["id"]: [0, 0] for r in rules}
        root, change = Path(self.s.dest_dir) if self.s.dest_dir else None, []
        for i, ts in enumerate((self.tracks, self.lib)):
            for t in ts:
                if i == 0 and (t.is_video or t.status in (ST_ERROR, ST_DONE, ST_DUP_DONE)):
                    continue
                d = regles.decide(t, rules, style=not regles.chosen_by_hand(t))
                for rid in set(d["by"].values()):
                    n[rid][i] += 1
                if i and d["by"] and root and _inside(t.path, root):
                    here = t.path.relative_to(root).parent.as_posix()
                    if d.get("style") and d["style"] != t.genre or d.get("folder") and d["folder"].lower() != here.lower() \
                            or any(x.lower() not in {y.lower() for y in t.labels} for x in d.get("labels", [])):
                        change.append(t)
        return n, change

    def api_rules(self) -> dict:
        rules = regles.load_all()
        n, change = self._rule_effects(rules)
        return {"items": [{**r, "list": n[r["id"]][0], "lib": n[r["id"]][1]} for r in rules], "change": len(change)}

    def api_rule_preview(self, rule: dict) -> dict:
        """Morceaux concernés par une règle en cours d'écriture (sans rien changer)."""
        r = regles.tidy(rule)
        if not regles.complete({**r, "to": r["to"] or "x"}):
            return {"uids": [], "ready": False}
        hit = [t.uid for t in self.tracks + self.lib if not t.is_video and t.status != ST_ERROR and regles._fits(r, regles.row_of(t))]
        return {"uids": hit, "ready": True}

    def api_rule_save(self, rule: dict) -> dict:
        r = regles.tidy(rule)
        if not regles.complete(r):
            raise UserError("Il manque une condition ou un résultat à cette règle.")
        if r["then"] == "style":
            r["to"] = self.mapper.canonical(r["to"]) or r["to"]
        regles.save(r)
        return self._rules_changed()

    def api_rule_delete(self, id: str) -> dict:                              # noqa: A002
        regles.delete(id)
        return self._rules_changed()

    def api_rules_order(self, ids: list) -> dict:
        regles.reorder(ids)
        return self._rules_changed()

    def _rules_changed(self) -> dict:
        self.emit("rules", items=regles.load_all())
        self.replan()
        self.touch(*[t for t in self.tracks if t.status in (ST_READY, ST_DUPLICATE, ST_UNCHANGED)])
        return self.api_rules()

    def api_rules_apply(self) -> dict:
        """Applique les règles à ce qui est déjà rangé (annulable dans l'historique)."""
        self._need_library()
        rules = regles.load_all()
        _n, todo = self._rule_effects(rules)
        if not todo:
            return {"n": 0}

        def job(job: Job):
            self.progress(job, 0, len(todo), "Rangement")
            self._rewrite(todo, job, f"Tes règles : {len(todo)} morceau(x)")
            return f"{len(todo)} morceau(x) rangé(s) selon tes règles"
        self.start("reorganiser", "Tes règles", job)
        return {"n": len(todo)}

    # ------------------------------------------------------------------ pub des packs (bibliothèque)
    def api_packs(self) -> dict:
        """Ce qui porte encore la pub d'un pack, et le résultat de la dernière recherche."""
        n = sum(1 for t in self.lib if pubs.is_ad_album(t.album) or pubs.clean_text(t.comment) != t.comment)
        return {"n": n, "items": self._pack_items(), "running": "packs" in self.jobs, "done": self._packs_seen}

    def _pack_items(self) -> list[dict]:
        out = []
        for uid, c in list(self._packs.items()):
            t = self.by_uid.get(uid)
            if t is None or not getattr(c, "_ads", None):
                continue
            ads = c._ads
            out.append({"uid": uid, "was": {"album": ads.get("album", ""), "logo": "cover" in ads, "text": ads.get("comment", "")},
                        "now": {"album": c.album, "year": c.year, "cover": bool(c.cover_file)}, "ok": bool(c.album or c.cover_file)})
        return out

    def api_packs_check(self) -> dict:
        """Cherche les vrais albums et les vraies pochettes. Rien n'est écrit avant ton accord."""
        self._need_library()
        import copy

        def job(job: Job):
            lib = list(self.lib)
            p = Pipeline(self.s.copy(), log=self.log, stop_event=job.stop)
            self.progress(job, 0, len(lib), "Lecture des pochettes")
            done = [0]

            def look(t: Track):
                c = copy.copy(t)
                c.sources, c._ads = list(t.sources), {}
                try:
                    c._cover_sig = pubs.cover_sig(tags.get_embedded_cover(t.path) or b"")
                except Exception:
                    c._cover_sig = ""
                pubs.strip(c)
                done[0] += 1
                if done[0] % 20 == 0:
                    self.progress(job, done[0], len(lib), "Lecture des pochettes")
                return c
            with ThreadPoolExecutor(max_workers=8) as ex:
                clones = list(ex.map(look, lib))
            pubs.mark_logos(clones, 3)                                 # (deux morceaux peuvent venir du même vrai album)
            todo = [c for c in clones if c._ads]
            self._packs, self._packs_seen = {c.uid: c for c in todo}, True
            if not todo or job.stop.is_set():
                self.emit("packs", items=self._pack_items())
                return "" if job.stop.is_set() else "Aucune pub de pack : ta bibliothèque est propre"
            done[0], shown = 0, [time.time()]

            def real(c: Track):
                if job.stop.is_set():
                    return
                try:
                    if self.s.online_lookup:
                        p.enricher.enrich(c)
                        if getattr(c, "_pending", False):
                            p.enricher.complete(c)
                        if getattr(c, "_ad_cover", False) or not c.has_cover:       # une vraie pochette ne change pas
                            p.enricher.fetch_cover(c)
                except Exception as e:
                    log_error(f"Pub {c.path}", e)
                with self.lock:
                    done[0] += 1
                self.progress(job, done[0], len(todo), "Recherche des vrais albums")
                if time.time() - shown[0] > 1.2:
                    shown[0] = time.time()
                    self.emit("packs", items=self._pack_items())
            with ThreadPoolExecutor(max_workers=8) as ex:
                list(ex.map(real, todo))
            self.emit("packs", items=self._pack_items())
            return f"{len(todo)} morceau(x) avec la pub d'un pack"
        self.start("packs", "Pub des packs", job)
        return {}

    def api_packs_apply(self, uids: list) -> dict:
        """Écrit les vraies infos dans les morceaux choisis."""
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours.")
        todo = []
        for u in uids or []:
            t, c = self.by_uid.get(int(u)), self._packs.get(int(u))
            if t is None or c is None:
                continue
            for f in ("album", "albumartist", "label", "comment", "grouping", "composer", "year"):
                setattr(t, f, getattr(c, f))
            t._ads, t._ad_cover = dict(c._ads), getattr(c, "_ad_cover", False)
            t.has_cover = c.has_cover
            if c.cover_file:
                t.cover_file, t.cover_source, t._cover_embedded = c.cover_file, c.cover_source, False
            todo.append(t)
        if not todo:
            return {"n": 0}

        def job(job: Job):
            self.progress(job, 0, len(todo), "Écriture")
            self._rewrite(todo, job, f"Pub des packs enlevée : {len(todo)} morceau(x)")
            for t in todo:
                self._packs.pop(t.uid, None)
                t._ads = {}
            self.emit("packs", items=self._pack_items())
            return f"{len(todo)} morceau(x) sans pub"
        self.start("reorganiser", "Pub des packs", job)
        return {"n": len(todo)}

    # ------------------------------------------------------------------ versions longues manquantes
    def _finder(self) -> longues.Finder:
        if self._longs is None:
            self._longs = longues.Finder(Deezer(HttpClient(self.s.contact_email, HttpCache())))
        return self._longs

    def api_longs(self) -> dict:
        f = self._finder()
        todo = f.wanted(self.lib)
        items, left = f.results(self.lib, todo)
        return {"items": items, "left": left, "alone": f.alone(self.lib, todo), "total": len(todo), "running": "longues" in self.jobs}

    def api_longs_check(self) -> dict:
        self._need_library()
        f, shown = self._finder(), [time.time()]

        def found():
            if time.time() - shown[0] > 1.2:
                shown[0] = time.time()
                items, left = f.results(self.lib)
                self.emit("longs", items=items, left=left)

        def job(job: Job):
            f.deezer.http.stop = job.stop
            try:
                f.check(self.lib, lambda i, n: self.progress(job, i, n), job.stop, found)
            except ConnectionError as e:
                raise UserError(str(e)) from e
            items, left = f.results(self.lib)
            self.emit("longs", items=items, left=left)
            return f"{len(items)} version(s) longue(s) trouvée(s)"
        self.start("longues", "Versions longues", job)
        return {}

    def api_longs_hide(self, key: str, back: bool = False) -> dict:
        self._finder().hide(key, back)
        return self.api_longs()

    def _learn(self, tracks: list[Track], style: str) -> list[Track]:
        """Retient la correction, et l'applique aux morceaux du même artiste au style encore vague."""
        if not self.s.learn_corrections:
            return []
        for t in tracks:
            learn.remember(t.artist, t.title, style)
        ks = {k for t in tracks for k in artist_keys(t.artist)}
        out = []
        for o in self.tracks:
            if o in tracks or getattr(o, "_style_locked", False) or o.status in (ST_ERROR, ST_DONE, ST_WORKING):
                continue
            if (not o.genre or o.genre == self.s.unknown_genre or self.mapper.is_generic(o.genre)) and ks & set(artist_keys(o.artist)):
                o.genre, o.edited = style, True
                o.add_source("tes corrections (artiste)")
                out.append(o)
        if out:
            self.log(f"Style « {style} » appliqué aussi à {len(out)} autre(s) morceau(x) du même artiste.")
        return out

    def _commit(self, tracks: list[Track], also: list[Track] = ()) -> None:
        """Enregistre des corrections : la liste à trier est replanifiée, la bibliothèque réécrite."""
        self.touch(*tracks)                                              # (la ligne change tout de suite, son dossier suit)
        _todo, done = self._writable(tracks)
        if done:
            self._rewrite(done)
        self.replan()
        self.touch(*tracks, *also)

    def _rewrite(self, tracks: list[Track], job: Job | None = None, label: str = "") -> None:
        """Réécrit les attributs de morceaux déjà rangés, et les déplace si leur dossier change (annulable)."""
        self._need_disk(any_=True)
        s = self.s.copy()
        s.detect_duplicates = False
        s.write_tags = True
        p = Pipeline(s, log=self.log)
        p.may_create, p.then_done = False, True
        if job is not None:
            p.progress, p.stop = (lambda i, n, label: self.progress(job, i, n, label)), job.stop
        for t in tracks:
            t.status = ST_READY
            t._artist_folder = ""                                        # type: ignore[attr-defined]
        try:
            self._hands_off(tracks)
            p.apply(tracks, p.plan(tracks, self.lib), "corriger", label)
        finally:
            for t in tracks:
                if t.status != ST_ERROR:
                    t.status = "Rangé" if getattr(t, "_from_library", False) else ST_DONE
                t.dest = t.path
            self._held.clear()
        with self._dirty_lock:
            self._unsaved.update({t.uid: t for t in tracks if t.uid > 0})
        if self.save_work():
            p.done()
        self._library_changed(tracks)

    def _library_changed(self, tracks: list[Track]) -> None:
        """Garde la liste de la bibliothèque à jour sans tout relire."""
        ours = {os.path.normcase(str(t.path)) for t in tracks}
        if any(not getattr(t, "_from_library", False) for t in tracks) or len(ours) > 200:
            self.load_library()
        else:
            for t in tracks:
                self.lib_uid[os.path.normcase(str(t.path))] = t.uid
            self.touch(*tracks)

    def api_move_to(self, uids: list, folder: str) -> dict:
        """Morceaux glissés dans un autre dossier : leur style (ou leur artiste) suit. Si le modèle de
        rangement les mettrait quand même ailleurs, le dossier est retenu pour eux."""
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours.")
        folder = regles.clean_folder(folder)
        ts = [t for t in self.many(uids) if t.status not in (ST_ERROR, ST_WORKING, ST_PENDING) and not t.is_video]
        if not folder or not ts:
            return {"n": 0}
        self._need_disk(ts)
        first, level = folder.split("/")[0], self.s.full_template.replace("\\", "/").split("/")[0]
        kind = "" if first == DOUBTS_DIR else "style" if level in ("{style}", "{genre}") else "artist" if level == "{main_artist}" else ""
        style = ""
        if kind == "style":
            style = self.mapper.canonical(first) or (first if first in {t.genre for t in self.lib + self.tracks} else "")
        for t in ts:
            t.folder, t.excluded = "", False
            t._excl_user = True                                          # type: ignore[attr-defined]
            if style and t.genre != style or style and t.doubt:
                t.genre = t.genre_raw = style
                t.edited, t._style_locked, t.doubt = True, True, ""      # type: ignore[attr-defined]
            elif kind == "artist":
                t.main_artist, t.edited, t._artist_folder = first, True, ""      # type: ignore[attr-defined]
        if style:
            self._learn(ts, style)

        def here(t: Track) -> str:
            root = Path(self.s.dest_dir) if self.s.dest_dir else None
            return Path(t.dest).relative_to(root).parent.as_posix() if t.dest and root and _inside(Path(t.dest), root) else ""
        todo, done = self._writable(ts)
        if todo:
            self.replan()
            for t in todo:
                if here(t).lower() != folder.lower():
                    t.folder = folder
            self.replan()
        if done:
            p = Pipeline(self.s.copy(), log=self.log)
            for t in done:
                t.status = ST_READY
            p.plan(done)
            for t in done:
                if here(t).lower() != folder.lower():
                    t.folder = folder
            self._rewrite(done, label=f"{len(done)} morceau(x) dans « {folder} »")
        self.touch(*ts)
        return {"n": len(ts), "style": style}

    def api_exclude(self, uids: list, value: bool = True) -> dict:
        ts = self.many(uids)
        for t in ts:
            t.excluded, t._excl_user = bool(value), True                  # (ton choix passe avant tes règles)
        self.replan()
        self.touch(*ts)
        return {}

    def api_mark(self, uids: list, rating: int | None = None, add: list | None = None, remove: list | None = None) -> dict:
        """Étoiles et étiquettes, écrites tout de suite dans les morceaux déjà rangés."""
        ts = self.many(uids)
        self._need_disk(ts)
        store = marks.get()
        for t in ts:
            if rating is not None:
                t.rating = max(0, min(5, int(rating)))
            if add or remove:
                drop, mine = {x.lower() for x in remove or []}, {x.lower() for x in add or []}
                t.labels = marks.clean([x for x in t.labels if x.lower() not in drop] + list(add or []))
                t._label_no = ((getattr(t, "_label_no", None) or set()) | drop) - mine
                if getattr(t, "_ruled", None) and t._ruled.get("added"):
                    t._ruled["added"] = [x for x in t._ruled["added"] if x.lower() not in drop | mine]
            auto = (getattr(t, "_ruled", None) or {}).get("added") or []       # (mises par tes règles : pas à retenir)
            store.set(t.artist, t.title, t.rating, [x for x in t.labels if x not in auto])
        new = [x for x in marks.clean(add or []) if x.lower() not in {y.lower() for y in self.s.user_labels}]
        if new:
            self.s.user_labels = self.s.user_labels + new
            self.s.save()
            self.emit("settings", settings=self.settings_json())
        self.touch(*ts)
        _todo, done = self._writable(ts)
        if done:
            def write():
                lib = Library(Path(self.s.dest_dir)) if self.s.dest_dir else None
                for t in done:
                    try:
                        t._labels_in_comment, t._note_in_comment = self.s.labels_in_comment, self.s.notes_in_comment          # type: ignore[attr-defined]
                        tags.write_marks(t.path, t)
                        t.size = t.path.stat().st_size
                    except Exception as e:
                        log_error(f"Étoiles {t.path}", e)
                    if lib:
                        lib.update(t.path, rating=t.rating or None, labels="; ".join(t.labels))
                twins = {os.path.normcase(str(t.path)): t for t in done}
                for o in self.lib + self.tracks:                                  # même fichier dans l'autre liste
                    src = twins.get(os.path.normcase(str(o.path)))
                    if src is not None and src is not o:
                        o.rating, o.labels = src.rating, list(src.labels)
                        self.touch(o)
                if lib:
                    lib.smart_playlists()
                self.emit("playlists", items=self._playlists())
            threading.Thread(target=write, daemon=True).start()
        return {}

    # ------------------------------------------------------------------ autres résultats trouvés
    def _enricher(self):
        if self.pipe is None:
            self.pipe = Pipeline(self.s.copy(), log=self.log)
        if "analyse" not in self.jobs and "affiner" not in self.jobs:
            self.pipe.fresh_stop()
        return self.pipe.enricher

    def api_detail(self, uid: int) -> dict:
        return self.detail(self.get(uid))

    def api_spotify_connect(self, id: str = "", secret: str = "") -> dict:              # noqa: A002
        """Enregistre et essaie la clé Spotify. {"ok", "why"}"""
        i, s = "".join((id or "").split()), "".join((secret or "").split())
        if not re.fullmatch(r"[0-9a-fA-F]{32}", i) or not re.fullmatch(r"[0-9a-fA-F]{32}", s):
            raise UserError("Ce ne sont pas les bons codes : le Client ID et le Client secret font 32 caractères chacun.")
        from core.spotify import Spotify
        why = Spotify(self.http(), i, s).check()
        if why.startswith("Spotify refuse cette clé"):
            return {"ok": False, "why": why}
        self.api_settings_set({"spotify_id": i, "spotify_secret": s, "use_spotify": True})
        return {"ok": not why, "why": why}

    def api_deep(self, uids: list) -> dict:
        """Recherche approfondie du style et des infos."""
        ts = [t for t in self.many(uids) if t.status not in (ST_ERROR, ST_WORKING)]
        if not ts:
            raise UserError("Aucun morceau à rechercher.")
        self._need_disk(ts)

        def job(job: Job):
            p = self.pipe or Pipeline(self.s.copy(), log=self.log)
            self.pipe = p
            p.stop = job.stop
            enr = p.enricher
            enr.http.stop = job.stop
            sorted_ = {id(t) for t in self._writable(ts)[1]}
            found, n = [], 0

            def look(t: Track) -> bool:
                if job.stop.is_set():
                    return False
                was = (t.genre, t.cover_file, t.album, t.year, t.artist, t.title)
                # une sélection de morceaux déjà rangés : un style précis ne bouge pas, on complète le reste
                fixed = len(ts) > 1 and id(t) in sorted_ and t.genre not in ("", self.s.unknown_genre) and not self.mapper.is_generic(t.genre)
                p.deep_search(t, enr, keep=fixed)
                return (t.genre, t.cover_file, t.album, t.year, t.artist, t.title) != was
            with ThreadPoolExecutor(4) as ex:
                for i, (t, new) in enumerate(zip(ts, ex.map(look, ts)), 1):
                    self.progress(job, i, len(ts))
                    if new:
                        n += 1
                        if id(t) in sorted_:
                            found.append(t)
                        else:
                            if self.s.embed_cover_on_analysis:
                                p.embed_cover(t)
                            self._commit([t])
                    self.touch(t)
            if found:                                                      # d'un bloc : une seule ligne dans l'historique
                self._rewrite(found, label="Chercher plus loin")
                self.touch(*found)
            return f"{n} morceau(x) complété(s)" if n else "Rien de plus trouvé"
        self.start("approfondir", "Recherche approfondie", job)
        return {}

    def api_cover(self, uids: list, path: str) -> dict:
        ts = self.many(uids)
        self._need_disk(ts)
        try:
            f = covers.store(Path(path).read_bytes(), int(self.s.cover_size or 1000))
        except OSError as e:
            raise UserError(f"Image illisible : {e}") from e
        if not f:
            raise UserError("Image invalide ou trop petite (200 px minimum).")
        p = Pipeline(self.s.copy())
        for t in ts:
            t.cover_file, t.cover_source, t.edited = f, "ton image", True
            t._cover_embedded = False                                    # type: ignore[attr-defined]
            if self.s.embed_cover_on_analysis or getattr(t, "_from_library", False):
                p.embed_cover(t)
        self.touch(*ts)
        return {}

    # ------------------------------------------------------------------ repères
    def api_grid(self, uid: int, pos: float) -> dict:
        """Le premier temps d'une mesure est à `pos` : la grille se recale dessus (le tempo ne change pas)."""
        t = self.get(uid)
        self._need_disk([t])
        g = structure.grid_of(t.cues)
        beat = 60.0 / float((g or {}).get("bpm") or t.bpm or 120)
        new = {"kind": "grid", "name": "Grille", **(g or {}), "pos": round(float(pos) % (4 * beat), 4), "bpm": round(60.0 / beat, 4), "beat": 1, "manual": True}
        new.pop("doubt", None)
        t.cues = [c for c in t.cues or [] if structure.kind_of(c) != "grid"] + [new]
        _todo, done = self._writable([t])
        if done and self.s.dest_dir:
            Library(Path(self.s.dest_dir)).set_cues(t.path, t.cues)
        self.touch(t)
        return {"grid": {"pos": new["pos"], "bpm": new["bpm"], "beat": 1}}

    def api_cues(self, uid: int, action: str, kind: str = "", pos: float = 0.0, index: int = -1, to: float = 0.0, slot: int = -1) -> dict:
        t = self.get(uid)
        self._need_disk([t])
        shown = structure.visible(t.cues, self.s.cue_kinds, self.s.auto_cues)
        if action == "add":
            t.cues = structure.place(t.cues, kind, structure.snap(float(pos), t.cues), slot=int(slot))
        elif action in ("move", "delete"):
            near = min(shown, key=lambda c: abs(float(c.get("pos") or 0) - float(pos)), default=None)
            if near is None:
                raise UserError("Repère introuvable.")
            k, name = structure.kind_of(near), near.get("name", "")
            t.cues = structure.remove(t.cues, near)
            if action == "move":
                t.cues = structure.place(t.cues, k, structure.snap(float(to), t.cues), name, slot=int(near.get("slot", -1)))
        elif action == "clear":
            t.cues = [c for c in t.cues if structure.kind_of(c) == "grid"]
        elif action == "detect":
            if not t.bpm:
                raise UserError("Il faut d'abord connaître le BPM de ce morceau.")
            t.cues = structure.detect_file(t.path, t.bpm)
            if not t.cues:
                raise UserError("Pas de structure nette dans ce morceau.")
        _todo, done = self._writable([t])
        if done and self.s.dest_dir:
            Library(Path(self.s.dest_dir)).set_cues(t.path, t.cues)
        self.touch(t)
        return {"cues": self.cues_json(t)}

    # ==================================================================================
    # Bibliothèque
    # ==================================================================================
    def load_library(self) -> None:
        """Relit la bibliothèque rangée. Les morceaux gardent leur identifiant."""
        root = self.s.dest_dir
        out: list[Track] = []
        if root:
            try:
                out = self._read_library(root)
                for t in out:
                    k = os.path.normcase(str(t.path))
                    if k not in self.lib_uid:
                        self.lib_uid[k] = next(self._neg)
                    t.uid = self.lib_uid[k]
                if out:
                    self._moods(out)
                    listes.heal(root, out)                                 # (les sets enregistrés suivent un fichier qui a bougé)
            except Exception as e:
                log_error("Lecture de la bibliothèque", e)
        with self.lock:
            for t in self.lib:
                self.by_uid.pop(t.uid, None)
            self.lib, self.lib_root = out, root
            for t in out:
                self.by_uid[t.uid] = t
        self.emit("library", items=[self.tj(t) for t in out], root=root)
        self.emit("playlists", items=self._playlists())
        self.tell_work()

    def rows(self) -> list[dict]:
        """Bibliothèque sous forme de lignes (règles des playlists)."""
        return [{"uid": t.uid, "path": str(t.path), "title": t.title, "artist": t.artist, "main_artist": getattr(t, "_artist_folder", "") or main_artist(t),
                 "album": t.album, "genre": t.genre, "bpm": t.bpm, "energy": t.energy, "camelot": t.camelot, "rating": t.rating, "labels": t.labels,
                 "mood": t.mood, "voice_kind": voix.of_track(t), "kick": t.kick, "plays": self.plays_of(t)[0],
                 "year": t.year, "added_at": getattr(t, "_added", ""), "duration": t.duration, "verdict": (t.quality_info or {}).get("verdict", ""),
                 "label": t.label, "comment": t.comment, "mix": t.mix, "version": versions.of_track(t)} for t in self.lib]

    def _need_library(self) -> Path:
        root = self.s.dest_dir
        self._need_disk(any_=True)
        if not root or not (Path(root) / META_DIR / "library.db").exists():
            raise UserError("Range d'abord des morceaux : ta bibliothèque est encore vide.")
        return Path(root)

    def api_library_reload(self) -> dict:
        self.load_library()
        return {"n": len(self.lib)}

    def api_reorg_preview(self, **over) -> dict:
        root = self._need_library()
        s = self.s.copy()
        for k in ("sort_by", "sort_then", "name_format", "artist_min", "template"):
            if k in over:
                setattr(s, k, over[k])
        moves = reorg.preview(root, s)
        folders: dict[str, int] = {}
        for _t, new in moves:
            f = new.relative_to(root).parent.as_posix()
            folders[f] = folders.get(f, 0) + 1
        return {"n": len(moves), "total": len(self.lib), "folders": sorted(folders.items(), key=lambda x: -x[1])[:60],
                "examples": [{"from": t.path.relative_to(root).as_posix(), "to": new.relative_to(root).as_posix()} for t, new in moves[:6]]}

    def api_reorg_apply(self) -> dict:
        root = self._need_library()

        def job(job: Job):
            moves = reorg.preview(root, self.s)
            if not moves:
                return "Tout est déjà au bon endroit."
            uid = {id(t): self.lib_uid.get(os.path.normcase(str(t.path))) for t, _n in moves}

            def moved(t, new):
                if uid.get(id(t)):
                    self.lib_uid[os.path.normcase(str(new))] = uid[id(t)]
            n = reorg.apply(root, self.s, moves, self.log, lambda i, k, label: self.progress(job, i, k, label), job.stop, moved)
            self.load_library()
            return f"{n} morceau(x) déplacé(s)"
        self.start("reorganiser", "Réorganisation", job)
        return {}

    def api_duplicates(self) -> dict:
        lib = Library(self._need_library())
        out = []
        by = {t.path.relative_to(lib.root).as_posix(): t for t in self.lib if _inside(t.path, lib.root)}
        for g in duplicate_groups(lib):
            items = []
            for r in g:
                t = by.get(r["path"])
                items.append({"path": r["path"], "uid": t.uid if t else 0, "br": r.get("bitrate"), "ext": Path(r["path"]).suffix[1:], "dur": r.get("duration"),
                              "score": row_quality(r), "same": bool(r.get("same_sound")), "q": quality.label(t.quality_info if t else {}), "track": self.tj(t) if t else None})
            out.append({"title": g[0].get("title"), "artist": g[0].get("artist"), "items": items})
        return {"groups": out, "unheard": sum(1 for t in self.lib if not t.sound)}

    def api_duplicates_isolate(self, paths: list) -> dict:
        n = isolate_duplicates(self._need_library(), list(paths or []), self.log)
        self.load_library()
        return {"n": n}

    def _sound_check(self, t: Track, lib: Library) -> None:
        """Qualité, bords, volume et signature d'un morceau rangé (repris de la mémoire s'ils y sont)."""
        k = memo.audio_key(t.path)
        m = memo.get(k)
        raw = waves.load(k)
        if m.get("quality") and raw and not m.get("sound"):
            m["sound"] = samesound.sign(raw)
            memo.put(k, sound=m["sound"])
        if not m.get("quality") or not m.get("sound") or "net" not in m["quality"]:
            try:
                probe = quality.Probe()
                y, sr = analysis.decode(t.path, probe)
                f = analysis.features(y, sr)
                raw = waves.from_features(f)
                m = {"quality": {**probe.result(y, sr, t.duration, t.bitrate, t.lossless)}, "loudness": analysis.loudness(f),
                     "sound": samesound.sign(raw)}
                m["quality"].setdefault("net", -99.0)                        # (trop court pour juger la fin)
                m["quality"].setdefault("debut", 0.0)
                m["quality"].setdefault("fin", 0.0)
                if self.s.style_by_ear and not t.ear:                       # (le son est déjà décodé : autant l'apprendre)
                    m["ear"] = oreille.portrait(y, sr, cues=t.cues) or "-"
                memo.put(k, **m)
                waves.save(k, raw)
            except Exception as e:
                log_error(f"Qualité {t.path}", e)
                m = {"quality": {"verdict": quality.BROKEN, "kbps": 0, "coupure": 0, "problemes": ["fichier illisible"], "sature": 0,
                                 "net": -99.0, "debut": 0.0, "fin": 0.0}}
        kept = {x: v for x, v in (t.quality_info or {}).items() if x in ("officiel", "normal")}
        t.quality_info, t.loudness, t.sound = {**m["quality"], **kept}, m.get("loudness") or 0.0, m.get("sound") or ""
        t.ear = t.ear or m.get("ear") or ""
        with self.lock:
            lib.update(t.path, qinfo=json.dumps(t.quality_info, ensure_ascii=False), loudness=t.loudness or None, sound=t.sound, ear=t.ear)

    # ------------------------------------------------------------------ blancs et fins coupées
    def api_edges(self) -> dict:
        """Morceaux rangés qui commencent ou finissent par un blanc, ou qui s'arrêtent net."""
        items, left = [], 0
        for t in self.lib:
            q = t.quality_info or {}
            left += "net" not in q and (t.duration or 0) <= analysis.LONG_TRACK
            for kind, text, sec in bords.flaws(q, t.duration, t.cues):
                items.append({"uid": t.uid, "kind": kind, "text": text, "sec": sec, "online": round(float(q.get("officiel") or 0))})
        items.sort(key=lambda x: -x["sec"])
        return {"items": items, "left": left, "running": "bords" in self.jobs}

    def api_edges_check(self) -> dict:
        lib = Library(self._need_library())
        todo = [t for t in self.lib if "net" not in (t.quality_info or {}) and (t.duration or 0) <= analysis.LONG_TRACK]

        def job(job: Job):
            done = [0]

            def one(t: Track):
                if job.stop.is_set():
                    return
                self._sound_check(t, lib)
                with self.lock:
                    done[0] += 1
                self.progress(job, done[0], len(todo), "J'écoute le début et la fin")
            with ThreadPoolExecutor(max_workers=calme.many()) as ex:
                list(ex.map(one, todo))
            # Fin suspecte : la même version en ligne dure-t-elle plus longtemps ?
            deezer = Deezer(HttpClient(self.s.contact_email, HttpCache()))
            deezer.http.stop = job.stop
            cut = [t for t in self.lib if "officiel" not in (t.quality_info or {}) and any(x[0] == "coupe" for x in bords.flaws(t.quality_info, t.duration, t.cues))]
            for i, t in enumerate(cut if self.s.online_lookup else []):
                if job.stop.is_set():
                    break
                self.progress(job, i, len(cut), "Je compare avec la durée en ligne")
                keep: list = []
                try:
                    deezer.search(t.artist, t.title, 0, keep=keep, detail=False)
                except Exception as e:
                    log_error(f"Durée {t.path}", e)
                same = [m.duration for m in keep if not m.approx and m.score >= 0.7 and m.duration > 40]
                if same:
                    t.quality_info = {**t.quality_info, "officiel": min(same, key=lambda d: abs(d - t.duration))}
                    with self.lock:
                        lib.update(t.path, qinfo=json.dumps(t.quality_info, ensure_ascii=False))
            r = self.api_edges()
            self.emit("edges", **{**r, "running": False})
            n = len({x["uid"] for x in r["items"]})
            return f"{n} morceau(x) à regarder" if n else "Rien à signaler : tes morceaux sont entiers"
        self.start("bords", "Blancs et fins coupées", job)
        return {}

    def api_edges_ok(self, uid: int, back: bool = False) -> dict:
        """« C'est normal » : ce morceau n'est plus signalé."""
        t = self.get(uid)
        t.quality_info = {**(t.quality_info or {}), "normal": not back}
        Library(self._need_library()).update(t.path, qinfo=json.dumps(t.quality_info, ensure_ascii=False))
        self.touch(t)
        return self.api_edges()

    def api_quality_scan(self) -> dict:
        """Mesure la vraie qualité des morceaux de la bibliothèque qui ne l'ont pas encore."""
        lib = Library(self._need_library())
        todo = [t for t in self.lib if not t.quality_info or not t.sound]
        if not todo:
            return {"n": 0}

        def job(job: Job):
            done = [0]

            def one(t: Track):
                if job.stop.is_set():
                    return
                self._sound_check(t, lib)
                with self.lock:
                    done[0] += 1
                self.touch(t)
                self.progress(job, done[0], len(todo))
            with ThreadPoolExecutor(max_workers=calme.many()) as ex:
                list(ex.map(one, todo))
            bad = sum(1 for t in todo if (t.quality_info or {}).get("verdict") in (quality.FAKE, quality.BROKEN, quality.LOW))
            return f"{len(todo)} morceau(x) vérifié(s) : {bad} de qualité douteuse"
        self.start("qualite", "Vérification de la qualité", job)
        return {"n": len(todo)}

    def _stale(self) -> list[Track]:
        """Morceaux rangés que la dernière version de l'écoute n'a pas encore entendus."""
        return [t for t in self.lib if 0 < (t.duration or 0) <= analysis.LONG_TRACK and (not t.key_heard and tonalite.available()
                or t.bpm and structure.outdated(t.cues) and not (t.rb or {}).get("marks"))]

    def api_stale(self) -> dict:
        return {"n": 0 if "reperes" in self.jobs or self.lib_away else len(self._stale())}

    def api_library_relisten(self, everything: bool = False) -> dict:
        """Réécoute la bibliothèque : repères calés au millième, tonalité entendue, grosse caisse. Les fichiers ne changent pas."""
        lib = Library(self._need_library())
        todo = [t for t in self.lib if 0 < (t.duration or 0) <= analysis.LONG_TRACK] if everything else self._stale()
        if not todo or "reperes" in self.jobs:
            return {"n": 0}

        def job(job: Job):
            done, own = [0], Pipeline(self.s.copy(), log=self.log, stop_event=job.stop)

            def one(t: Track):
                k = os.path.normcase(str(t.path))
                if job.stop.is_set() or k in self._held:
                    return
                self._opened[k] = 1
                try:
                    if own.relisten(t):
                        with self.lock:
                            lib.update(t.path, cues=json.dumps(t.cues) if t.cues else "", key_heard=t.key_heard, kick=t.kick or None, thud=t.thud, ear=t.ear)
                        self.touch(t)
                except Exception as e:
                    if os.path.exists(t.path):
                        log_error(f"Réécoute {t.path}", e)
                finally:
                    self._opened.pop(k, None)
                with self.lock:
                    done[0] += 1
                self.progress(job, done[0], len(todo))
            with ThreadPoolExecutor(max_workers=calme.many()) as ex:
                list(ex.map(one, todo))
            if any(r.get("f") == "kick" for q in smart.load_all() for r in q.get("rules") or []):
                self._write_playlists()
                self.emit("playlists", items=self._playlists())
            n = len(self._clashes())
            return f"{done[0]} morceau(x) réécouté(s)" + (f", {n} tonalité(s) à regarder" if n else "")
        self.start("reperes", "Je réécoute ta bibliothèque", job).again = lambda: self.api_library_relisten()
        return {"n": len(todo)}

    # ------------------------------------------------------------------ tonalités
    def _clashes(self) -> list[Track]:
        """Morceaux dont la tonalité écrite n'est pas celle que j'entends."""
        return [t for t in self.pool() if t.status != ST_ERROR and keys.other(t.key, t.key_heard)]

    def api_keys(self) -> dict:
        items = []
        for t in self._clashes():
            k, sure = keys.other(t.key, t.key_heard)
            items.append({"uid": t.uid, "key": t.key, "cam": t.camelot, "heard": k, "hcam": keys.camelot(*keys.parse(k)), "sure": round(100 * sure),
                          "fr": t.key_fr, "hfr": keys.name_fr(*keys.parse(k)), "near": keys.camelot(*keys.parse(k)) in smart.compatible_keys(t.camelot)})
        items.sort(key=lambda x: (x["near"], -x["sure"]))
        return {"items": items, "left": len(self._stale()), "running": "reperes" in self.jobs}

    def api_keys_take(self, uids: list) -> dict:
        """Prend la tonalité entendue à la place de celle du fichier."""
        by: dict[str, list[int]] = {}
        for t in self.many(uids):
            k = keys.unpack(t.key_heard)[0]
            if k and keys.parse(k) != keys.parse(t.key):
                by.setdefault(k, []).append(t.uid)
        if not by:
            raise UserError("Rien à changer : je n'entends pas d'autre tonalité.")
        n = 0
        for k, ids in by.items():
            n += self.api_edit(ids, {"key": k}).get("n", 0)
        return {"n": n}

    def api_keys_keep(self, uids: list) -> dict:
        """« La mienne est la bonne » : on n'en reparle plus."""
        ts = self.many(uids)
        root = Path(self.s.dest_dir) if self.s.dest_dir else None
        lib = Library(root) if root and (root / META_DIR / "library.db").exists() else None
        for t in ts:
            t.key_heard = keys.pack(keys.name(*keys.parse(t.key)), 1.0) if keys.parse(t.key) else ""
            if lib and _inside(t.path, root):
                with self.lock:
                    lib.update(t.path, key_heard=t.key_heard)
        self.touch(*ts)
        return {"n": len(ts)}

    def api_library_restyle(self) -> dict:
        """Remet toute la bibliothèque dans « Trier » pour revoir les styles (rien ne bouge avant Ranger)."""
        root = self._need_library()
        return self.api_analyze(paths=[str(t.path) for t in self.lib if _inside(t.path, root)])

    # ------------------------------------------------------------------ playlists intelligentes
    def _playlists(self) -> list[dict]:
        rows = self.rows()
        out = []
        for p in smart.load_all():
            sel = smart.select(p, rows)
            out.append({**p, "desc": smart.describe(p), "uids": [r["uid"] for r in sel]})
        return sorted(out, key=lambda p: p["name"].lower())

    def _write_playlists(self) -> None:
        root = self.s.dest_dir
        if root and (Path(root) / META_DIR / "library.db").exists():
            try:
                Library(Path(root)).smart_playlists()
            except OSError as e:
                log_error("Playlists", e)

    def api_playlist_save(self, playlist: dict) -> dict:
        p = smart.save(playlist)
        self._write_playlists()
        items = self._playlists()
        self.emit("playlists", items=items)
        return {"id": p["id"]}

    def api_playlist_delete(self, id: str) -> dict:                      # noqa: A002
        smart.delete(id)
        self._write_playlists()
        self.emit("playlists", items=self._playlists())
        return {}

    def api_playlist_preview(self, playlist: dict) -> dict:
        sel = smart.select(playlist, self.rows())
        return {"uids": [r["uid"] for r in sel], "desc": smart.describe(playlist)}

    # ==================================================================================
    # Mixer
    # ==================================================================================
    def pool(self, source: str = "both") -> list[Track]:
        """Morceaux utilisables pour mixer, sans compter deux fois un morceau déjà rangé."""
        out, seen = [], set()
        for t in (self.lib if source != "table" else []) + ([x for x in self.tracks if not x.is_video] if source != "library" else []):
            if t.status in (ST_ERROR, ST_WORKING, ST_PENDING):
                continue
            k = os.path.normcase(str(t.path))
            if k not in seen:
                seen.add(k)
                out.append(t)
        return out

    def api_compatible(self, uid: int, limit: int = 60) -> dict:
        t = self.get(uid)
        if not t.camelot or not t.bpm:
            raise UserError("Il faut la tonalité et le BPM de ce morceau (lance l'analyse).")
        return {"items": [{"uid": r["track"].uid, "score": round(r["score"], 3), "key": r["key"], "tempo": r["tempo"], "energy": r["energy"]}
                          for r in djtools.compatible(t, self.pool(), limit)]}

    def _need_audio(self, tracks: list[Track]) -> None:
        for t in tracks:
            if not Path(t.path).exists():
                raise UserError(f"Fichier introuvable : {t.path.name}")

    def api_mix_plan(self, uids: list, options: dict | None = None, id: str = "") -> dict:   # noqa: A002
        """Prépare un mix (deux morceaux : un essai de transition ; plus : AutoMix)."""
        ts = self.many(uids)
        if len(ts) < 1:
            raise UserError("Ajoute des morceaux au mix.")
        self._need_audio(ts)
        o = options or {}
        done, p = [0], Pipeline(self.s.copy(), log=self.log)
        self._mix_turn = turn = object()                                 # seule la dernière demande compte : les réglages
        fresh = lambda: self._mix_turn is turn                           # changés vite ne s'empilent plus          # noqa: E731

        def one(t: Track):
            try:
                if not fresh():
                    raise mixer.Outdated
                if p.give_voice(t, self.s.find_voice):
                    self._keep_voice(t)
                return mixer.prepare(t, wanted=fresh)
            except mixer.Outdated:
                raise
            except Exception as e:
                log_error(f"Mix {t.path}", e)
                raise UserError(f"Impossible de préparer « {t.display_name} » : {e}") from e
            finally:
                done[0] += 1
                if fresh():
                    self.emit("mixprep", done=done[0], total=len(ts))
        try:
            with ThreadPoolExecutor(max_workers=min(8, calme.many())) as ex:
                decks = list(ex.map(one, ts))
        except mixer.Outdated:
            return {"old": True}
        if not fresh():
            return {"old": True}
        try:
            m = mixer.Mix(decks, bars=int(o.get("bars") or self.s.mix_bars), kind=o.get("kind") or "auto",
                          bass_swap=bool(o.get("bassSwap", self.s.mix_bass_swap)), level=bool(o.get("level", self.s.mix_level)),
                          play_bars=int(o.get("playBars", 0)), edits=o.get("edits") or {}, apart=self.s.mix_voices)
        except mixer.MixError as e:
            raise UserError(str(e)) from e
        self._shelve("mixes", m.id, m, 3)
        for k, x in list(self.mixes.items()):                            # les transitions des mix d'avant se recalculent au besoin
            if k != m.id and k != self._live.get("mixes"):
                x.forget()
        threading.Thread(target=lambda: self._warm(m, 0), daemon=True).start()
        return m.describe()

    def _shelve(self, shelf: str, id: str, x, keep: int) -> None:              # noqa: A002
        """Garde les derniers mix (ou mashups) préparés, et toujours celui qu'on écoute : on peut donc changer
        des transitions pendant l'écoute, l'ancien mix continue jusqu'au bout."""
        with self.lock:
            d = getattr(self, shelf)
            d[id] = x
            for k in [k for k in d if k != self._live.get(shelf)][:-keep]:
                d.pop(k, None)

    def heard(self, shelf: str, id: str):                                       # noqa: A002
        x = getattr(self, shelf).get(id)
        if x is not None:
            self._live[shelf] = id
        return x

    def _warm(self, m: mixer.Mix, pos: int) -> None:
        try:
            m.warm(pos, lambda: self.mixes.get(m.id) is m and (m.id == self._live.get("mixes") or m.id == next(reversed(self.mixes), "")))
        except Exception as e:
            log_error("Préparation d'une transition", e)

    def api_mix_warm(self, id: str, pos: float = 0.0) -> dict:             # noqa: A002
        m = self.mixes.get(id)
        if m:
            threading.Thread(target=lambda: self._warm(m, int(pos * mixer.SR)), daemon=True).start()
        return {}

    def api_mix_export(self, id: str, name: str = "", path: str = "") -> dict:  # noqa: A002
        m = self.mixes.get(id)
        if not m:
            raise UserError("Prépare d'abord le mix.")
        name = safe_component(name or time.strftime("Mix %Y-%m-%d %Hh%M"))
        out = Path(path) if path else Path(self.s.dest_dir or Path.home() / "Music") / MIX_DIR / f"{name}.mp3"

        def job(job: Job):
            a = history.begin("set", f"Mix enregistré : {out.stem}")
            f = m.export(out, self.s.mp3_bitrate, lambda i, n: self.progress(job, int(i / mixer.SR), int(n / mixer.SR), "Enregistrement du mix"), job.stop)
            a.record("create", None, f)
            a.record("create", None, f.with_suffix(".txt"))
            a.finish()
            self.toast(f"Mix enregistré : {f.name}", "ok", path=str(f))
            return f"Mix enregistré : {f.name}"
        self.start("exporter", "Enregistrement du mix", job)
        return {}

    def api_set_build(self, minutes: int = 60, curve: str = "montée", start: int = 0, styles: list | None = None, bpm: list | None = None,
                      source: str = "both", labels: list | None = None, rating: int = 0, uids: list | None = None) -> dict:
        pool = self.many(uids) if uids else self.pool(source)
        if labels:
            want = {x.lower() for x in labels}
            pool = [t for t in pool if want & {x.lower() for x in t.labels}]
        if rating:
            pool = [t for t in pool if t.rating >= rating]
        first = self.by_uid.get(int(start)) if start else None
        chain = djtools.build_set(pool, float(minutes), curve, first, set(styles or []) or None, tuple(bpm) if bpm and len(bpm) == 2 else None,
                                  self.s.mix_play_bars)
        if len(chain) < 2:
            raise UserError("Pas assez de morceaux avec un BPM et une tonalité pour faire un set.")
        if not uids:
            self.s.set_minutes, self.s.set_curve = int(minutes), curve
            self.s.save()
        return {"items": [{"uid": c["track"].uid, "key": c["key"], "tempo": c["tempo"], "free": c["free"]} for c in chain]}

    def api_set_links(self, uids: list) -> dict:
        """Transitions (tonalité, tempo) d'une suite de morceaux dans cet ordre."""
        chain = djtools.relabel([{"track": t} for t in self.many(uids)])
        return {"items": [{"uid": c["track"].uid, "key": c["key"], "tempo": c["tempo"], "free": c["free"]} for c in chain]}

    def api_set_save(self, uids: list, name: str = "", path: str = "") -> dict:
        ts = self.many(uids)
        if not ts:
            raise UserError("Le set est vide.")
        name = safe_component(name or djtools.default_set_name().replace("Set - ", ""))
        root = Path(self.s.dest_dir) if self.s.dest_dir else Path.home() / "Music"
        out = Path(path) if path else root / PLAYLISTS_DIR / f"Set - {name}.m3u8"
        a = history.begin("set", f"Set enregistré : {name} ({len(ts)} morceaux)")
        djtools.save_m3u8([{"track": t} for t in ts], out, name)
        a.record("create", None, out)
        a.finish()
        if (root / META_DIR / "library.db").exists():
            try:
                export_rekordbox(root, self.s, self.log)
            except Exception as e:
                log_error("Export rekordbox", e)
        return {"path": str(out)}

    def api_mashups(self, uid: int = 0, max_pct: float = 4.0, same_style: bool = False, source: str = "both", limit: int = 120) -> dict:
        pairs = mashups.find_pairs(self.pool(source), float(max_pct), bool(same_style), self.by_uid.get(int(uid)) if uid else None, int(limit))
        return {"items": [{"a": p["a"].uid, "b": p["b"].uid, "score": round(p["score"], 3), "key": p["key"], "pct": round(p["pct"], 2), "factor": p["factor"]}
                          for p in pairs]}

    def api_mashup_render(self, a: int, b: int, factor: float = 1.0, bass: str = "a") -> dict:
        ta, tb = self.get(a), self.get(b)
        self._need_audio([ta, tb])
        try:
            with self._mash_lock:                                        # un à la fois : chacun décode deux morceaux entiers
                y, sr, info = mashups.render_preview(ta, tb, float(factor), bass=bass)
        except ValueError as e:
            raise UserError(str(e)) from e
        rid = hashlib.sha1(f"{ta.path}|{tb.path}|{factor}|{bass}".encode()).hexdigest()[:16]
        self._shelve("renders", rid, (y, sr), 6)
        return {"id": rid, "duration": round(len(y) / sr, 2), "drop": round(info["drop"], 2), "approx": info["approx"], "pct": round(info["tempo_pct"], 2)}

    # ==================================================================================
    # Nouveautés, synchro
    # ==================================================================================
    def http(self) -> HttpClient:
        if self._http is None:
            self._http = HttpClient(self.s.contact_email, HttpCache())
        return self._http

    def news(self) -> news.News:
        if self._news is None:
            self._news = news.News(self.http())
        return self._news

    def _news_artists(self) -> list[tuple[str, int]]:
        rows = self.rows() or [{"artist": t.artist, "main_artist": main_artist(t), "rating": t.rating} for t in self.tracks if t.artist]
        return news.library_artists(rows)

    def api_news(self, days: int = 0) -> dict:
        names = self._news_artists()
        return {"items": self.news().cached(names, int(days or self.s.news_days)), "artists": len(names), "last": self.news().last()}

    def api_news_check(self, days: int = 0, force: bool = False) -> dict:
        names = self._news_artists()
        if not names:
            raise UserError("Range ou analyse d'abord des morceaux : je cherche les sorties de TES artistes.")
        self.http().wake()

        def job(job: Job):
            shown = [time.time()]

            def step(i: int, n: int) -> None:                            # les sorties s'affichent au fur et à mesure
                self.progress(job, i, n)
                if time.time() - shown[0] > 1.5:
                    shown[0] = time.time()
                    self.emit("news", items=self.news().cached(names, int(days or self.s.news_days)), artists=len(names), last=0)
            items = self.news().check(names, int(days or self.s.news_days), step, job.stop, bool(force))
            self.emit("news", items=items, artists=len(names), last=self.news().last())
            fresh = sum(1 for i in items if not i["vu"])
            return f"{fresh} nouveauté(s) chez tes artistes"
        self.start("nouveautes", "Nouveautés de tes artistes", job)
        return {}

    def api_news_tracks(self, id: int) -> dict:                            # noqa: A002
        return {"items": self.news().tracks(int(id))}

    def api_news_seen(self, ids: list) -> dict:
        self.news().mark_seen(ids)
        return {}

    def api_sync(self) -> dict:
        try:
            r = sync.run(self.s)
        except (ValueError, OSError) as e:
            raise UserError(str(e)) from e
        got = r["recu"]
        if got["marques"]:
            self._apply_marks()
        if got["reglages"]:
            self.emit("settings", settings=self.settings_json())
            self.replan()
        if got["playlists"]:
            self._write_playlists()
        if got["regles"]:
            self._rules_changed()
        self.emit("playlists", items=self._playlists())
        return r

    def _apply_marks(self) -> None:
        """Étoiles, étiquettes et notes venues d'un autre PC : reportées sur les morceaux d'ici."""
        store, changed, noted = marks.get(), [], []
        rules = [r for r in regles.load_all() if r["then"] == "label"]
        for t in self.lib + self.tracks:
            if store.note(t.artist, t.title) != getattr(t, "_nt", ""):
                (changed if self.s.notes_in_comment else noted).append(t)
            if store.has(t.artist, t.title):
                r, labels = store.get(t.artist, t.title)
                if rules:
                    labels = marks.clean(labels + (regles.decide(t, rules).get("labels") or []))
                if (r, labels) != (t.rating, t.labels):
                    t.rating, t.labels = r, labels
                    if not changed or changed[-1] is not t:
                        changed.append(t)
        root = self.s.dest_dir
        if changed and root and (Path(root) / META_DIR / "library.db").exists():
            lib = Library(Path(root))
            for t in changed:
                if getattr(t, "_from_library", False):
                    try:
                        t._labels_in_comment, t._note_in_comment = self.s.labels_in_comment, self.s.notes_in_comment      # type: ignore[attr-defined]
                        tags.write_marks(t.path, t)
                    except Exception as e:
                        log_error(f"Étoiles {t.path}", e)
                    lib.update(t.path, rating=t.rating or None, labels="; ".join(t.labels))
        self.touch(*changed, *noted)

    def api_sync_places(self) -> dict:
        return {"places": sync.suggestions(), "last": sync.last(), "pc": sync.pc_name(self.s)}

    # ==================================================================================
    # Historique
    # ==================================================================================
    EFFECTS = {
        "ranger": "Les copies faites dans la bibliothèque sont supprimées et les fichiers déplacés reviennent à leur place.",
        "doublons": "Les doublons isolés reviennent à leur place.",
        "archiver": "Les morceaux archivés reviennent à leur place.",
        "renommer": "Les fichiers reprennent leur ancien nom.",
        "reorganiser": "Les morceaux reprennent leur ancien dossier.",
        "corriger": "Les morceaux reprennent leurs anciennes infos, leur ancienne pochette et leur ancien dossier.",
        "convertir": "Les MP3 créés sont supprimés (les originaux restent).",
        "mp3": "Les MP3 sont retirés, et tes originaux reviennent à leur place.",
        "set": "Le fichier créé est supprimé.",
        "reparer": "La version réparée est retirée, et ton fichier d'origine revient à sa place.",
        "extended": "La version fabriquée est supprimée. Le morceau d'origine n'a jamais changé.",
    }

    def api_history(self) -> dict:
        root = self.s.dest_dir
        if root and Path(root).is_dir():
            try:
                history.import_library(root)
            except Exception as e:
                log_error("Import de l'historique", e)
        return {"items": [{"id": e["id"], "time": e.get("time", 0), "kind": e["kind"], "text": history.describe(e), "detail": e.get("detail", ""),
                           "count": e.get("count", 0), "undone": bool(e.get("undone")), "undoable": e["undoable"], "effect": self.EFFECTS.get(e["kind"], "")}
                          for e in history.entries()[:300]]}

    def api_history_ops(self, id: str) -> dict:                             # noqa: A002
        e = next((x for x in history.entries() if x["id"] == id), None)
        return {"ops": [history.op_text(o) for o in (history.ops_of(e) if e else [])[:400]]}

    def api_undo(self, id: str = "") -> dict:                               # noqa: A002
        """Annule une action et toutes les plus récentes (dans l'ordre), ou la dernière."""
        all_ = history.entries()
        if id:
            target = next((e for e in all_ if e["id"] == id), None)
            todo = history.to_undo(target, all_) if target else []
        else:
            todo = [e for e in all_ if e["undoable"]][:1]
        if not todo:
            raise UserError("Rien à annuler.")
        self.cancel("affiner", 5)

        def job(job: Job):
            changes = []
            for i, e in enumerate(todo):
                self.progress(job, i, len(todo))
                try:
                    ch = history.undo(e, log=self.log)
                except Exception as ex:
                    log_error("Annulation", ex)
                    self.log(f"⚠ {history.describe(e)} : {ex}")
                    continue
                self.log(f"↶ {history.describe(e)} : annulé ({ch['count']} fichier(s)).")
                changes.append(ch)
            self._after_undo(changes)
            return f"{sum(c['count'] for c in changes)} fichier(s) remis comme avant"
        self.start("annuler", "Annulation", job)
        return {"n": len(todo)}

    def _after_undo(self, changes: list[dict]) -> None:
        moved, deleted = {}, set()
        for ch in changes:
            for k, v in ch["moved"].items():
                moved[os.path.normcase(k)] = v
            deleted |= {os.path.normcase(x) for x in ch["deleted"]}
        gone = []
        for t in list(self.tracks):
            k, hops = os.path.normcase(str(t.path)), 0
            while k in moved and hops < 6:
                t.path = Path(moved[k])
                k = os.path.normcase(str(t.path))
                hops += 1
                if t.status in (ST_DONE, ST_DUP_DONE, ST_UNCHANGED):
                    t.status, t.dest = ST_READY, None
            if hops:
                t._clean_need = None                                     # type: ignore[attr-defined]
            elif k in deleted:
                src = getattr(t, "_src", "")
                if src and os.path.exists(src):                          # la copie est partie, l'original est là : de nouveau à ranger
                    t.path, t.status, t.dest = Path(src), ST_READY, None
                    st = os.stat(src)
                    t.size, t.mtime = st.st_size, st.st_mtime
                else:
                    gone.append(t.uid)
        if gone:
            self._forget([t for t in self.tracks if t.uid in set(gone)])
        self.load_library()
        self._align()
        self.replan(force=True)

    # ==================================================================================
    # Outils
    # ==================================================================================
    def api_videos(self, uids: list | None = None, paths: list | None = None) -> dict:
        """Convertit des vidéos en MP3, puis les analyse."""
        if not media.available():
            raise UserError(media.why_unavailable())
        ts = self.many(uids) if uids else ([] if paths else [t for t in self.tracks if t.is_video and not t.excluded])
        files = [(t, t.path) for t in ts if t.is_video]
        for p in paths or []:
            p = Path(p)
            for f in (sorted(x for x in p.rglob("*") if media.is_video(x)) if p.is_dir() else [p]):
                files.append((None, f))
        if not files:
            raise UserError("Aucune vidéo à convertir.")

        def job(job: Job):
            a = history.begin("convertir")
            pipe = self.new_pipe(job)
            n = 0
            for i, (t, src) in enumerate(files):
                if job.stop.is_set():
                    break
                self.progress(job, i, len(files), f"Conversion : {src.name}")
                try:
                    out = media.convert_to_mp3(src, bitrate=self.s.mp3_bitrate)
                except Exception as e:
                    log_error(f"Conversion {src}", e)
                    self.log(f"⚠ {src.name} : {e}")
                    continue
                a.record("create", src, out)
                n += 1
                new = pipe.process_one(out)
                new.converted_from = src                                 # type: ignore[attr-defined]
                if t is not None:
                    self.api_remove([t.uid])
                self._on_track(new)
            a.finish()
            self.replan(force=True)
            return f"{n} vidéo(s) convertie(s) en MP3"
        self.start("convertir", "Conversion en MP3", job)
        return {"n": len(files)}

    def api_names_plan(self, mode: str = "clean", uids: list | None = None) -> dict:
        ts = [t for t in (self.many(uids) if uids else self.tracks) if t.uid > 0 and t.status not in (ST_ERROR, ST_WORKING, ST_DONE)]
        self._names = {str(i): r for i, r in enumerate(plan_renames(ts, mode))}
        return {"items": [{"id": k, "uid": r["track"].uid, "from": r["src"].name, "to": r["dst"].name} for k, r in self._names.items()]}

    def api_names_apply(self, items: dict) -> dict:
        """`items` : {id: nouveau nom}."""
        plan = getattr(self, "_names", {})
        todo = []
        for k, name in (items or {}).items():
            r = plan.get(str(k))
            if r and str(name).strip():
                stem = safe_component(re.sub(re.escape(r["src"].suffix) + "$", "", str(name).strip(), flags=re.I), maxlen=150)
                todo.append({**r, "dst": r["src"].with_name(stem + r["src"].suffix)})
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours.")
        a = history.begin("renommer")
        done = apply_renames(todo, a, self.log)
        a.finish()
        m = {os.path.normcase(str(x)): y for x, y in done}
        for t in self.tracks:
            y = m.get(os.path.normcase(str(t.path)))
            if y:
                t.path, t._clean_need = Path(y), None                    # type: ignore[attr-defined]
        self.replan(force=True)
        return {"n": len(done)}

    def api_csv(self, path: str) -> dict:
        n = Library(self._need_library()).export_csv(Path(path), self.s.lang)
        return {"n": n, "path": path}

    def api_rekordbox_export(self) -> dict:
        root = self._need_library()
        out, st = export_rekordbox(root, self.s, self.log)
        history.note("export", f"Export rekordbox : {st['morceaux']} morceau(x), {st['playlists']} playlist(s)", str(out))
        return {"path": str(out), "tracks": st["morceaux"], "playlists": st["playlists"], "skipped": st.get("ignorés", 0), "help": rekordbox.IMPORT_HELP}

    def api_watch(self, on: bool = True) -> dict:
        """Range automatiquement tout nouveau morceau déposé dans le dossier à trier."""
        if not on:
            self.cancel("surveiller")
            return {}
        s = self.s.copy()
        if not (s.source_dir and Path(s.source_dir).is_dir() and s.dest_dir):
            raise UserError("Choisis d'abord le dossier à surveiller et ta bibliothèque.")

        def job(job: Job):
            p = Pipeline(s, log=self.log, stop_event=job.stop)
            old = p.apply

            def applied(tracks, relocate=None):
                r = old(tracks, relocate)
                self.load_library()
                self.toast(f"{r['rangés']} nouveau(x) morceau(x) rangé(s) tout seul(s)", "ok")
                return r
            p.apply = applied                                            # type: ignore[method-assign]
            p.watch()
            return "Surveillance arrêtée"
        self.start("surveiller", "Rangement automatique", job)
        return {}

    def api_restyle_session(self) -> dict:
        """Recalcule les styles de la liste (après un changement de réglages ou de liste de styles)."""
        self.mapper = GenreMapper()
        for t in self.tracks:
            if not getattr(t, "_style_locked", False) and t.status not in (ST_ERROR, ST_WORKING, ST_DONE):
                resolve_style(t, self.s, self.mapper)
        self.replan(force=True)
        return {}

    def api_cache_clear(self) -> dict:
        HttpCache().clear()
        return {}

    def api_corrections_forget(self) -> dict:
        n = len(learn.get())
        learn.forget_all()
        return {"n": n}

    def api_corrections(self) -> dict:
        c = learn.get()
        return {"n": len(c), "items": [{"key": k, "style": v, "artist": (c.infos.get(k) or {}).get("a", ""), "title": (c.infos.get(k) or {}).get("n", "")}
                                       for k, v in sorted(c.tracks.items())][:2000]}

    def api_labels(self, order: list) -> dict:
        return self.api_settings_set({"user_labels": order})

    # ==================================================================================
    # Images et sons servis à l'interface
    # ==================================================================================
    def cover_bytes(self, uid: int, size: int, pack: bool = False) -> bytes | None:
        """Pochette d'un morceau, à la taille demandée (gardée en cache). `pack` : celle qui remplacera le logo."""
        t = self._packs.get(uid) if pack else self.by_uid.get(uid)
        if pack and not (t and t.cover_file):
            return None
        if t is None:
            return None
        size = min((64, 96, 128, 192, 256, 384, 512, 768, 1000, 1400), key=lambda s: (s < size, abs(s - size)))
        try:
            src = Path(t.cover_file) if t.cover_file and Path(t.cover_file).exists() else Path(t.path)
            st = src.stat()
        except OSError:
            return None
        k = hashlib.sha1(f"{src}|{st.st_size}|{int(st.st_mtime)}|{size}".encode("utf-8")).hexdigest()[:24]
        d = data_dir() / "vignettes"
        f = d / f"{k}.jpg"
        try:
            return f.read_bytes()
        except OSError:
            pass
        raw = src.read_bytes() if src.suffix.lower() == ".jpg" and t.cover_file else tags.get_embedded_cover(t.path)
        if not raw:
            if t.has_cover and not t.cover_file:                          # pas de pochette dedans : retenu une fois pour toutes
                t.has_cover = False
                if getattr(t, "_from_library", False):
                    try:
                        Library(Path(self.s.dest_dir)).update(t.path, cover=0)
                    except Exception as e:
                        log_error("Pochette absente", e)
            return None
        from PIL import Image
        try:
            with Image.open(io.BytesIO(raw)) as im:
                im.draft("RGB", (size, size))
                im = im.convert("RGB")
                w, h = im.size
                if abs(w - h) > 0.03 * max(w, h):                         # recadrée au carré
                    m = min(w, h)
                    im = im.crop(((w - m) // 2, (h - m) // 2, (w + m) // 2, (h + m) // 2))
                if im.width > size:
                    im = im.resize((size, size), Image.LANCZOS)
                b = io.BytesIO()
                im.save(b, "JPEG", quality=88, subsampling=0 if size <= 256 else 2)
        except Exception:
            return None
        try:
            d.mkdir(exist_ok=True)
            f.write_bytes(b.getvalue())
        except OSError:
            pass
        return b.getvalue()

    def audio_path(self, uid: int) -> Path | None:
        t = self.by_uid.get(uid)
        return t.path if t else self._gone.get(uid)

    def wave_bytes(self, uid: int, n: int = 0) -> bytes | None:
        """Forme d'onde complète, ou miniature (`n` colonnes, seulement si elle est déjà prête)."""
        t = self.by_uid.get(uid)
        if t is None:
            return None
        try:
            if n:
                raw = waves.load(waves.key(t))
                return waves.reduce(raw, n) if raw else None
            return waves.get(t)
        except Exception as e:
            if os.path.exists(t.path):                                   # (sinon : déplacé à l'instant, l'interface le saura)
                log_error(f"Forme d'onde {t.path}", e)
            return None

    def remote_image(self, url: str) -> bytes | None:
        """Vignette d'un site de musique (résultats, nouveautés), gardée en cache."""
        if not re.match(r"https://(?:(?:[\w\-]+\.)*(?:dzcdn\.net|mzstatic\.com|coverartarchive\.org|discogs\.com|archive\.org|ytimg\.com|ticketm\.net|ticketmaster\.(?:com|eu)|universe\.com)/|"
                        r"[\w.\-]+\.\w+/content/\w+/\d+x\d+\.jpg$)", url):                 # (2e ligne : pochettes d'Audius)
            return None
        d = data_dir() / "vignettes"
        f = d / ("w" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:24] + ".jpg")
        try:
            return f.read_bytes()
        except OSError:
            pass
        raw = self.http().get_bytes(url, 4_000_000)
        if raw:
            try:
                d.mkdir(exist_ok=True)
                f.write_bytes(raw)
            except OSError:
                pass
        return raw

    # ==================================================================================
    def housekeeping(self) -> None:
        """Petit ménage au démarrage, sans bloquer."""
        try:
            HttpCache().prune()
            waves.prune()
            memo.prune()
            d = data_dir() / "vignettes"
            if d.is_dir():
                files = sorted(d.glob("*.jpg"), key=lambda f: f.stat().st_mtime)
                for f in files[:max(0, len(files) - 20000)]:
                    f.unlink(missing_ok=True)
        except Exception as e:
            log_error("Ménage", e)

    def close(self) -> None:
        self.closing = True
        for j in list(self.jobs.values()):
            j.stop.set()
        end = time.monotonic() + 4                                       # un rangement finit le morceau en cours
        while self.busy() and time.monotonic() < end:
            time.sleep(0.05)
        self._wake.set()
        try:
            self._put_away_quietly()
        except Exception as e:
            log_error("Enregistrement à la fermeture", e)
        marks.get().save()
        self._close_party()
        self._close_scene()
        if self.s.sync_dir:
            try:
                sync.run(self.s)
            except Exception as e:
                log_error("Synchro à la fermeture", e)
        mixer.cleanup()


def show_in_explorer(p: Path) -> None:
    p = Path(p)
    if sys.platform.startswith("win"):
        if p.is_file():
            subprocess.Popen(f'explorer /select,"{p}"')
        else:
            os.startfile(str(p))                                         # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(p)] if p.is_file() else ["open", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p.parent if p.is_file() else p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
