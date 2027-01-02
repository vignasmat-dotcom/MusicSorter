"""Enchaînement complet : recherche des fichiers -> analyse -> plan de rangement -> application."""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from . import ambiance, analysis, artists as A, calme, covers, empreinte, files, history, identity, keys, kick, learn, marks, media, memo, oreille, pubs, quality, regles
from . import rekordbox, samesound
from . import structure, tags, temps, tonalite, voix, waves
from .config import ARCHIVES_DIR, AUDIO_EXTENSIONS, DUPLICATES_DIR, META_DIR, MIX_DIR, PLAYLISTS_DIR, STEMS_DIR, Settings, data_dir
from . import genres as G
from .errlog import log_error

from .genres import GenreMapper
from .http import HttpCache, HttpClient
from .library import Away, Journal, Library
from .model import (ST_DONE, ST_DUP_DONE, ST_DUPLICATE, ST_ERROR, ST_READY, ST_UNCHANGED, ST_VIDEO,
                    ST_WORKING, Track)
from .online import Enricher, prepare_identity, real_artist
from .organizer import _unique, plan
from .reconnaissance import SURE

LogFn = Callable[[str], None]
ProgressFn = Callable[[int, int, str], None]
TrackFn = Callable[[Track], None]


class _Count:
    """Numéros des morceaux : uniques pour toute la session, même entre plusieurs listes."""
    last = 0

    def __next__(self) -> int:
        self.last += 1
        return self.last


_UID = _Count()
_UID_LOCK = threading.Lock()


def reserve_uids(top: int) -> int:
    """Une liste reprise utilise les numéros 1 à `top`. S'ils ont déjà servi, renvoie de combien les décaler."""
    with _UID_LOCK:
        shift, _UID.last = _UID.last, _UID.last + top
        return shift


def _noop(*_a, **_k):
    pass


def music(root, dest: str = "", recursive: bool = True):
    """(chemin, entrée du dossier) de chaque morceau et de chaque vidéo, sans nos propres dossiers."""
    ours = {files.real(os.path.join(dest, d)) for d in (META_DIR, DUPLICATES_DIR, ARCHIVES_DIR, PLAYLISTS_DIR, MIX_DIR)} if dest else set()
    names = {META_DIR, DUPLICATES_DIR, ARCHIVES_DIR, PLAYLISTS_DIR, MIX_DIR}
    for p, e in files.walk(root, recursive, lambda d: os.path.basename(d) == STEMS_DIR or os.path.basename(d) in names and files.real(d) in ours):
        ext = os.path.splitext(e.name)[1].lower()
        if (ext in AUDIO_EXTENSIONS or ext in media.VIDEO_EXTENSIONS) and not e.name.startswith(("._", files.TEMP)):
            yield p, e


class Pipeline:
    def __init__(self, settings: Settings, log: LogFn = print, progress: ProgressFn = _noop,
                 on_track: TrackFn = _noop, stop_event: threading.Event | None = None):
        self.s = settings
        self.log = log
        self.progress = progress
        self.on_track = on_track
        self.stop = stop_event or threading.Event()
        self.mapper = GenreMapper()
        self._enricher: Enricher | None = None
        self._uid_lock = _UID_LOCK
        self._rb = None
        self._rb_mtime = None
        self._rb_lock = threading.Lock()
        self._conv_action = None
        self._conv_lock = threading.Lock()
        self._enr_lock = threading.Lock()
        self._lib_artists: set[str] | None = None
        self.may_create = True                     # créer la bibliothèque si elle n'existe pas
        self.halted = ""                           # pourquoi le rangement s'est arrêté en route
        self.then_done = False                     # True : celui qui a lancé le rangement appelle done() une fois sa liste enregistrée
        self._marked: Path | None = None
        self.roots: list[str] = [settings.source_dir] if settings.source_dir else []
        self.also: list[Track] = []                # reste du lot, quand on reprend une analyse coupée
        self.redo = False                          # True : tout réécouter, même ce qui est déjà connu

    def conversion_action(self):
        """Action « Conversion en MP3 » de l'historique (une par analyse)."""
        with self._conv_lock:
            if self._conv_action is None:
                self._conv_action = history.begin("convertir")
            return self._conv_action

    # ----------------------------------------------------------------------------------
    @property
    def enricher(self) -> Enricher:
        with self._enr_lock:
            if self._enricher is None:
                http = HttpClient(self.s.contact_email, HttpCache(), stop=self.stop)
                self._enricher = Enricher(self.s, self.mapper, http)
            return self._enricher

    @property
    def rb_collection(self) -> "rekordbox.RekordboxCollection | None":
        """Collection rekordbox exportée (rechargée si rekordbox l'a réexportée entre-temps)."""
        s = self.s
        if not (s.rb_use_data and s.rb_xml):
            return None
        p = Path(s.rb_xml)
        with self._rb_lock:
            try:
                mtime = p.stat().st_mtime
            except OSError:
                if self._rb_mtime != "absent":
                    self.log(f"⚠ Collection rekordbox introuvable : {p}")
                    self._rb_mtime = "absent"
                return None
            if self._rb is None or self._rb_mtime != mtime:
                try:
                    self._rb = rekordbox.RekordboxCollection(p)
                    self._rb_mtime = mtime
                    self.log(f"rekordbox : collection chargée ({len(self._rb)} morceaux).")
                except Exception as e:
                    self.log(f"⚠ Collection rekordbox illisible : {e}")
                    self._rb, self._rb_mtime = None, mtime
            return self._rb

    def scan(self, folder: str | Path | None = None) -> list[Path]:
        root = Path(folder or self.s.source_dir)
        if not root.is_dir():
            raise FileNotFoundError(f"Dossier introuvable : {root}")
        found = [Path(p) for p, _e in music(root, self.s.dest_dir, self.s.recursive)]
        found.sort(key=lambda p: str(p).lower())
        return found

    # ----------------------------------------------------------------------------------
    # Un morceau passe par 4 étapes. Les deux du milieu (écoute et recherche en ligne) se font en
    # même temps : le processeur n'attend jamais internet.
    # ----------------------------------------------------------------------------------
    def begin(self, path: Path) -> Track:
        """1) Lecture des tags : quelques millisecondes, la liste s'affiche tout de suite."""
        s = self.s
        with self._uid_lock:
            uid = next(_UID)                      # unique pour toute la session (plusieurs analyses)
        path = Path(path)
        if media.is_video(path):
            return self.process_video(path, uid)
        if not path.exists():                     # déplacé ou supprimé pendant l'analyse
            return Track(path=path, uid=uid, status=ST_ERROR,
                         error="Fichier introuvable (déplacé ou supprimé pendant l'analyse ?)")
        try:
            t = tags.read_track(path)
        except Exception as e:
            log_error(f"Lecture {path}", e)
            try:
                empty = path.stat().st_size < 2000
            except OSError:
                empty = False
            return Track(path=path, uid=uid, status=ST_ERROR, error="Fichier vide ou téléchargement raté" if empty else
                         "Fichier abîmé, ou pas un vrai fichier audio" if "illisible" in str(e).lower() or "sync" in str(e) else str(e))
        t.uid = uid
        try:
            t._folder_style, t._hint_styles = self.local_hints(t)        # type: ignore[attr-defined]
            if s.strip_ads:                        # (après : « Trance Top Chart » reste un indice de style)
                pubs.strip(t)
            coll = self.rb_collection
            entry = coll.find(t.path, t.size) if coll else None
            if entry:
                rekordbox.apply_entry(t, entry)
            prepare_identity(t, s.clean_titles)
            marks.load(t)
            t.status = ST_WORKING
        except Exception as e:
            t.status, t.error = ST_ERROR, str(e)
            log_error(f"Lecture {path}", e)
        return t

    def online(self, t: Track) -> None:
        """2a) Recherche rapide : bon morceau, album, année, pochette vérifiée."""
        s = self.s
        if not s.online_lookup:
            return
        enr = self.enricher
        try:
            enr.enrich(t)
        except Exception as e:                       # réseau capricieux : on continue
            t.error = f"Recherche en ligne : {e}"
            log_error(f"Recherche en ligne {t.path}", e)
        if s.fetch_covers:
            try:
                enr.fetch_cover(t)
            except Exception as e:
                log_error(f"Pochette {t.path}", e)

    def listen(self, t: Track) -> None:
        """2b) Écoute : le morceau est décodé UNE fois pour tout (tonalité, BPM, énergie, repères,
        vraie qualité, forme d'onde en couleurs, volume)."""
        s = self.s
        if not s.audio_analysis:
            return
        from_rb = "rekordbox" in t.sources            # l'analyse de rekordbox est gardée
        need_key = not t.existing.get("key") or (s.reanalyze and not from_rb)
        need_bpm = not t.existing.get("bpm") or (s.reanalyze and not from_rb)
        need_energy = s.compute_energy and (not t.energy or s.reanalyze)
        # (jamais à la place de repères placés à la main ; ceux d'une ancienne version de la
        # détection sont recalculés)
        will_cue = s.auto_cues and not (t.rb or {}).get("marks") \
            and not any(c.get("manual") for c in t.cues or []) \
            and (not t.cues or s.reanalyze or structure.outdated(t.cues))
        akey = memo.audio_key(t.path)
        known = {} if self.redo else memo.get(akey)
        if known and self._from_memo(t, known, akey, need_key, need_bpm, need_energy, will_cue):
            return                                        # déjà écouté (même renommé ou déplacé)
        audio = feats = probe = low = None
        if (t.duration or 0) <= analysis.LONG_TRACK:
            probe = quality.Probe()
            try:
                audio = analysis.decode(t.path, probe)
                feats = analysis.features(*audio)
                low = analysis.resample(*audio, analysis.LOW_SR)
            except Exception as e:
                if os.path.exists(t.path):             # (disque débranché : ce n'est pas la faute du fichier)
                    log_error(f"Décodage {t.path}", e)
                audio = feats = probe = low = None
        res = {}
        if audio is not None or need_key or need_bpm or need_energy:
            try:
                res = analysis.analyze(t.path, t.duration, need_key or audio is not None, need_bpm,
                                       need_energy or audio is not None, known_bpm=t.bpm, audio=audio, feats=feats, low=low)
                self._apply_audio(t, res, need_key, need_bpm, need_energy)
            except Exception as e:
                t.error = (t.error + " | " if t.error else "") + f"Analyse : {e}"
        if audio is None:
            return
        try:
            t.quality_info = probe.result(audio[0], audio[1], t.duration, t.bitrate, t.lossless)
            t.loudness = analysis.loudness(feats)
        except Exception as e:
            log_error(f"Qualité {t.path}", e)
        if will_cue and t.bpm:
            try:
                t.cues = structure.detect_audio(*audio, t.bpm, feats)
                if need_bpm and structure.faint(t.cues) and temps.available():      # aucune pulsation nette : le tempo mesuré n'est pas sûr
                    b, cues = structure.no_pulse(*audio, t.bpm, self.stop.is_set)
                    if abs(b / t.bpm - 1) > 0.03:
                        t.bpm = res["bpm_measured"] = round(b, 1)
                        t.cues = cues
                    elif cues:
                        t.cues = cues
                g = structure.grid_of(t.cues) if need_bpm else None
                if g and abs(float(g["bpm"]) / t.bpm - 1) < 0.004:                  # la grille est calée au millième : 150 et non 149,9
                    b = float(g["bpm"])
                    t.bpm = res["bpm_measured"] = float(round(b)) if abs(b - round(b)) < 0.03 else round(b, 2)
                if t.cues:
                    t.add_source("repères auto")
            except Exception as e:
                log_error(f"Repères {t.path}", e)
        try:                                          # forme d'onde prête pour le lecteur
            raw = waves.from_features(feats)
            waves.save(akey or waves.key(t), raw)
            t.sound = samesound.sign(raw)
        except Exception as e:
            log_error(f"Forme d'onde {t.path}", e)
        if s.check_sound:
            try:                                      # empreinte, pour vérifier au son les résultats trouvés en ligne
                empreinte.save(akey, empreinte.points(low, analysis.LOW_SR))
            except Exception as e:
                log_error(f"Empreinte {t.path}", e)
        if s.style_by_ear:
            try:
                t.ear = oreille.portrait(*audio, cues=t.cues) or "-"
            except Exception as e:
                log_error(f"Oreille {t.path}", e)
        try:
            t.kick, t.thud = kick.measure(low, t.cues), kick.portrait(low, t.cues)
        except Exception as e:
            log_error(f"Kick {t.path}", e)
        if res:
            memo.put(akey, key=res.get("key"), key_confidence=res.get("key_confidence"), kv=res.get("kv"), kick=t.kick or None, thud=t.thud or None,
                     no_cues=structure.CUE_VERSION if will_cue and t.bpm and not t.cues else None,
                     bpm=res.get("bpm_measured"), bpm_bad=res.get("bpm_was"), energy=res.get("energy"),
                     quality=t.quality_info, loudness=t.loudness, sound=t.sound or None, ear=t.ear or None,
                     cues=t.cues if will_cue and t.cues else None, cues_bpm=t.bpm if will_cue and t.cues else None)

    @staticmethod
    def _apply_audio(t: Track, res: dict, need_key: bool, need_bpm: bool, need_energy: bool) -> None:
        if need_key and res.get("key"):
            t.key, t.key_confidence = res["key"], res.get("key_confidence") or 0
        if res.get("kv") == tonalite.VERSION:                            # (gardée à part : le fichier en annonce peut-être une autre)
            t.key_heard = keys.pack(res["key"], res.get("key_confidence") or 0)
        t._bpm_measured = res.get("bpm_measured") or 0.0                 # type: ignore[attr-defined]
        if need_bpm and res.get("bpm"):
            t.bpm = res["bpm"]
        elif res.get("bpm_was") and "rekordbox" not in t.sources and abs(res["bpm_was"] - t.bpm) < 0.6:
            t.bpm = res["bpm"]                            # 104 écrit dans le fichier, 138 en vrai
            t.add_source("BPM du fichier corrigé")
        if need_energy and res.get("energy"):
            t.energy = res["energy"]
        if need_key or need_bpm or need_energy:
            t.add_source("analyse audio")

    def _from_memo(self, t: Track, known: dict, akey: str, need_key: bool, need_bpm: bool, need_energy: bool,
                   will_cue: bool) -> bool:
        """Reprend une écoute précédente. False s'il manque quelque chose."""
        if not known.get("bpm") and need_bpm or not known.get("key") and need_key \
                or not known.get("energy") and need_energy or not known.get("quality") or not waves.exists(akey):
            return False
        if need_key and known.get("kv") != tonalite.VERSION and tonalite.available():
            return False                                  # tonalité trouvée par l'ancienne méthode
        bpm = known["bpm"] if need_bpm else t.bpm
        none = known.get("no_cues") == structure.CUE_VERSION          # déjà cherchés : il n'y en a pas
        if will_cue and not none and not (known.get("cues") and abs((known.get("cues_bpm") or 0) - bpm) < 0.6
                                          and not structure.outdated(known["cues"])):
            return False
        bad = known.get("bpm_bad")
        if not need_bpm and not bad and t.bpm and known.get("bpm") and \
                not any(abs(known["bpm"] / t.bpm / r - 1) < 0.015 for r in (0.5, 1, 2)):
            return False                                  # BPM du fichier jamais comparé au vrai
        self._apply_audio(t, {**known, "bpm_measured": known.get("bpm"), "bpm_was": bad}, need_key, need_bpm, need_energy)
        t.quality_info = dict(known["quality"])
        t.loudness = known.get("loudness") or 0.0
        t.sound = known.get("sound") or samesound.sign(waves.load(akey) or b"\0" * 16)
        t.ear = known.get("ear") or ""
        t.voice = known.get("voice") or ""
        t.kick, t.thud = int(known.get("kick") or 0), known.get("thud") or ""
        if will_cue:
            t.cues = [] if none else [dict(c) for c in known["cues"]]
            if t.cues:
                t.add_source("repères auto")
        return True

    def finish(self, t: Track) -> None:
        """3) Style final (le BPM aide à départager), tempo corrigé, pochette mise dans le fichier."""
        s = self.s
        try:
            online_bpm = getattr(t, "_online_bpm", 0.0)
            if not t.bpm and online_bpm:
                t.bpm = online_bpm
                t.add_source("BPM Deezer")
            resolve_style(t, s, self.mapper)
            self.fix_tempo(t)
            if s.embed_cover_on_analysis and s.fetch_covers:
                self.embed_cover(t)
            t.status = ST_READY
        except Exception as e:
            t.status = ST_ERROR
            t.error = str(e)
            log_error(f"Analyse {t.path}", e)

    def fix_tempo(self, t: Track) -> None:
        """BPM moitié / double corrigé d'après le style : la grille et les repères suivent."""
        before = t.bpm
        if not fix_bpm_octave(t, self.mapper) or not t.cues or not before:
            return
        f = t.bpm / before
        if abs(f - 2) < 0.02 or abs(f - 0.5) < 0.02:
            for c in t.cues:
                if structure.kind_of(c) == "grid" and c.get("bpm"):
                    c["bpm"] = round(float(c["bpm"]) * round(f, 1), 3)
        elif not any(c.get("manual") for c in t.cues):
            try:
                t.cues = structure.detect_file(t.path, t.bpm)
            except Exception as e:
                log_error(f"Repères {t.path}", e)

    def process_one(self, path: Path) -> Track:
        """Toutes les étapes à la suite, pour un seul fichier."""
        t = self.begin(path)
        if t.status != ST_WORKING:
            return t
        identity.orient([t], self.library_artists())
        if self.s.strip_ads:
            pubs.mark_logos([t])
        self.online(t)
        self.listen(t)
        self.finish(t)
        if t.status == ST_READY and self.s.online_lookup and self.s.deep_search and self.is_vague(t):
            self.deep_search(t)
        if t.status == ST_READY and self.is_vague(t):
            self.hear([t])
        return t

    def library_artists(self) -> set[str]:
        """Artistes déjà rangés dans ta bibliothèque (pour reconnaître « Titre - Artiste »)."""
        if self._lib_artists is None:
            out: set[str] = set()
            if self.s.dest_dir and (Path(self.s.dest_dir) / META_DIR / "library.db").exists():
                try:
                    for r in Library(Path(self.s.dest_dir)).all():
                        out.update(A.keys_of(r.get("artist") or ""))
                except Exception:
                    pass
            self._lib_artists = out
        return self._lib_artists

    def process_video(self, path: Path, uid: int) -> Track:
        """Fichier vidéo : mis en évidence, pas rangé tel quel. Il est converti en MP3 si
        l'option est cochée, sinon il attend une conversion manuelle."""
        s = self.s
        twin = path.with_suffix(".mp3")
        if s.convert_videos and media.available() and not twin.exists():
            try:
                mp3 = media.convert_to_mp3(path, bitrate=s.mp3_bitrate)
                self.conversion_action().record("create", path, mp3)
                self.log(f"▣ Vidéo convertie en MP3 : {mp3.name}")
                t = self.process_one(mp3)
                t.converted_from = path                              # type: ignore[attr-defined]
                return t
            except Exception as e:
                log_error(f"Conversion {path}", e)
        try:
            t = tags.read_track(path)
        except Exception:
            st = path.stat()
            t = Track(path=path, size=st.st_size, mtime=st.st_mtime)
        t.uid = uid
        t.is_video = True
        info = media.probe(path)
        if info.get("duration"):
            t.duration = info["duration"]
        t.codec = "vidéo"
        prepare_identity(t, s.clean_titles)
        t.status = ST_VIDEO
        t.error = "" if info.get("audio", True) else "aucun son dans cette vidéo"
        if twin.exists():                         # déjà convertie : le MP3 est analysé à part
            t.error = f"déjà convertie : {twin.name}"
            t.excluded = True
        return t

    def local_hints(self, t: Track) -> tuple[str, list[tuple[str, float, bool]]]:
        """Indices sur ton ordinateur : (style du nom de dossier, [indices de l'album ou du
        commentaire, « Tech House Top Chart »])."""
        hints: list[tuple[str, float, bool]] = []
        folder = ""
        try:
            src, parent = self.s.source_dir, t.path.parent
            if self.s.dest_dir and files.inside(parent, self.s.dest_dir):
                raise ValueError("bibliothèque")         # ses dossiers sont NOTRE classement, pas un indice
            if src and files.inside(parent, src):
                folders = [Path(src).name] + list(Path(files.real(str(parent))).relative_to(files.real(src)).parts)
            else:
                folders = [parent.name]
            for name in folders:
                folder = self.mapper.exact_style(name) or folder       # le dossier le plus proche l'emporte
        except (OSError, ValueError):
            pass
        for text in (t.album, t.comment, t.grouping):
            if broad_style(re.sub(r"\b(?:top|chart|charts|hits|best of|vol|by)\b.*$", "", text or "", flags=re.I)):
                continue                                 # « Dance & Electro Pop Top Chart »
            st = self.mapper.keyword_style(text or "")
            if st:
                hints.append((st, G.W_ALBUM_HINT, True))
        return folder, hints

    def weigh_folders(self, tracks: list[Track]) -> dict[str, bool]:
        """Un dossier nommé « trance » n'est un bon indice que si son contenu est vraiment de la
        trance. On le vérifie sur les morceaux dont le style est connu autrement (tags, artiste
        connu, label, internet) : s'ils disent autre chose, le nom du dossier est ignoré."""
        score: dict[str, list[int]] = {}
        for t in tracks:
            fs = getattr(t, "_folder_style", "")
            if not fs:
                continue
            known = set()
            for raw, w, _tr in style_candidates(t, self.s, folder=False):
                for piece in GenreMapper._pieces(raw):
                    c = self.mapper.canonical(piece)
                    if c and w >= 1.0 and not self.mapper.is_generic(c):
                        known.add(c)
            hint = artist_list_hint(t, self.mapper, [])
            if hint:
                known.add(hint)
            if not known:
                continue
            group = {fs, self.mapper.family_of(fs), self.mapper.parent(fs) or fs}
            same = any(c in group or self.mapper.family_of(c) in group or self.mapper.parent(c) in group
                       for c in known)
            score.setdefault(fs, [0, 0])[0 if same else 1] += 1
        verdict = {fs: not (no >= 3 and yes < 0.6 * (yes + no)) for fs, (yes, no) in score.items()}
        for t in tracks:
            fs = getattr(t, "_folder_style", "")
            t._folder_ok = verdict.get(fs, True)                         # type: ignore[attr-defined]
        return verdict

    def share_artist_styles(self, tracks: list[Track]) -> int:
        """Un morceau au style vague prend le style de tes autres morceaux du même artiste
        (dans cette analyse et dans la bibliothèque déjà rangée)."""
        from collections import Counter
        known: dict[str, Counter] = {}

        def add(artist: str, style: str):
            for a in artist_keys(artist):
                known.setdefault(a, Counter())[style] += 1
        for t in tracks:
            if t.status != ST_ERROR and t.genre and not self.is_vague(t) and not getattr(t, "_shared", False) \
                    and "ta règle" not in t.sources \
                    and (getattr(t, "_style_score", 0) >= G.SHAREABLE or getattr(t, "_style_locked", False)):
                add(t.artist, t.genre)          # seuls les styles sûrs se transmettent
        if self.s.dest_dir and Path(self.s.dest_dir).is_dir():
            try:
                for r in Library(Path(self.s.dest_dir)).all():
                    g = r.get("genre") or ""
                    if g and g != self.s.unknown_genre and not self.mapper.is_generic(g):
                        add(r.get("artist") or "", g)
            except Exception:
                pass
        changed = 0
        for t in tracks:
            if t.status == ST_ERROR or not self.is_vague(t) or getattr(t, "_style_locked", False):
                continue
            votes = Counter()
            for a in artist_keys(t.artist):
                votes.update(known.get(a, Counter()))
            if not votes:
                continue
            style, n = votes.most_common(1)[0]
            t._hint_styles = list(getattr(t, "_hint_styles", []) or []) + \
                [(style, min(G.W_SAME_ARTIST + 0.3 * (n - 1), 3.0), True)]       # type: ignore[attr-defined]
            before = t.genre
            resolve_style(t, self.s, self.mapper)
            if t.genre != before:
                t._shared = True                                              # type: ignore[attr-defined]
                t.add_source("autres morceaux de l'artiste")
                self.on_track(t)
                changed += 1
        if changed:
            self.log(f"{changed} style(s) déduit(s) de tes autres morceaux des mêmes artistes.")
        return changed

    def embed_cover(self, t: Track) -> bool:
        """Met tout de suite la pochette vérifiée dans le fichier (l'ancienne est sauvegardée)."""
        if not t.cover_file or getattr(t, "_cover_embedded", False) or not Path(t.cover_file).exists():
            return False
        if t.has_cover and not self.s.replace_existing_cover:
            return False
        try:
            new = Path(t.cover_file).read_bytes()
            old = tags.get_embedded_cover(t.path) if t.has_cover or getattr(t, "_ad_cover", False) else None
            if old == new:
                t._cover_embedded = True                                 # type: ignore[attr-defined]
                return False
            if old:
                covers.backup(old, t.path)
            tags.write_cover(t.path, new)
            st = t.path.stat()
            t.size, t.mtime = st.st_size, st.st_mtime
            t.has_cover = True
            t._cover_embedded = True                                     # type: ignore[attr-defined]
            t.add_source("pochette mise dans le fichier")
            return True
        except FileNotFoundError:                                          # rangé ou renommé entre-temps
            return False
        except Exception as e:
            t.error = (t.error + " | " if t.error else "") + f"Pochette non écrite : {e}"
            log_error(f"Pochette {t.path}", e)
            return False

    def is_vague(self, t: Track) -> bool:
        """Style inconnu, trop général, ou seulement reconnu au son (internet peut faire mieux)."""
        return (not t.genre) or t.genre == self.s.unknown_genre or self.mapper.is_generic(t.genre) \
            or getattr(t, "_by_ear", False)

    def deep_search(self, t: Track, enr: Enricher | None = None, keep: bool = False) -> bool:
        """Recherche approfondie sur internet du style (et de la pochette) d'un morceau.
        `keep` : ne compléter que ce qui manque (le style, l'artiste et le titre restent)."""
        enr = enr or self.enricher
        before, names = t.genre, (t.artist, t.title)
        try:
            enr.deep_search(t)
        except Exception as e:
            t.error = (t.error + " | " if t.error else "") + f"Recherche approfondie : {e}"
            log_error(f"Recherche approfondie {t.path}", e)
            return False
        if keep:
            t.artist, t.title = names[0] or t.artist, names[1] or t.title
        else:
            if getattr(t, "_style_locked", False):
                t._style_locked = False                                # type: ignore[attr-defined]
            resolve_style(t, self.s, self.mapper)
        if self.s.fetch_covers and not t.cover_file:
            try:
                enr.fetch_cover(t)
            except Exception:
                pass
        changed = t.genre != before
        if changed:
            t.add_source("recherche approfondie")
            self.log(f"⌕ Style trouvé en approfondissant : {t.display_name} : {before or '?'} → {t.genre}")
        return changed

    def analyze(self, paths: list[Path], refine: bool = True) -> list[Track]:
        """Analyse complète. Les morceaux sont annoncés (on_track) dès que leurs tags sont lus, puis
        à chaque étape. `refine=False` : sans les recherches lentes (voir refine())."""
        with calme.quiet():
            return self._analyze(paths, refine)

    def _analyze(self, paths: list[Path], refine: bool) -> list[Track]:
        s = self.s
        total = len(paths)
        if not total:
            return []
        self.progress(0, total, "Lecture des fichiers")
        tracks: list[Track] = []
        with ThreadPoolExecutor(max_workers=8) as ex:
            for i, t in enumerate(ex.map(self._begin_safe, paths), 1):
                if t is None:
                    continue
                tracks.append(t)
                if i % 25 == 0:
                    self.progress(i, total, "Lecture des fichiers")
        live = [t for t in tracks if t.status == ST_WORKING]
        n = identity.orient(live, self.library_artists())
        if n:
            self.log(f"⇄ {n} fichier(s) « Titre - Artiste » remis à l'endroit.")
        self.weigh_folders(live)
        if s.strip_ads:
            pubs.mark_logos(live)
        for t in tracks:
            self.on_track(t)
            if t.status == ST_ERROR:
                self.log(f"⚠ {t.path.name} : {t.error}")

        # Écoute (processeur) et recherche en ligne (réseau) en même temps
        lock = threading.Lock()
        done = [total - len(live)]
        left = {id(t): (1 if s.audio_analysis else 0) + (1 if s.online_lookup else 0) for t in live}
        self.progress(done[0], total, "Analyse")

        def part(step, t: Track) -> None:
            if not self.stop.is_set():
                try:
                    step(t)
                except Exception as e:
                    log_error(f"Analyse {t.path}", e)
            with lock:
                left[id(t)] -= 1
                last = left[id(t)] <= 0
            if not last:
                if not self.stop.is_set():
                    self.on_track(t)
                return
            if not self.stop.is_set():
                self.finish(t)
                marks.load(t)                            # (le titre a pu être corrigé en ligne)
                if t.status == ST_ERROR:
                    self.log(f"⚠ {t.path.name} : {t.error}")
            with lock:
                done[0] += 1
                d = done[0]
            self.on_track(t)
            self.progress(d, total, "Analyse")

        workers = max(1, min(int(s.workers or 0) or auto_workers(), 16))
        with ThreadPoolExecutor(max_workers=workers) as cpu, ThreadPoolExecutor(max_workers=10) as net:
            futs = []
            for t in live:
                if s.online_lookup:
                    futs.append(net.submit(part, self.online, t))
                if s.audio_analysis:
                    futs.append(cpu.submit(part, self.listen, t))
                if not (s.online_lookup or s.audio_analysis):
                    self.finish(t)
                    self.on_track(t)
            for f in as_completed(futs):
                f.result()
        if self.stop.is_set():
            self.log("Analyse interrompue.")
            for t in live:                                  # ce qui est déjà lu reste utilisable
                if t.status == ST_WORKING:
                    t._partial = True                       # type: ignore[attr-defined]   (à finir plus tard)
                    self.finish(t)
                    self.on_track(t)
        try:
            self.settle(live + [t for t in self.also if t.status == ST_READY and not t.edited])
        except Exception as e:
            log_error("Fin d'analyse", e)
        n_cov = sum(1 for t in tracks if "pochette mise dans le fichier" in t.sources)
        if n_cov:
            self.log(f"▣ {n_cov} pochette(s) vérifiée(s) et mise(s) dans tes fichiers "
                     f"(anciennes gardées dans « anciennes_pochettes »).")
        if refine and not self.stop.is_set():
            self.refine(tracks)
        return tracks

    def settle(self, tracks: list[Track]) -> None:
        """Tout le lot est connu : on revoit les noms de dossiers trompeurs, les noms encore à
        l'envers et on partage les styles entre morceaux d'un même artiste."""
        known = set(self.library_artists())
        for t in tracks:
            if not getattr(t, "_approx", False) and getattr(t, "_matches", None):
                known.update(A.keys_of(t.artist))
        again = [t for t in tracks if {"artist", "title"} <= t.from_filename and not t.edited]
        if again and identity.orient(again, known):
            for t in again:
                if "artiste et titre remis à l'endroit" in t.sources and not getattr(t, "_matches", None) \
                        and self.s.online_lookup and not self.stop.is_set():
                    self.online(t)
                    if self.s.embed_cover_on_analysis and self.s.fetch_covers:
                        self.embed_cover(t)
                    self.on_track(t)
        bad = [fs for fs, ok in self.weigh_folders(tracks).items() if not ok]
        if bad:
            self.log("ⓘ Le nom du dossier (« " + " », « ".join(bad) + " ») ne correspond pas à la plupart des "
                     "morceaux : il n'est pas utilisé pour deviner le style.")
        for t in tracks:
            self.restyle(t)
        self.share_artist_styles(tracks)
        self.hear(tracks)

    # ------------------------------------------------------------------ l'oreille
    def give_ear(self, t: Track) -> bool:
        return not self.stop.is_set() and learn_ear(t)

    def give_voice(self, t: Track, voice: bool = True) -> bool:
        """Seconde écoute, en arrière-plan : le premier temps des mesures s'il n'était pas net, puis où ça chante (`voice`),
        et le portrait du son s'il en manque un."""
        voice = voice and not voix.heard(t.voice) and voix.available()
        grid = structure.unsure(t.cues)
        if not (voice or grid) or self.stop.is_set() or (t.duration or 0) > analysis.LONG_TRACK:
            return False
        k = memo.audio_key(t.path)
        known = memo.get(k)
        t.ear = t.ear or known.get("ear") or ""
        if voice and voix.heard(known.get("voice")) and t.ear:
            t.voice, voice = known["voice"], False
            if not grid:
                return True
        new = None
        try:
            y, sr = analysis.decode(t.path)
            if grid:
                new = structure.second_look(y, sr, t.bpm, [dict(c) for c in t.cues], self.stop.is_set)
                if new is None:
                    return False                         # arrêté en route : on reprendra plus tard
                t.cues = new
                if not any(c.get("manual") for c in new):
                    memo.put(k, cues=new, cues_bpm=t.bpm)
            if not t.ear and self.s.style_by_ear:
                t.ear = oreille.portrait(y, sr, cues=t.cues) or "-"
            if voice:
                found = voix.listen(y, sr, self.stop.is_set)
                if found is None:
                    return new is not None
                t.voice = voix.pack(found)
        except Exception as e:
            if not os.path.exists(t.path):
                return False                             # rangé ou effacé entre-temps : ce n'est pas une erreur
            log_error(f"Seconde écoute {t.path}", e)
            if voice:
                t.voice = "-"
            for c in t.cues or []:
                c.pop("doubt", None)
        memo.put(k, voice=t.voice or None, ear=t.ear or None)
        return True

    def relisten(self, t: Track) -> bool:
        """Réécoute un morceau déjà rangé : repères, tonalité entendue, grosse caisse, portrait du son. Rien ne change dans le
        fichier, et ce que tu as posé à la main (ou dans rekordbox) reste."""
        if self.stop.is_set() or (t.duration or 0) > analysis.LONG_TRACK:
            return False
        y, sr = analysis.decode(t.path)
        low, k, kept = analysis.resample(y, sr, analysis.LOW_SR), memo.audio_key(t.path), {}
        if tonalite.available() and len(y) > sr * 5:
            pc, minor, sure = tonalite.listen(low)
            t.key_heard = keys.pack(keys.name(pc, minor), sure)
            kept.update(key=keys.name(pc, minor), key_confidence=round(sure, 2), kv=tonalite.VERSION)
        if t.bpm and self.s.auto_cues and not (t.rb or {}).get("marks"):
            new = structure.detect_audio(y, sr, t.bpm, analysis.features(y, sr))
            if structure.unsure(new):
                new = structure.second_look(y, sr, t.bpm, new, self.stop.is_set)
                if new is None:
                    return False
            if any(c.get("manual") for c in t.cues or []):
                mine = structure.grid_of(t.cues)
                grid = mine if mine and mine.get("manual") else structure.grid_of(new)      # (recalée à la main sur les platines : elle reste)
                t.cues = ([grid] if grid else []) + [c for c in t.cues if structure.kind_of(c) != "grid"] if grid else t.cues
            elif new:
                t.cues = new
                kept.update(cues=new, cues_bpm=t.bpm)
        t.kick, t.thud = kick.measure(low, t.cues), kick.portrait(low, t.cues)
        if self.s.style_by_ear:
            t.ear = oreille.portrait(y, sr, cues=t.cues) or t.ear or "-"
        memo.put(k, kick=t.kick or None, thud=t.thud or None, ear=t.ear or None, **kept)
        return True

    def ear_examples(self, tracks: list[Track]) -> list[tuple[str, str, float]]:
        """Ce qui sert d'exemple à l'oreille : ta bibliothèque et les morceaux dont le style est sûr
        (jamais ceux qu'elle a devinés elle-même)."""
        out = []
        if self.s.dest_dir and (Path(self.s.dest_dir) / META_DIR / "library.db").exists():
            try:
                for r in Library(Path(self.s.dest_dir)).all():
                    g, src = r.get("genre") or "", r.get("sources") or ""
                    if r.get("ear") and g and not r.get("doubt") and g != self.s.unknown_genre and not self.mapper.is_generic(g) \
                            and "reconnu au son" not in src and "style deviné" not in src:
                        out.append((r["ear"], g, float(r.get("bpm") or 0)))
            except Exception as e:
                log_error("Oreille", e)
        for t in tracks:
            if t.ear and t.status in (ST_READY, ST_DUPLICATE, ST_UNCHANGED) and not self.is_vague(t) and \
                    (getattr(t, "_style_locked", False) or getattr(t, "_style_score", 0) >= G.SHAREABLE):
                out.append((t.ear, t.genre, t.bpm))
        return out

    def hear(self, tracks: list[Track]) -> int:
        """Dernier recours : les styles que personne ne connaît sont reconnus au son, en comparant le
        morceau à ceux que tu as déjà rangés."""
        s = self.s
        if not (s.style_by_ear and s.audio_analysis and oreille.available()):
            return 0
        todo = [t for t in tracks if t.status in (ST_READY, ST_DUPLICATE) and not t.is_video and not t.edited
                and not getattr(t, "_style_locked", False) and (self.is_vague(t) or shaky(t, s, self.mapper))]
        if not todo or self.stop.is_set():
            return 0
        with ThreadPoolExecutor(max_workers=max(1, min(int(s.workers or 0) or auto_workers(), 16))) as ex:
            list(ex.map(self.give_ear, todo))
        ear = self.ear = oreille.Ear(self.mapper, self.ear_examples(tracks))
        n = 0
        for t in todo:
            t._heard, t._heard_min = ear.guess(t.ear, t.bpm), ear.sure   # type: ignore[attr-defined]
            if t.status == ST_READY and not self.restyle(t):
                self.on_track(t)
            n += bool(getattr(t, "_by_ear", False))
        if n:
            self.log(f"♪ {n} style(s) reconnu(s) au son.")
        return n

    def restyle(self, t: Track) -> bool:
        """Recalcule le style avec tout ce qu'on sait maintenant."""
        if t.status not in (ST_READY, ST_DUPLICATE, ST_UNCHANGED) or t.edited or getattr(t, "_style_locked", False):
            return False
        before, bpm = t.genre, t.bpm
        resolve_style(t, self.s, self.mapper)
        self.fix_tempo(t)
        if t.genre != before or t.bpm != bpm:
            self.on_track(t)
            return True
        return False

    def fresh_stop(self) -> threading.Event:
        """Nouveau signal d'arrêt (après avoir arrêté une recherche, on peut ranger)."""
        self.stop = threading.Event()
        if self._enricher is not None and hasattr(self._enricher.http, "stop"):
            self._enricher.http.stop = self.stop
        return self.stop

    def _changed(self, t: Track) -> bool:
        """Une info est venue après coup : style, pochette et ligne de la liste suivent. True si le style a changé."""
        was = t.genre
        if t.edited or t.status not in (ST_READY, ST_DUPLICATE):
            return False                                    # rangé ou corrigé à la main entre-temps
        if self.s.embed_cover_on_analysis and self.s.fetch_covers and t.cover_file:
            self.embed_cover(t)                             # (avant d'enregistrer : la taille du fichier change)
        if not self.restyle(t):
            self.on_track(t)
        return t.genre != was

    def check_sound(self, tracks: list[Track], deep: bool = False) -> dict:
        """Compare le son des fichiers à celui des résultats trouvés : confirme, corrige les homonymes, et cherche le nom
        des morceaux qui n'en ont pas. Les plus douteux d'abord. {"oui", "autre", "non", "nommé", "idée"} -> nombre."""
        s, out = self.s, {}
        if not (s.check_sound and s.online_lookup) or self.enricher.http_offline:
            return out
        r = self.enricher.sound

        def sure(t: Track) -> bool:
            m = next((m for m in getattr(t, "_matches", None) or [] if m.title), None)
            return m is not None and not m.approx and m.score >= SURE
        todo = [t for t in tracks if t.status == ST_READY and not t.edited and not t.is_video and (t.duration or 0) <= analysis.LONG_TRACK
                and not getattr(t, "_sound", "") and (deep or not sure(t)) and (getattr(t, "_matches", None) or getattr(t, "_cands", None) or r.can_identify)]
        todo.sort(key=lambda t: t.match_score or 0)
        if not todo:
            return out
        done, lock = [0], threading.Lock()

        def one(t: Track) -> None:
            if self.stop.is_set():
                return
            what = ""
            try:
                what = r.confirm(t, deep)
                if what not in ("oui", "autre") and r.can_identify and not (what == "" and sure(t)):
                    what = r.name_it(t) or what
            except Exception as e:
                log_error(f"Vérification au son {t.path}", e)
            with lock:
                out[what] = out.get(what, 0) + 1
                done[0] += 1
                n = done[0]
            if what in ("autre", "non", "nommé", "idée"):
                if what in ("autre", "nommé"):
                    marks.load(t)
                    self.log(f"♪ Reconnu à son empreinte : {t.path.name} → {t.display_name}")
                self._changed(t)
            else:
                self.on_track(t)
            if n % 3 == 0 or n == len(todo):
                self.progress(n, len(todo), "Vérification au son")
        self.progress(0, len(todo), "Vérification au son")
        with ThreadPoolExecutor(max_workers=6) as ex:
            list(ex.map(one, todo))
        return out

    def redo_one(self, t: Track, keep: bool = True) -> Track:
        """Refait TOUTE l'analyse d'un morceau, sans rien reprendre de la précédente. Renvoie un nouveau morceau (même numéro) ;
        `keep` : tes corrections restent. À appeler sur un Pipeline à part, avec redo=True."""
        lib = getattr(t, "_from_library", False)
        new = self.begin(t.path)
        if new.status != ST_WORKING:
            return new
        new.uid = t.uid
        if lib or t.status in (ST_DONE, ST_DUP_DONE):       # les tags du fichier sont les nôtres : notre ancien avis n'est pas une preuve
            raw = t.genre_raw if self.mapper.canonical(t.genre_raw or "") != t.genre else ""
            new.existing["genre"], new.genre, new.genre_raw = raw, raw, raw
            new._folder_style = ""                                       # type: ignore[attr-defined]
        self.online(new)
        self.listen(new)
        self.finish(new)
        if new.status != ST_READY:
            return new
        self.check_sound([new], deep=True)
        if self.s.online_lookup and (self.is_vague(new) or not any(m.title and not m.approx for m in getattr(new, "_matches", None) or [])):
            self.deep_search(new)
        if self.is_vague(new) or shaky(new, self.s, self.mapper):
            self.hear([new])
        if keep and t.edited:                               # ce que tu as écrit toi-même
            for f in ("title", "artist", "albumartist", "album", "year", "label", "remixer", "comment", "color", "color_locked", "comment_locked", "folder", "mood"):
                setattr(new, f, getattr(t, f))
            if getattr(t, "_style_locked", False):
                new.genre, new.genre_raw, new._style_locked = t.genre, t.genre_raw, True      # type: ignore[attr-defined]
            if any(c.get("manual") for c in t.cues or []):
                new.cues = t.cues
            if t.cover_source and ("choisie" in t.cover_source or t.cover_source == "ton image"):
                new.cover_file, new.cover_source = t.cover_file, t.cover_source
            new.edited, new.from_filename = True, set()
        new.rating, new.labels, new.stems = t.rating, list(t.labels), t.stems
        return new

    def refine(self, tracks: list[Track]) -> int:
        """Vérification au son, puis recherches lentes, par lots, pour les seuls morceaux au style encore flou ou introuvables.
        On peut déjà ranger pendant ce temps (ou l'arrêter)."""
        s = self.s
        if not s.online_lookup:
            return 0
        got = self.check_sound(tracks)
        if got.get("autre") or got.get("nommé"):
            self.log(f"♪ {got.get('autre', 0) + got.get('nommé', 0)} morceau(x) corrigé(s) en comparant le son.")
        if not s.deep_search or self.stop.is_set():
            return 0
        live = [t for t in tracks if t.status == ST_READY and not t.edited and not t.is_video]
        todo = [t for t in live if self.is_vague(t) or getattr(t, "_pending", False)
                or not any(m.title and not m.approx for m in getattr(t, "_matches", None) or [])
                or (s.fetch_covers and not t.cover_file and not t.has_cover)]
        if not todo or self.enricher.http_offline:
            return 0
        styled = [0]

        def changed(t: Track) -> None:
            styled[0] += self._changed(t)
        self.enricher.refine(todo, self.is_vague, changed, lambda i, n: self.progress(i, n, "Précisions"))
        if not self.stop.is_set():
            self.share_artist_styles(live)
            self.hear(live)
        if styled[0]:
            self.log(f"⌕ {styled[0]} style(s) précisé(s).")
        return styled[0]

    def _begin_safe(self, p: Path) -> Track | None:
        if self.stop.is_set():
            return None
        try:
            return self.begin(p)
        except Exception as e:
            log_error(f"Lecture {p}", e)
            return Track(path=Path(p), status=ST_ERROR, error=str(e))

    # ----------------------------------------------------------------------------------
    def plan(self, tracks: list[Track], known: list | tuple = ()) -> list[tuple[Path, Path]]:
        """Où ira chaque morceau. `known` : ta bibliothèque, dont les ambiances corrigées servent d'exemples."""
        s = self.s
        existing = []
        template = s.full_template
        if s.organize and (s.detect_duplicates or "{main_artist}" in template) \
                and s.dest_dir and (Path(s.dest_dir) / META_DIR / "library.db").exists():
            try:
                existing = Library(Path(s.dest_dir)).existing_for_duplicates()
            except Exception:
                existing = []
        rules = regles.load_all()
        try:
            ambiance.fill([t for t in tracks if t.status != ST_ERROR], self.mapper, known)
        except Exception as e:
            log_error("Ambiance", e)
        for t in tracks:                                  # couleur, commentaire, mix (rekordbox)
            if t.status != ST_ERROR:
                if rules or getattr(t, "_ruled", None):
                    regles.apply(t, rules)
                rekordbox.dj_attributes(t, s, self.mapper.colors)
                t.doubt = doubt_of(t, s, self.mapper)
        dest_root = Path(s.dest_dir) if s.organize else Path(".")
        return plan(tracks, dest_root, template, s.organize, s.detect_duplicates, existing,
                    s.unknown_genre, s.use_version_folders, s.version_plain, s.artist_min)

    # ----------------------------------------------------------------------------------
    # Colonnes remises comme avant quand on annule une correction (le reste vient de l'écoute)
    UNDO_ROW = ("title", "artist", "albumartist", "album", "genre", "genre_raw", "year", "tracknumber", "discnumber", "bpm", "key", "camelot",
                "label", "comment", "remixer", "mix", "composer", "grouping", "color", "labels", "main_artist", "cover", "sources", "dupkey",
                "energy", "isrc", "source_path", "added_at", "doubt", "folder", "mood")

    def apply(self, tracks: list[Track], relocate: list[tuple[Path, Path]] | None = None, kind: str = "ranger", label: str = "") -> dict:
        s = self.s
        if s.organize and not s.dest_dir:
            raise ValueError("Choisis un dossier de destination.")
        root = Path(s.dest_dir) if s.dest_dir else None
        if root and s.organize and self.may_create:
            root.mkdir(parents=True, exist_ok=True)
        lib = Library(root) if root else None
        journal = Journal(lib, kind, label) if lib else None
        self.halted = ""                                                  # pourquoi on s'est arrêté en route
        stats = {"rangés": 0, "doublons": 0, "erreurs": 0, "inchangés": 0, "pochettes": 0}
        todo = [t for t in tracks if not t.excluded and t.status in (ST_READY, ST_DUPLICATE, ST_UNCHANGED)]
        total = len(todo)
        self.progress(0, total, "Rangement")

        for old, new in relocate or []:
            try:
                new.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(old), str(new))
                journal.record("move", old, new)
                lib.move_entry(old, new)
                self.log(f"↪ Ancienne version moins bonne déplacée dans {DUPLICATES_DIR} : {old.name}")
            except OSError as e:
                self.log(f"⚠ Impossible de déplacer {old} : {e}")

        album_dirs: dict[Path, Track] = {}
        # Année, label… pas encore arrivés : demandés un peu en avance, sans bloquer
        late: dict[int, object] = {}
        ahead = None
        if s.online_lookup and any(getattr(t, "_pending", False) for t in todo) and not self.enricher.http_offline:
            ahead = ThreadPoolExecutor(max_workers=8)
            for t in todo:
                if getattr(t, "_pending", False):
                    late[id(t)] = ahead.submit(self.enricher.complete, t)
        if lib:
            lib.begin_batch()                    # une seule connexion à la base pendant la boucle
            _running(root, journal)              # (si le courant saute, on saura où on en était)
        made: set[Path] = set()
        for i, t in enumerate(todo, 1):
            if self.stop.is_set():
                self.log("Rangement interrompu.")
                break
            if id(t) in late:
                try:
                    late[id(t)].result(timeout=20)
                except Exception:
                    pass
            src = t.path
            dest = t.dest or src
            # Morceau déjà dans la bibliothèque (style corrigé ensuite) : on le déplace, jamais
            # de copie, sinon il resterait aussi dans son ancien dossier
            in_library = bool(root) and s.organize and _inside(src, root)
            was, before, tmp = lib.row(src) if in_library else None, {} if in_library and journal else None, None
            try:
                where = src                                       # le fichier où écrire les infos
                if s.organize and dest != src and not files.same(dest, src):
                    if dest.parent not in made:
                        if root and not root.is_dir():            # (sinon on en referait une vide à côté de la vraie)
                            raise Away(str(root))
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        made.add(dest.parent)
                    if dest.exists():                             # arrivé là entre-temps : on n'écrase jamais rien
                        dest = _unique(dest, set(), src)
                    here = s.mode == "move" or in_library
                    if here:
                        journal.record("move", src, dest)
                    if here and files.same_drive(src, dest.parent) and files.rename(src, dest):
                        t._moved_from, where = src, dest          # type: ignore[attr-defined]
                    else:                                         # copie sous un nom provisoire : elle n'apparaît que complète
                        where = tmp = files.copy_aside(src, dest)
                done_what: list[str] = []
                if s.write_tags:
                    cover = None
                    if t.cover_file and Path(t.cover_file).exists():
                        cover = Path(t.cover_file).read_bytes()
                    elif "cover" in pubs.wipe_of(t) and before is None and s.mode == "move":     # logo effacé : gardé de côté
                        covers.backup(tags.get_embedded_cover(where) or b"", dest)
                    tags.write_track(where, t, cover, replace_cover=bool(cover) and (
                        s.replace_existing_cover or t.edited or not t.has_cover), before=before)
                    if cover:
                        t.has_cover = True
                        stats["pochettes"] += 1
                        done_what.append("pochette")
                    done_what += [x for x in (t.genre, t.bpm and f"{t.bpm:.0f} BPM",
                                              t.key and f"{t.key} ({t.camelot})",
                                              t.energy and f"énergie {t.energy}") if x]
                if tmp:
                    if not here:
                        journal.record("copy", src, dest)
                    files.settle(tmp, dest)
                    tmp = None
                    if here:                                      # autre disque : l'original ne part qu'une fois la copie en place
                        try:
                            os.unlink(src)
                            t._moved_from = src                   # type: ignore[attr-defined]
                        except OSError as e:
                            self.log(f"⚠ {src.name} : bien rangé, mais l'original n'a pas pu être effacé ({e})")
                if s.write_tags and before:                       # de quoi annuler, même les infos
                    if "cover" in before:
                        before["cover"] = covers.backup(before["cover"], dest) or ""
                    if was:
                        before["row"] = {k: was[k] for k in self.UNDO_ROW if k in was}
                    journal.record("infos", None, dest, moved=dest != src, **before)
                if dest != src:
                    if not in_library:
                        t._src = str(src)                         # type: ignore[attr-defined]   (d'où il vient)
                else:                                             # réécrit sur place : ce n'est pas « un autre fichier »
                    st = os.stat(dest)
                    t.size, t.mtime = st.st_size, st.st_mtime
                t.path = dest
                if lib and _inside(dest, root):
                    if in_library and dest != src:
                        lib.move_entry(src, dest)
                        _prune_empty(src.parent, root)
                    lib.upsert(t, dest, source=None if was else src, was=was)
                if t.status == ST_DUPLICATE:
                    stats["doublons"] += 1
                    t.status = ST_DUP_DONE
                elif dest == src or t.status == ST_UNCHANGED:
                    stats["inchangés"] += 1
                else:
                    stats["rangés"] += 1
                    t.status = ST_DONE
                t._absent = False                                 # type: ignore[attr-defined]
                shown = lib.rel(dest) if root and _inside(dest, root) else dest.name
                self.log(f"✓ {shown}" + (f"  ·  {', '.join(done_what)}" if done_what else ""))
                if s.organize and s.save_folder_cover and t.status != ST_DUP_DONE:
                    album_dirs.setdefault(dest.parent, t)
            except Exception as e:
                files.drop(tmp)
                self.halted = _why_stop(e, src, root, self.roots)
                if self.halted:                                   # disque parti ou plein : ce morceau et les suivants attendent
                    self.log(f"⚠ Rangement arrêté : {self.halted}")
                    break
                if isinstance(e, FileNotFoundError) and not os.path.exists(src):
                    t._absent = True                              # type: ignore[attr-defined]   (gardé dans la liste, au cas où il revient)
                    stats["introuvables"] = stats.get("introuvables", 0) + 1
                    self.log(f"⚠ {src.name} : fichier introuvable")
                else:
                    t.status = ST_ERROR
                    t.error = f"Écriture : {e}"
                    stats["erreurs"] += 1
                    self.log(f"⚠ {src.name} : {e}")
            self.on_track(t)
            self.progress(i, total, "Rangement")

        if ahead is not None:
            ahead.shutdown(wait=False, cancel_futures=True)
        if lib:
            try:
                lib.end_batch()
            except sqlite3.Error as e:                      # la base est partie avec son disque
                self.halted = self.halted or _why_stop(e, None, root, []) or str(e)
            if self.halted and not files.reach(root):
                return stats
            self._marked = root
            if not self.then_done:
                self.done()

        # En mode « déplacer », supprime les dossiers source devenus vides
        if s.organize and s.mode == "move" and s.source_dir:
            src_root = Path(s.source_dir)
            for d in {Path(t._moved_from).parent for t in todo if t.status in (ST_DONE, ST_DUP_DONE) and getattr(t, "_moved_from", None)}:
                while d != src_root and src_root in d.parents:
                    try:
                        d.rmdir()                       # échoue (sans risque) si non vide
                    except OSError:
                        break
                    d = d.parent

        # Pochette de dossier (folder.jpg) quand le modèle range par album
        if s.organize and s.save_folder_cover and "{album}" in s.full_template.rsplit("/", 1)[0]:
            for d, t in album_dirs.items():
                target = d / (s.folder_cover_name or "folder.jpg")
                if target.exists():
                    continue
                data = None
                if t.cover_file and Path(t.cover_file).exists():
                    data = Path(t.cover_file).read_bytes()
                else:
                    emb = tags.get_embedded_cover(t.path)
                    data = covers.prepare(emb, s.cover_size) if emb else None
                if data:
                    try:
                        target.write_bytes(data)
                        journal.record("create", None, target)
                    except OSError:
                        pass

        if lib:
            try:
                lib.smart_playlists()
            except OSError as e:
                self.log(f"⚠ Playlists intelligentes : {e}")
            if s.make_playlists:
                try:
                    n = lib.make_playlists()
                    self.log(f"♫ {n} playlist(s) mises à jour dans {PLAYLISTS_DIR}")
                except OSError as e:
                    self.log(f"⚠ Playlists : {e}")
            if s.rb_export:
                try:
                    out, st = export_rekordbox(root, s, self.log, self.rb_collection)
                    self.log(f"rekordbox : {out.name} prêt ({st['morceaux']} morceaux, "
                             f"{st['playlists']} playlists) à importer dans rekordbox.")
                except Exception as e:
                    self.log(f"⚠ Export rekordbox : {e}")
        if journal and journal.count == 0 and journal.path.exists():
            journal.path.unlink()
        return stats

    def done(self) -> None:
        """Le rangement est fini ET noté : après une coupure, il n'y aura rien à retrouver."""
        if self._marked is not None:
            _running(self._marked, None)
            self._marked = None

    # ----------------------------------------------------------------------------------
    def run(self) -> dict:
        paths = self.scan()
        self.log(f"{len(paths)} fichier(s) audio trouvé(s).")
        tracks = self.analyze(paths)
        relocate = self.plan(tracks)
        return self.apply(tracks, relocate)

    def watch(self) -> None:
        """Surveille le dossier source et range automatiquement chaque nouveau morceau."""
        s = self.s
        if not s.dest_dir:
            raise ValueError("Choisis un dossier de destination.")
        lib = Library(Path(s.dest_dir))
        sizes: dict[str, int] = {}
        self.log(f"Surveillance de « {s.source_dir} » (toutes les {s.watch_interval} s)…")
        while not self.stop.is_set():
            try:
                candidates = [p for p in self.scan() if not lib.seen_source(p)]
            except FileNotFoundError as e:
                self.log(str(e))
                candidates = []
            ready = []
            for p in candidates:
                try:
                    size = p.stat().st_size
                except OSError:
                    continue
                # Fichier stable (taille inchangée depuis le dernier passage) = copie terminée
                if sizes.get(str(p)) == size:
                    ready.append(p)
                sizes[str(p)] = size
            if ready:
                self.log(f"Nouveau(x) fichier(s) : {len(ready)}")
                tracks = self.analyze(ready)
                relocate = self.plan(tracks)
                stats = self.apply(tracks, relocate)
                for t in tracks:
                    if t.status == ST_ERROR:
                        lib.mark_source(Path(t.path), "")
                for p in ready:
                    if p.exists():
                        lib.mark_source(p, "")
                    sizes.pop(str(p), None)
                self.log(summary(stats))
            self.stop.wait(max(3, int(s.watch_interval)))
        self.log("Surveillance arrêtée.")


def auto_workers() -> int:
    """Nombre d'analyses en parallèle : presque tous les cœurs, pour que le PC reste utilisable."""
    return calme.many()


def review(t: Track, s: Settings, mapper: GenreMapper) -> list[str]:
    """Ce qui mérite un coup d'œil avant de ranger (vide = rien à signaler)."""
    if t.status == ST_ERROR:
        return ["erreur"]
    if t.is_video or t.status not in (ST_READY, ST_DUPLICATE, ST_UNCHANGED):
        return []
    out = []
    why = style_doubt(t, s, mapper)
    if why:
        out.append(why)
    if not real_artist(t.artist):
        out.append("artiste inconnu")
    elif getattr(t, "_guess", False) and not t.edited and (t.match_score or 0) < 0.8:
        out.append("artiste deviné")
    if (t.quality_info or {}).get("verdict") == quality.BROKEN:
        out.append("fichier abîmé")
    if s.online_lookup and not t.edited and not t.cover_file and not t.has_cover:
        out.append("sans pochette")
    return out


def artist_keys(artist: str) -> list[str]:
    """« Chris Lorenzo Ft. High Jinx » -> ["chris lorenzo", "high jinx"]."""
    return [k for k in A.keys_of(artist or "") if real_artist(k)]


def broad_style(tag: str) -> str:
    """« Dance & Electro Pop » -> « Dance Pop » (étiquette fourre-tout), sinon ""."""
    return G.BROAD_TAGS.get(G.norm_genre(str(tag).replace("&", " and "))) or G.BROAD_TAGS.get(G.norm_genre(tag)) or ""


def style_candidates(t: Track, s: Settings, folder: bool = True) -> list[tuple[str, float, bool]]:
    """Tous les styles proposés pour un morceau, avec le poids de leur source."""
    cands: list[tuple[str, float, bool]] = []
    if t.existing.get("rb_genre"):                    # choisi par le DJ dans rekordbox
        cands.append((t.existing["rb_genre"], G.W_REKORDBOX, True))
    tag = t.existing.get("genre") or ""
    if tag and broad_style(tag):                      # « Dance & Electro Pop » : à défaut de mieux
        cands.append((broad_style(tag), G.W_BROAD, True))
    elif tag:                                         # tag du fichier (souvent juste : Beatport...)
        cands.append((tag, G.W_FILE_TAG_LOW if s.prefer_online_genre else G.W_FILE_TAG, True))
    cands += list(getattr(t, "_online_styles", []) or [])
    cands += list(getattr(t, "_hint_styles", []) or [])
    if folder and getattr(t, "_folder_style", "") and getattr(t, "_folder_ok", True):
        cands.append((t._folder_style, G.W_FOLDER, True))                # type: ignore[attr-defined]
    return cands


HARD_GROUP = ("Hardstyle", "Rawstyle", "Jumpstyle", "Hardcore", "Uptempo", "Frenchcore")
HARDSTYLE_LIKE = ("Hardstyle", "Rawstyle", "Jumpstyle")
HARDCORE_LIKE = ("Hardcore", "Uptempo", "Frenchcore")


def _bpm_fits(bpm: float, rng: tuple[float, float] | None) -> bool:
    if not bpm or not rng:
        return False
    lo, hi = rng
    return any(lo - 2 <= bpm * f <= hi + 2 for f in (1.0, 2.0))


def artist_list_hint(t: Track, mapper: GenreMapper, cands: list[tuple[str, float, bool]]) -> str | None:
    """Style d'un artiste connu (Warface -> Rawstyle, Cloonee -> Tech House), ou None."""
    return artist_hint(t, mapper, cands)[0]


def artist_hint(t: Track, mapper: GenreMapper, cands: list[tuple[str, float, bool]]) -> tuple[str | None, float]:
    """(style, poids). Pour un remix, c'est le remixeur qui compte. Le tempo départage les artistes à
    plusieurs styles (Showtek à 150 BPM : hardstyle) et évite les homonymes (un « Malice » qui fait
    du rap)."""
    v = identity.version(t.title)
    rx = identity.remixer(t.title) if v["credit"] else ""
    keys = A.keys_of(rx) if rx else artist_keys(t.artist)
    if v["remix"] and not any(mapper.artist_styles(k) for k in keys):
        return None, 0.0                              # remixeur inconnu : le style d'origine ne dit rien
    seen = {mapper.canonical(p) for raw, _w, _tr in cands for p in GenreMapper._pieces(raw)}
    seen.discard(None)
    # Classé « Dance & Electro Pop » (et pas dans Trance, Tech House…) : c'est sûrement un titre plus
    # grand public que d'habitude, sauf si c'est un remix
    pop = "Dance Pop"
    broad = not rx and broad_style(t.existing.get("genre") or "") == pop
    full = G.W_BROAD * 0.95 if broad else G.W_ARTIST_LIST
    fams = {mapper.family_of(c) for c in seen} | {mapper.parent(c) for c in seen}
    weak = None
    for k in keys[:5]:
        styles = mapper.artist_styles(k, int(t.year or 0))
        if not styles:
            continue
        era = A.knowledge()["epoques"].get(k)
        if era and t.year:                            # a changé de style : l'année décide
            st = next(st for y, st in era if int(t.year) <= y)
            if st in mapper.exact_names and (not t.bpm or _bpm_fits(t.bpm, mapper.bpm_range(st))):
                return st, full
        for st in styles:                             # une autre source dit pareil
            group = HARD_GROUP if st in HARD_GROUP else ()
            if st in seen or mapper.family_of(st) in fams and mapper.family_of(st) != st or seen & set(group):
                if not t.bpm or _bpm_fits(t.bpm, mapper.bpm_range(st)):
                    return st, G.W_ARTIST_LIST if st in seen and st != pop else full
        for st in styles:
            if t.bpm:
                if _bpm_fits(t.bpm, mapper.bpm_range(st)):
                    return st, full
                rng = mapper.bpm_range(st)
                if weak is None and rng and any(rng[0] * 0.86 <= t.bpm * f <= rng[1] * 1.16 for f in (1.0, 2.0)):
                    weak = st                         # Hardwell à 145 : sans doute quand même du big room
            elif all(mapper.is_generic(c) or c == mapper.parent(st) for c in seen):
                return st, full                       # pas de tempo, mais rien ne dit le contraire
    return weak, G.W_ARTIST_WEAK if weak else 0.0


def title_hint(t: Track, mapper: GenreMapper) -> str | None:
    """Style écrit dans le titre : « (Afro House Remix) », « (Afro House) », « [Hardstyle] »."""
    texts = [identity.version(t.title)["text"]] + identity.brackets(t.title)
    for text in texts:
        st = mapper.title_style(text) if text else None
        if st:
            return st
    return None


def fresh_style(t: Track, mapper: GenreMapper) -> tuple[str, str]:
    """Un style arrivé avec une nouvelle version irait-il mieux à ce morceau déjà classé ? (style, pourquoi) ou ("", "").
    Avant l'arrivée de « Retro House », un morceau étiqueté ainsi partait dans House."""
    if not mapper.fresh or t.genre in mapper.fresh or learn.get().track_style(t.artist, t.title):
        return "", ""                                 # (ce que tu as choisi toi-même ne se discute pas)

    def fits(st: str | None) -> bool:
        return bool(st) and st in mapper.fresh and (t.genre in mapper.covers.get(st, ()) or t.genre in mapper.came.get(st, ()) or mapper.akin(st, t.genre) or mapper.is_generic(t.genre))
    for raw in (t.genre_raw, t.existing.get("rb_genre"), t.existing.get("genre")):
        for piece in GenreMapper._pieces(raw or ""):
            st = mapper.canonical(piece)
            if fits(st):
                return st, f"étiqueté « {piece} »"
    st = title_hint(t, mapper)
    if fits(st):
        return st, "écrit dans le titre"
    st = mapper.keyword_style(t.album or "")
    if fits(st):
        return st, f"album « {t.album} »"
    st, w = artist_hint(t, mapper, [(t.genre, 1.0, True)])
    if fits(st) and w >= G.W_ARTIST_LIST:
        return st, "artiste connu pour ce style"
    return "", ""


def hard_tempo_check(t: Track, s: Settings, mapper: GenreMapper, cands) -> bool:
    """Un « hardstyle » à 200 BPM n'en est pas : c'est de l'uptempo, du frenchcore ou du hardcore
    (souvent rangé dans le même dossier). Un BPM de 100 en hardstyle est un 200 mesuré à moitié."""
    if t.genre not in HARDSTYLE_LIKE or not t.bpm or getattr(t, "_style_locked", False) or t.edited:
        return False
    if t.existing.get("rb_genre") or "ta correction" in t.sources:
        return False
    b = float(t.bpm)
    tagged = "rekordbox" in t.sources or bool(t.existing.get("bpm"))
    if 170 <= b <= 245:
        real = b
    elif 88 <= b <= 120 and not tagged:
        real = b * 2
    else:
        return False
    votes: dict[str, float] = {}
    for raw, w, _tr in cands:
        for piece in GenreMapper._pieces(raw):
            c = mapper.canonical(piece)
            if c in HARDCORE_LIKE:
                votes[c] = votes.get(c, 0.0) + float(w)
    hint = next((st for k in artist_keys(t.artist) for st in mapper.artist_styles(k) if st in HARDCORE_LIKE), None)
    if hint in HARDCORE_LIKE:
        votes[hint] = votes.get(hint, 0.0) + G.W_ARTIST_LIST
    if votes:
        style = max(votes, key=votes.get)
    else:
        style = "Uptempo" if real >= 185 else "Hardcore"
    if style not in mapper.canonical_names:
        return False
    t.genre = t.genre_raw = style
    if real != b:
        t.bpm = round(real, 2)
        t.add_source("BPM corrigé (style)")
    t.add_source("style d'après le tempo")
    return True


# Tempos typiques des styles électro (repli facultatif quand on ne sait que « Électro »)
def guess_electro_style(bpm: float, energy: int) -> str | None:
    b = float(bpm or 0)
    if 165 <= b <= 182:
        return "Drum & Bass"
    if 145 <= b < 165:
        return "Hard Techno"
    if 135 <= b < 145:
        return "Hard Techno" if energy >= 8 else "Techno"
    if 129 <= b < 135:
        return "Techno"
    if 123 <= b < 129:
        return "Tech House"
    if 115 <= b < 123:
        return "Deep House"
    return None


def fix_bpm_octave(t: Track, mapper: GenreMapper) -> bool:
    """BPM moitié / double / « triolet » (75 au lieu de 150 en hardstyle, 87 au lieu de 174 en
    drum & bass…) : ramené dans le tempo habituel du style. Les BPM de rekordbox ou déjà écrits
    dans le fichier ne sont pas touchés, sauf « 72 » pour un morceau mesuré à 145."""
    if not t.bpm or "rekordbox" in t.sources:
        return False
    rng = mapper.bpm_range(t.genre)
    if not rng:
        return False
    lo, hi = rng
    if lo - 1 <= t.bpm <= hi + 1:
        return False
    if t.existing.get("bpm") and "BPM du fichier corrigé" not in t.sources:
        m = getattr(t, "_bpm_measured", 0.0)

        def off(b: float) -> float:                       # distance au tempo habituel du style
            return max(0.0, math.log2(lo / b), math.log2(b / hi)) if b else 9.0
        if m and any(abs(m / t.bpm / r - 1) < 0.015 for r in (0.5, 2)) and off(m) + 0.2 < off(t.bpm):
            t.bpm = m
            t.add_source("BPM corrigé (style)")
            return True
        return False
    # (les corrections autres que moitié/double demandent un style sûr)
    sure = getattr(t, "_style_score", 9.0) >= 2.5
    for f in (2.0, 0.5, 1.5, 4 / 3, 2 / 3, 0.75) if sure else (2.0, 0.5):
        b = t.bpm * f
        if lo <= b <= hi:
            t.bpm = round(b, 2)
            t.add_source("BPM corrigé (style)")
            return True
    return False


def resolve_style(t: Track, s: Settings, mapper: GenreMapper) -> None:
    if t.edited and getattr(t, "_style_locked", False):
        return
    if getattr(t, "_ruled", None):                        # (le style de ta règle est remis juste après)
        t._ruled = {k: v for k, v in t._ruled.items() if k in ("added", "skipped")}     # type: ignore[attr-defined]
    _resolve(t, s, mapper)
    rules = regles.load_all()
    if rules:
        regles.apply(t, rules)


def learn_ear(t: Track) -> bool:
    """Portrait du son d'un morceau qui n'en a pas encore (analysé par une ancienne version)."""
    if t.ear or (t.duration or 0) > analysis.LONG_TRACK:
        return False
    k = memo.audio_key(t.path)
    t.ear = memo.get(k).get("ear") or ""
    if not t.ear:
        try:
            t.ear = oreille.portrait(*analysis.decode(t.path), cues=t.cues) or "-"
        except Exception as e:
            if not os.path.exists(t.path):
                return False
            log_error(f"Oreille {t.path}", e)
            t.ear = "-"
        memo.put(k, ear=t.ear)
    return True


SURE_EAR = 0.6                    # à partir de là, l'oreille n'a plus besoin d'être vérifiée


def shaky(t: Track, s: Settings, mapper: GenreMapper) -> str:
    """Pourquoi un style trouvé (nom, internet) ne tient pas bien debout. "" : il est solide."""
    rng, b = mapper.bpm_range(t.genre), float(t.bpm or 0)
    if rng and b and not any(rng[0] * 0.92 <= x <= rng[1] * 1.08 for x in (b, b * 2, b / 2)):
        return f"tempo inhabituel pour du {t.genre} ({round(b)} BPM)"
    score, (rival, against) = getattr(t, "_style_score", 9.0), getattr(t, "_rival", None) or ("", 0.0)
    heard = getattr(t, "_heard", None) or []
    if rival and rival != t.genre and against >= 0.75 * score and score < 4 and not (heard and heard[0][1] >= 0.4 and mapper.akin(heard[0][0], t.genre)):
        return f"{t.genre} ou {rival} ?"
    if score < G.WEAK and not any(p >= 0.2 and mapper.akin(g, t.genre) for g, p in heard[:2]):
        return "une seule source, pas très sûre"
    return ""


def style_doubt(t: Track, s: Settings, mapper: GenreMapper) -> str:
    """Pourquoi le style d'un morceau mérite un coup d'œil ("" : rien à redire)."""
    unknown = not t.genre or t.genre == s.unknown_genre
    if not unknown and (t.edited and getattr(t, "_style_locked", False) or regles.chosen_by_hand(t) or (getattr(t, "_ruled", None) or {}).get("style")
                        or "tes corrections (artiste)" in t.sources):
        return ""
    if getattr(t, "_from_library", False) and not hasattr(t, "_style_score"):
        return "style inconnu" if unknown else t.doubt                   # (jugé quand il a été rangé)
    if unknown:
        return "style inconnu"
    if mapper.is_generic(t.genre):
        return "style trop général"
    if getattr(t, "_by_ear", False):
        p = t._heard[0][1]
        return "" if p >= SURE_EAR else f"style reconnu au son à {round(100 * p)} %"
    if "style deviné (BPM)" in t.sources:
        return "style deviné d'après le tempo"
    return shaky(t, s, mapper)


def doubt_of(t: Track, s: Settings, mapper: GenreMapper) -> str:
    """Raison d'aller dans « À vérifier » : seulement si le style (ou l'artiste) décide du dossier."""
    if not (s.doubts_apart and s.organize):
        return ""
    if getattr(t, "_idea", "") and not t.edited:
        return f"au son, on dirait « {t._idea} »"
    folders = s.full_template.rpartition("/")[0]
    if re.search(r"\{(?:style|genre)\b", folders):
        why = style_doubt(t, s, mapper)
        if why:
            return why
    if re.search(r"\{(?:main_artist|artist|albumartist)\b", folders):
        if not real_artist(t.artist):
            return "artiste inconnu"
        if getattr(t, "_guess", False) and not t.edited and (t.match_score or 0) < 0.8:
            return "artiste deviné"
    return ""


def _resolve(t: Track, s: Settings, mapper: GenreMapper) -> None:
    t._by_ear = False                                                # type: ignore[attr-defined]
    t.sources = [x for x in t.sources if not x.startswith("reconnu au son")]
    cands = style_candidates(t, s)
    if getattr(s, "learn_corrections", True):
        mem = learn.get()
        fixed = mem.track_style(t.artist, t.title)
        if fixed:                                      # déjà corrigé à la main : on reprend ton choix
            t.genre, t.genre_raw = fixed, fixed
            t._style_score = 99.0                                    # type: ignore[attr-defined]
            t.add_source("ta correction")
            return
        votes = mem.artist_votes(t.artist)
        cands = cands + votes
    else:
        votes = []
    written = title_hint(t, mapper)
    if written:
        cands = cands + [(written, G.W_TITLE, True)]
    hinted, w = artist_hint(t, mapper, cands)
    if hinted:
        cands = cands + [(hinted, w, True)]
    t.genre, t.genre_raw, score, *t._rival = mapper.resolve_detail(cands, s.unknown_genre)
    if votes and t.genre in {v[0] for v in votes}:
        t.add_source("tes corrections (artiste)")
    elif written and t.genre == written:
        t.add_source("style écrit dans le titre")
    elif hinted and t.genre == hinted:
        t.add_source(f"artiste connu en {hinted}")
    t._style_score = score                                           # type: ignore[attr-defined]
    hard_tempo_check(t, s, mapper, cands)
    heard = getattr(t, "_heard", None)
    vague = t.genre == s.unknown_genre or not t.genre or mapper.is_generic(t.genre)
    if heard and s.style_by_ear and (vague and heard[0][1] >= getattr(t, "_heard_min", 0.42)
                                     or heard[0][1] >= SURE_EAR and not mapper.akin(heard[0][0], t.genre) and shaky(t, s, mapper)):
        t.genre = t.genre_raw = heard[0][0]
        t._style_score, t._by_ear = 1.0, True                        # type: ignore[attr-defined]
        t.add_source(f"reconnu au son ({round(100 * heard[0][1])} %)")
    if s.guess_style_bpm and mapper.is_generic(t.genre) and t.bpm:
        g = guess_electro_style(t.bpm, t.energy)
        if g:
            t.genre = g
            t.add_source("style deviné (BPM)")


def export_rekordbox(root: Path, s: Settings, log: LogFn = print,
                     coll: "rekordbox.RekordboxCollection | None" = None) -> tuple[Path, dict]:
    """Écrit <bibliothèque>/rekordbox.xml (collection + playlists) pour rekordbox."""
    root = Path(root)
    if coll is None and s.rb_xml and Path(s.rb_xml).exists():
        try:
            coll = rekordbox.RekordboxCollection(s.rb_xml)
        except Exception:
            coll = None
    notation = s.rb_key_notation if s.rb_key_notation in ("classic", "camelot") else \
        (coll.notation("auto") if coll else "classic")
    lib = Library(root)
    lib.prune()
    out = root / "rekordbox.xml"
    stats = rekordbox.export_xml(lib.all(), root, out, notation,
                                 coll.classic_names if coll else None, log, style_order=s.style_order,
                                 cue_opts=cue_options(s), label_comments=s.labels_in_comment, note_comments=s.notes_in_comment)
    return out, stats


def cue_options(s: Settings) -> dict:
    """Ce que les réglages demandent pour les repères dans rekordbox."""
    return {"kinds": list(s.cue_kinds), "hot": s.cue_hot, "auto": s.auto_cues,
            "loop_beats": s.cue_loop_beats if s.cue_loops else 0, "grid": s.rb_grid}


def _prune_empty(d: Path, root: Path) -> None:
    """Supprime les dossiers vidés (ex. « Inconnu » après correction du style)."""
    try:
        root = Path(root).resolve()
        d = Path(d).resolve()
        while d != root and root in d.parents:
            d.rmdir()                     # échoue (sans risque) si le dossier n'est pas vide
            d = d.parent
    except OSError:
        pass


def _why_stop(e: BaseException, src: Path | None, root: Path | None, roots: list[str]) -> str:
    """Une erreur qui se répéterait sur tous les morceaux suivants : on s'arrête là, rien n'est perdu."""
    if files.full(e):
        return "le disque de ta bibliothèque est plein"
    if isinstance(e, (OSError, sqlite3.Error)):
        if root is not None and not files.reach(root):
            return "ta bibliothèque n'est plus accessible (disque débranché ?)"
        if src is not None and not os.path.exists(src) and any(
                files.inside(src, r) and not files.reach(r) for r in [*roots, src.anchor] if r):
            return "le dossier à trier n'est plus accessible (disque débranché ?)"
    return ""


# ---------------------------------------------------------------- reprise après une coupure de courant
def _mark() -> Path:
    return data_dir() / "travaux" / "rangement-en-cours.json"


def _running(root: Path, journal: Journal | None) -> None:
    """Note qu'un rangement est en cours, puis qu'il est fini."""
    try:
        if journal is None:
            _mark().unlink(missing_ok=True)
        else:
            _mark().parent.mkdir(parents=True, exist_ok=True)
            _mark().write_text(json.dumps({"root": str(root), "journal": str(journal.path)}), encoding="utf-8")
    except OSError:
        pass


def recover(tracks: list[Track], log: LogFn = print) -> int | None:
    """Le dernier rangement a été coupé net (courant, plantage) : retrouve ce qui était déjà rangé, pour ne pas le
    refaire en double. None : rien à réparer."""
    try:
        m = json.loads(_mark().read_text(encoding="utf-8"))
        root, jpath = Path(m["root"]), Path(m["journal"])
    except (OSError, ValueError, KeyError):
        return None
    if not files.reach(root):
        return None                                               # (on réessaiera quand le disque sera revenu)
    n, lib = 0, Library(root)
    ops = []
    try:
        for line in jpath.read_text(encoding="utf-8").splitlines():
            try:
                ops.append(json.loads(line))
            except ValueError:
                continue                                          # (dernière ligne coupée)
    except OSError:
        pass
    mine = {os.path.normcase(str(t.path)): t for t in tracks if t.status in (ST_READY, ST_DUPLICATE, ST_UNCHANGED)}
    dirs, placed = set(), {os.path.normcase(str(t.path)): t for t in tracks if t.status in (ST_DONE, ST_DUP_DONE)}
    with lib.batch():
        for op in ops:
            if op.get("op") not in ("copy", "move") or not op.get("src"):
                continue
            src, dst = Path(op["src"]), Path(op["dst"])
            dirs.add(dst.parent)
            if not dst.exists() or (op["op"] == "move" and src.exists()):
                continue
            here = placed.pop(os.path.normcase(str(src)), None) if op["op"] == "move" else None
            if here is not None:                                  # corrigé après avoir été rangé : son nom avait changé
                here.path = here.dest = dst
                placed[os.path.normcase(str(dst))] = here
            t = mine.get(os.path.normcase(str(src)))
            if t is not None:
                t.path = t.dest = dst
                t.status = ST_DUP_DONE if t.status == ST_DUPLICATE else ST_DONE
                if not _inside(src, root):
                    t._src = str(src)                             # type: ignore[attr-defined]
                if op["op"] == "move":
                    t._moved_from = src                           # type: ignore[attr-defined]
                n += 1
            if _inside(dst, root) and lib.row(dst) is None:       # sa ligne n'avait pas eu le temps d'être écrite
                if op["op"] == "move" and lib.row(src) is not None:
                    lib.move_entry(src, dst)
                else:
                    try:
                        lib.upsert(t or placed.get(os.path.normcase(str(dst))) or tags.read_track(dst), dst, source=src)
                    except Exception as e:                        # noqa: BLE001
                        log_error(f"Reprise du rangement {dst}", e)
    for d in dirs:                                                # copies restées à moitié faites
        try:
            for x in os.listdir(d):
                if x.startswith(files.TEMP):
                    files.drop(d / x)
        except OSError:
            continue
    _running(root, None)
    if n:
        log(f"Le dernier rangement avait été coupé : {n} morceau(x) déjà rangé(s) retrouvé(s).")
    return n


def _inside(p: Path, root: Path | None) -> bool:
    return root is not None and files.inside(p, root)


def summary(stats: dict) -> str:
    return ("✔ Terminé : " + ", ".join(f"{v} {k}" for k, v in stats.items() if v)) if any(stats.values()) \
        else "✔ Terminé : rien à faire."
