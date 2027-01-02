"""L'atelier : écouter un morceau comme en club, le réparer, et lui fabriquer une intro et une outro pour le mixer.
Les calculs sont dans core/club.py, core/reparer.py et core/extended.py ; ici, les demandes de l'interface. Un seul morceau à la fois est
sur l'établi, gardé décodé tant que sa fenêtre est ouverte. Rien n'est écrit avant « Garder »."""
from __future__ import annotations

import copy
import os
import re
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from core import analysis, calme, club, convertir, ecrire, extended, files, history, memo, organizer, reparer, separation, voix, waves
from core.errlog import log_error
from core.library import Journal, Library
from core.model import ST_ERROR, ST_PENDING, ST_WORKING
from core.textutil import safe_component

HARD = ("Hardstyle", "Hardcore")                            # familles où le kick dure tout le temps
SHORT = re.compile(r"\s*[(\[][^()\[\]]*\b(?:radio|short|single|clean|original|video|album)\b[^()\[\]]*[)\]]|\s+-\s+(?:radio|short)\s+(?:edit|mix|version)\s*$", re.I)


OURS = {"fr": "Extended maison", "en": "Home Extended", "nl": "Eigen Extended"}          # (reconnus par core/identity.py)


class Bench:
    """Ce qui est sur l'établi."""

    def __init__(self, uid: int, tool: str, path, **more):
        self.uid, self.tool, self.path = uid, tool, str(path)
        self.y = self.out = None
        self.sr = 0
        self.__dict__.update(more)


class Atelier:
    def _setup_bench(self) -> None:
        self._bench: Bench | None = None
        self.trials: dict[str, tuple] = {}                  # les essais qu'on écoute : (son, fréquence)
        self._trial_waves: dict[str, bytes] = {}
        self._trial_n = 0
        self._refs: tuple = (None, {})
        self._refs_seen = 0.0

    # ==================================================================================
    # En club
    # ==================================================================================
    def _untested(self) -> list:
        return [t for t in self._mine() if not t.club and t.status != ST_ERROR and 20 < (t.duration or 0) <= analysis.LONG_TRACK]

    def _club(self, t, stop=None) -> bool:
        """Mesure un morceau, et s'en souvient."""
        k = os.path.normcase(str(t.path))
        if k in self._held:                                                  # (en train d'être déplacé)
            return False
        self._opened[k] = 1
        try:
            key = memo.audio_key(t.path)
            got = memo.get(key).get("club")
            if not got:
                m = club.measure(t.path, stop)
                if stop is not None and stop.is_set():
                    return False
                got = m.pack() if m else "-"
                memo.put(key, club=got)
            t.club = got
        except Exception as e:                                               # noqa: BLE001
            if not os.path.exists(t.path):
                return False                                                 # (disque débranché : ce sera pour une autre fois)
            log_error(f"Test club {t.path}", e)
            t.club = "-"
        finally:
            self._opened.pop(k, None)
        if getattr(t, "_from_library", False) and self.s.dest_dir:
            with self.lock:
                Library(Path(self.s.dest_dir)).update(t.path, club=t.club)
        return True

    def _club_refs(self) -> dict:
        """À quoi comparer, style par style : tes morceaux déjà mesurés."""
        if time.time() - self._refs_seen < 3:                                # (ouvrir un morceau ne relit pas les 20 000 autres)
            return self._refs[1]
        ours = [x for x in self._mine() if len(x.club) > 1]
        sig = hash(tuple((x.genre, x.club[:18]) for x in ours))
        if self._refs[0] != sig:
            by: dict[str, list] = {}
            for x in ours:
                m = club.read(x.club)
                if m:
                    by.setdefault(x.genre or "", []).append(m)
            self._refs = (sig, {g: club.usual(ms) for g, ms in by.items()})
        self._refs_seen = time.time()
        return self._refs[1]

    def club_json(self, t, refs: dict | None = None, brief: bool = False) -> dict | None:
        m = club.read(t.club)
        if m is None:
            return None
        ref, loud, n = (refs if refs is not None else self._club_refs()).get(t.genre or "") or club.usual([])
        d = club.judge(m, t.quality_info, ref, loud)
        if brief:
            return {"uid": t.uid, "verdict": d["verdict"], "bad": [c for c in d["checks"] if c["level"]]}
        return {**d, "bands": [round(float(v), 1) for v in m.bands], "ref": [round(float(v), 1) for v in ref], "hz": [round(float(v)) for v in club.CENTERS],
                "n": n, "style": t.genre or "", "lufs": round(m.lufs, 1), "fix": self._fixable(t)}

    def _fixable(self, t) -> bool:
        """Peut-on remplacer ce fichier par une version réparée ?"""
        return bool(getattr(t, "_from_library", False))

    def api_club(self, uid: int) -> dict:
        """Ce morceau sur un gros système : mesuré maintenant s'il ne l'a jamais été (une seconde)."""
        from .studio import UserError
        t = self.get(uid)
        self._need_audio([t])
        if (t.duration or 0) > analysis.LONG_TRACK:
            raise UserError("Le test club est fait pour un morceau, pas pour un mix entier.")
        if not club.read(t.club):
            self._club(t)
        if not t.quality_info and self._fixable(t):
            self._sound_check(t, Library(Path(self.s.dest_dir)))
        d = self.club_json(t)
        if d is None:
            raise UserError("Je n'arrive pas à mesurer ce fichier.")
        return d

    def api_clubs(self) -> dict:
        """Toute ta musique : ce qui est prêt, et ce qu'il faut regarder."""
        self._refs_seen = 0.0
        refs, rows = self._club_refs(), []
        for t in self._mine():
            d = self.club_json(t, refs, True)
            if d:
                rows.append(d)
        n = {v: sum(1 for r in rows if r["verdict"] == v) for v in club.VERDICTS}
        rows = [r for r in rows if r["bad"]]
        rows.sort(key=lambda r: (-max(c["level"] for c in r["bad"]), -sum(c["level"] for c in r["bad"])))
        return {"n": n, "items": rows[:1500], "left": len(self._untested()), "running": "club" in self.jobs}

    def api_clubs_check(self) -> dict:
        from .studio import UserError
        todo = self._untested()
        if not todo:
            raise UserError("Tout est déjà testé.")

        def job(job):
            done, last = [0], [time.time()]

            def one(t):
                if job.stop.is_set():
                    return
                self._club(t, job.stop)
                with self.lock:
                    done[0] += 1
                self.progress(job, done[0], len(todo))
                if time.time() - last[0] > 3:
                    last[0] = time.time()
                    self.emit("clubs")
            with ThreadPoolExecutor(max_workers=calme.many()) as ex:
                list(ex.map(one, todo))
            self.emit("clubs")
            return ""
        self.start("club", "Test club", job, silent=True)
        return {"n": len(todo)}

    # ==================================================================================
    # L'établi
    # ==================================================================================
    def _on_bench(self, uid: int, tool: str):
        """Vérifie qu'on peut travailler sur ce morceau, et libère l'établi."""
        from .studio import UserError
        t = self.get(uid)
        if t.is_video or t.status in (ST_ERROR, ST_PENDING, ST_WORKING):
            raise UserError("Ce morceau n'est pas encore prêt : laisse l'analyse se finir.")
        if (t.duration or 0) > analysis.LONG_TRACK:
            raise UserError("C'est trop long : l'atelier travaille sur un morceau, pas sur un mix entier.")
        self._need_audio([t])
        self._clear_bench()
        self._bench = Bench(int(uid), tool, t.path)
        return t

    def _clear_bench(self) -> None:
        from .studio import UserError
        if self._bench is not None and getattr(self._bench, "saving", False) and "atelier" in self.jobs:
            raise UserError("Attends une seconde : j'enregistre la version d'avant.")
        self.cancel("atelier", 8)
        self._bench = None
        with self.lock:
            for k in [k for k in self.trials if k != self._live.get("trials")]:
                self.trials.pop(k, None)
                self._trial_waves.pop(k, None)

    def api_bench_close(self) -> dict:
        """La fenêtre se ferme : la mémoire est rendue. Un enregistrement commencé va jusqu'au bout."""
        self._live.pop("trials", None)
        if self._bench is not None and getattr(self._bench, "saving", False) and "atelier" in self.jobs:
            self._bench.away = True
        else:
            self._clear_bench()
        return {}

    def _work(self, b: Bench, tool: str, fn) -> None:
        """Lance fn(job, tell) pour ce qui est sur l'établi. Une panne est dite dans la fenêtre, pas en bas de l'écran."""
        from .studio import UserError

        def tell(job, **data):
            if not job.stop.is_set() and self._bench is b:
                self.emit("atelier", uid=b.uid, tool=tool, **data)

        def job(job):
            try:
                fn(job, lambda **d: tell(job, **d))
            except (extended.Stopped, reparer.Stopped, ecrire.Stopped, separation.Stopped):
                return ""
            except (extended.Impossible, reparer.Impossible, UserError, convertir.Busy) as e:
                tell(job, wrong=str(e))
            except MemoryError:
                tell(job, wrong="Pas assez de mémoire : ferme d'autres programmes et réessaie.")
            except Exception as e:                                           # noqa: BLE001
                log_error(f"Atelier, {tool}", e)
                tell(job, wrong=f"Ça n'a pas marché ({type(e).__name__} : {e}).")
            finally:
                b.saving = False
                if getattr(b, "away", False) and self._bench is b:           # (fenêtre fermée pendant l'enregistrement)
                    self._bench = None
                    with self.lock:
                        self.trials.clear()
                        self._trial_waves.clear()
            return ""
        self.cancel("atelier", 10)
        self.start("atelier", "Atelier", job, silent=True)

    def _try(self, y: np.ndarray, sr: int, wave: bytes | None) -> str:
        """Pose un essai sur l'étagère : il s'écoute à « /essai/<id>.wav »."""
        with self.lock:
            self._trial_n += 1
            id_ = f"e{self._trial_n}"
            if wave:
                self._trial_waves[id_] = wave
        self._shelve("trials", id_, (y, sr), 2)
        with self.lock:
            for k in [k for k in self._trial_waves if k not in self.trials]:
                self._trial_waves.pop(k, None)
        return id_

    def trial_wave(self, id: str) -> bytes | None:                            # noqa: A002
        return self._trial_waves.get(id)

    def _still(self, uid: int, tool: str) -> Bench:
        from .studio import UserError
        b = self._bench
        if b is None or b.uid != int(uid) or b.tool != tool or b.y is None:
            raise UserError("Rouvre ce morceau : il n'est plus sur l'établi.")
        return b

    # ==================================================================================
    # Réparer
    # ==================================================================================
    def api_repair(self, uid: int) -> dict:
        """Écoute tout le morceau, et dit ce qui ne va pas (évènement « atelier »)."""
        t = self._on_bench(uid, "repair")
        b = self._bench

        def work(job, tell):
            b.bilan, b.y, b.sr = reparer.look(t.path, t.cues, job.stop)
            x = b.bilan
            tell(found=[{"k": k, "on": bool(v), "v": {"clics": round(x.clicks), "coupe": round(x.clips), "cote": round(x.side, 1), "mono": round(x.bass, 1), "decalage": round(max(map(abs, x.shift)) * 100, 1)}[k]}
                        for k, v in x.found().items()], flip=x.flip, peak=round(x.peak, 1))
        self._work(b, "repair", work)
        return {"keep": self._fixable(t), "ext": ecrire.suffix_for(t.path).lstrip(".").upper()}

    def api_repair_make(self, uid: int, what: dict) -> dict:
        """`what` : {clics: 0 à 2 ou null, coupe, cote, mono, decalage}. Le résultat arrive par « atelier » : un son à quatre canaux, avant et après."""
        b, t = self._still(uid, "repair"), self.get(uid)
        clics = what.get("clics")
        ask = {"clics": None if clics is None or clics is False else max(0, min(2, int(clics))), **{k: bool(what.get(k)) for k in ("coupe", "cote", "mono", "decalage")}}

        def work(job, tell):
            last = [0.0]

            def step(i, n):
                if time.time() - last[0] > 0.15 or i >= n:
                    last[0] = time.time()
                    tell(p=round(i / max(1, n), 3))
            r = reparer.repair(b.y, b.sr, b.bilan, ask, t.cues, job.stop, step)
            b.out = r.after
            wave = waves.from_audio(*extended.mono(r.after.astype(np.float32) / 32768, r.sr))
            b.wave = wave
            id_ = self._try(np.concatenate([r.before, r.after], axis=1), r.sr, wave)
            tell(trial={"id": id_, "dur": round(len(r.after) / r.sr, 3), "clics": r.clicks, "coupe": r.clips, "gain": round(float(20 * np.log10(max(r.gain, 1e-6))), 1), "done": r.done})
        self._work(b, "repair", work)
        return {}

    def api_repair_keep(self, uid: int) -> dict:
        """La version réparée prend la place du morceau ; l'original part dans « _Archives », et tout s'annule."""
        from .studio import UserError
        b, t = self._still(uid, "repair"), self.get(uid)
        if b.out is None:
            raise UserError("Répare d'abord le morceau.")
        if not self._fixable(t):
            raise UserError("Range d'abord ce morceau : sa version réparée prendra sa place dans ta bibliothèque.")
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours.")
        root = self._need_library()
        why = ecrire.possible(t.path)
        if why:
            raise UserError(why)
        if 0 <= files.free(root) < len(b.out) * 5:
            raise UserError("Pas assez de place sur le disque de ta bibliothèque.")

        def work(job, tell):
            lib, lock = Library(root), threading.Lock()
            src, ext = Path(t.path), ecrire.suffix_for(t.path)
            dst = src if src.suffix.lower() == ext else convertir.free(src.with_suffix(ext))
            tmp = files.temp_of(dst)
            rate = 320
            ecrire.write(b.out, b.sr, tmp, t, src, rate, job.stop)
            journal = Journal(lib, kind="reparer", label=f"Réparé : {t.artist + ' – ' if t.artist else ''}{t.title or src.stem}")

            def dress(new):
                lossless = ext in ecrire.LOSSLESS
                new.codec, new.lossless, new.bitrate = ext.lstrip("."), lossless, 0 if lossless else rate
                new.sample_rate = b.sr if lossless else 44100
                new.quality_info, new.club, new.sound = {}, "", ""
            try:
                new, known, _wave = convertir.swap(t, lib, journal, tmp, dst, lock, self._hands_off, dress)
            finally:
                self._held.clear()
            k = memo.audio_key(dst)
            if k:                                                            # (les mêmes instants qu'avant : repères, tonalité et voix restent vrais)
                memo.put(k, **{n: v for n, v in (known or {}).items() if n not in ("v", "quality", "club", "sound", "loudness", "mix")})
                waves.save(k, b.wave)
            try:
                self._sound_check(new, lib)
            except Exception as e:                                           # noqa: BLE001
                log_error("Qualité après réparation", e)
            with self.lock:
                self.lib_uid[os.path.normcase(str(new.path))] = t.uid
            self._carry_on({os.path.normcase(str(src)): new})
            self.touch(*[x for x in self.lib if x.uid == t.uid])
            tell(kept=t.uid)
        b.saving = True
        self._work(b, "repair", work)
        return {}

    # ==================================================================================
    # Extended maison
    # ==================================================================================
    def api_extended(self, uid: int) -> dict:
        """Écoute le morceau : la batterie qu'on peut reprendre, ce qu'il a déjà. La suite par « atelier »."""
        t = self._on_bench(uid, "extended")
        b = self._bench

        def work(job, tell):
            y, sr = extended.load(t.path, job.stop)
            m, s2 = extended.mono(y, sr)
            p = extended.study(m, s2, t.cues, voix.unpack(t.voice) or [])
            b.y, b.sr, b.plan, b.cut = y, sr, p, {}
            tell(plan={"bpm": round(p.bpm, 2), "n": len(p.loops), "intro": _round16(p.intro), "outro": _round16(p.outro), "dur": round(len(y) / sr, 2)})
        self._work(b, "extended", work)
        return {"keep": True, "title": self._long_title(t), "split": separation.supported(), "ready": separation.ready(), "stems": bool(self.stems_json(t))}

    def _long_title(self, t) -> str:
        base = " ".join(SHORT.sub(" ", t.title or t.path.stem).split())
        return f"{base or t.title} ({OURS.get(self.s.lang, OURS['fr'])})"

    def api_extended_make(self, uid: int, intro: int = 32, outro: int = 32, loop: int = 0, swell: bool = True) -> dict:
        from .studio import UserError
        b, t = self._still(uid, "extended"), self.get(uid)
        intro, outro = (n if n in extended.LENGTHS else 32 for n in (int(intro), int(outro)))
        if not intro and not outro:
            raise UserError("Choisis une intro, une outro, ou les deux.")

        def work(job, tell):
            p = b.plan
            i = int(loop) % len(p.loops)
            if i not in b.cut:
                real = self._true_drums(b, t, i, job, tell)
                b.cut[i] = (extended.loop_of(b.y, b.sr, p, i, *(real or ()), hard=self.mapper.family_of(t.genre) in HARD), bool(real))
            if job.stop.is_set():
                return
            D, true = b.cut[i]
            v = extended.build(b.y, b.sr, p, D, intro, outro, bool(swell), p.loops[i][2])
            b.out = v
            b.ask = (intro, outro)
            m, s2 = extended.mono(v.sound, b.sr)
            b.wave = waves.from_audio(m, s2)
            id_ = self._try((np.clip(v.sound, -1, 1) * 32767).astype("<i2"), b.sr, b.wave)
            first, _, _, size = p.loops[i]
            tell(trial={"id": id_, "dur": round(len(v.sound) / b.sr, 3), "start": round(v.start, 3), "outro": round(v.outro, 3), "loop": i, "from": first + 1, "to": first + size,
                        "true": true, "intro": intro, "end": outro})
        self._work(b, "extended", work)
        return {}

    def _true_drums(self, b: Bench, t, i: int, job, tell) -> tuple[np.ndarray, int] | None:
        """La vraie batterie de ce passage, séparée du reste : (son, où il commence dans le morceau). None : pas de module, ou le kick n'y
        est pas (le réseau range les longs kicks du hardstyle avec la basse)."""
        p, sr = b.plan, b.sr
        first, _, _, size = p.loops[i]
        if sr != 44100:
            return None
        a, e = int(round((p.one + first * p.bar - 3) * sr)), int(round((p.one + (first + size) * p.bar + 3) * sr))
        a, e = max(0, a), min(len(b.y), e)
        try:
            import soundfile as sf
            d = self.stems_dir(t)
            s = separation.read(d) if d else None
            if s and "batterie" in s["files"]:
                with sf.SoundFile(str(d / s["files"]["batterie"])) as f:
                    if f.samplerate != sr:
                        return None
                    f.seek(min(a, f.frames))
                    got = f.read(e - a, dtype="float32", always_2d=True)
            elif separation.ready() and "separer" not in self.jobs:
                tell(step="J'isole sa batterie…")
                with tempfile.TemporaryDirectory(prefix="ms-", ignore_cleanup_errors=True) as tmp:
                    w, loud = Path(tmp) / "passage.wav", min(1.0, 0.99 / max(1e-6, float(np.abs(b.y[a:e]).max())))
                    sf.write(str(w), b.y[a:e] * loud, sr, subtype="FLOAT")
                    r = separation.split(w, Path(tmp) / "sortie", "passage", ["batterie"], "flac", lambda pct, left, dev: tell(p=round(pct, 3)), job.stop)
                    got, _ = sf.read(str(Path(tmp) / "sortie" / r["files"]["batterie"]), dtype="float32", always_2d=True)
                    got = got / loud
            else:
                return None
        except separation.Stopped:
            raise
        except Exception as ex:                                              # noqa: BLE001  (sans elle, on fait avec l'autre méthode)
            log_error("Batterie séparée", ex)
            return None
        if len(got) < size * p.bar * sr * 0.9:
            return None
        return (got, a) if extended.has_kick(got, b.y[a:e], sr, p, first, size, a) else None

    def api_extended_keep(self, uid: int, title: str = "") -> dict:
        """Un nouveau morceau, à côté de l'original qui ne change pas."""
        from .studio import UserError
        b, t = self._still(uid, "extended"), self.get(uid)
        if b.out is None:
            raise UserError("Fabrique d'abord la nouvelle version.")
        if self.busy():
            raise UserError("Attends la fin de l'opération en cours.")
        ours = self._fixable(t)
        if ours:
            self._need_disk([t])
        why = ecrire.possible(t.path)
        if why:
            raise UserError(why)
        folder = Path(t.path).parent
        if 0 <= files.free(folder) < len(b.out.sound) * 7:
            raise UserError("Pas assez de place sur ce disque.")
        name = " ".join(str(title or "").split())[:200] or self._long_title(t)

        def work(job, tell):
            v, ext = b.out, ecrire.suffix_for(t.path)
            new = copy.copy(t)
            new.title, new.mix, new.labels, new.sources = name, OURS.get(self.s.lang, OURS["fr"]), list(t.labels), [*t.sources]
            new.cues, new.voice = extended.carry(t.cues, v, b.plan), voix.pack(_moved(voix.unpack(t.voice), v.shift, v.outro or 1e9))
            new.rb = {k: x for k, x in (t.rb or {}).items() if k not in ("tempo", "marks")}
            if (t.rb or {}).get("marks"):
                new.rb["marks"] = convertir.shift(t.rb["marks"], v.shift)
            new.duration, new.sound, new.stems, new.club, new.quality_info = len(v.sound) / v.sr, "", "", "", {}
            lossless = ext in ecrire.LOSSLESS
            new.codec, new.lossless, new.bitrate, new.sample_rate = ext.lstrip("."), lossless, 0 if lossless else 320, v.sr if lossless else 44100
            new.path = Path(t.path).with_suffix(ext)
            dst = convertir.free(self._place_of(t, new) if ours else folder / (safe_component(f"{t.artist} - {name}" if t.artist else name) + ext))
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = files.temp_of(dst)
            ecrire.write(v.sound, v.sr, tmp, new, Path(t.path), 320, job.stop)
            files.settle(tmp, dst)
            new.path = new.dest = dst
            st = dst.stat()
            new.size, new.mtime = st.st_size, st.st_mtime
            k, known = memo.audio_key(dst), memo.get(memo.audio_key(t.path))
            if k:
                memo.put(k, **{n: known.get(n) for n in ("key", "key_confidence", "kv", "bpm", "energy", "kick", "thud", "ear") if known.get(n) is not None}, voice=new.voice or None,
                         cues=new.cues or None, cues_bpm=t.bpm if new.cues else None)
                waves.save(k, b.wave)
            what = f"Extended maison : {t.artist + ' – ' if t.artist else ''}{name.removesuffix(f' ({new.mix})')}"
            if ours:
                lib = Library(Path(self.s.dest_dir))
                Journal(lib, kind="extended", label=what).record("create", None, dst)
                new._from_library = True                                     # type: ignore[attr-defined]
                lib.upsert(new, dst, source=dst)
                try:
                    self._sound_check(new, lib)
                except Exception as e:                                       # noqa: BLE001
                    log_error("Qualité de l'extended", e)
                self.load_library()
                self._write_playlists()
                uid_ = self.lib_uid.get(os.path.normcase(str(dst)), 0)
            else:
                from core.pipeline import reserve_uids
                a = history.begin("extended", what)
                a.record("create", None, dst)
                a.finish()
                new.uid = reserve_uids(1) + 1
                new.dest, new.edited = None, True
                self._on_track(new)
                self.replan(force=True)
                uid_ = new.uid
            tell(kept=uid_)
        b.saving = True
        self._work(b, "extended", work)
        return {}

    def _place_of(self, t, new) -> Path:
        """Où va la nouvelle version : à côté de l'original, ou dans le dossier « Extended » si tes styles sont rangés par version."""
        rel = organizer.render(self.s.full_template, new, self.s.unknown_genre, self.s.use_version_folders, self.s.version_plain)
        return Path(self.s.dest_dir) / rel if self.s.use_version_folders and not t.folder else Path(t.path).parent / rel.name


def _round16(beats: int) -> int:
    """28 temps et une relance : 32, comme on le dit."""
    return int(round(beats / 16)) * 16


def _moved(parts: list | None, by: float, top: float) -> list | None:
    return None if parts is None else [[round(a + by, 1), round(min(b + by, top), 1)] for a, b in parts if 0 <= a + by < top]

