"""Version 6.6 : le travail est gardé, et rien ne se perd quand un dossier ou un disque disparaît."""
from __future__ import annotations

import errno
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_HOME = tempfile.mkdtemp()
os.environ.setdefault("XDG_CONFIG_HOME", _HOME)
if os.name == "nt":
    os.environ["APPDATA"] = _HOME

from app.studio import Studio, UserError  # noqa: E402
from core import files, library, pipeline, travail  # noqa: E402
from core.config import Settings  # noqa: E402
from core.library import Away, Library  # noqa: E402
from core.model import ST_DONE, ST_READY, Track  # noqa: E402

NAMES = ["FISHER - Losing It", "Cloonee - Sun Goes Down", "Amelie Lens - Follow", "Charlotte de Witte - Doppler", "Boris Brejcha - Gravity", "Eric Prydz - Opus"]


def noise(path: Path, seed: int, seconds: float = 3.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    r = np.random.default_rng(seed)
    n = int(22050 * (seconds + seed % 5))
    sf.write(path, (r.normal(0, 0.1, n) * (1 + np.sin(np.arange(n) / 2000 * (1 + seed % 7)))).astype(np.float32), 22050)
    return path


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.cfg = self.dir / "cfg"
        self._env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.cfg), "APPDATA": str(self.cfg)})
        self._env.start()
        self._letters = mock.patch.object(files, "drives", return_value=None)     # (les lettres de Windows ont leur propre test)
        self._letters.start()
        self.src, self.lib = self.dir / "a trier", self.dir / "Musique"
        for i, n in enumerate(NAMES):
            noise(self.src / ("house" if i < 3 else "techno") / f"{n}.wav", i)
        s = Settings.load()
        s.online_lookup = s.find_voice = s.style_by_ear = s.rb_export = False
        s.source_dir, s.dest_dir = str(self.src), str(self.lib)
        s.save()
        self.open: list[Studio] = []

    def tearDown(self):
        for st in self.open:
            st.closing = True
        self._letters.stop()
        self._env.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def studio(self) -> Studio:
        """Un lancement du logiciel."""
        pipeline._UID.last = 0
        library._ROWS.clear()
        files._real.clear()
        ev = []
        st = Studio(ev.append)
        st.ev = ev
        self.open.append(st)
        st.wake()
        st.load_library()
        st.catch_up()
        self.wait(st)
        return st

    @staticmethod
    def wait(st: Studio, t: float = 30):
        end = time.time() + t
        calm = 0
        while calm < 6 and time.time() < end:
            calm = 0 if st.jobs or st._paused else calm + 1
            time.sleep(0.02)

    def analysed(self) -> Studio:
        st = self.studio()
        st.api_analyze()
        self.wait(st)
        self.assertEqual(len(st.tracks), 6)
        return st

    @staticmethod
    def by(st: Studio, name: str) -> Track:
        return next(t for t in st.tracks if name in str(t.path) or name in t.artist)

    @staticmethod
    def said(st: Studio, kind: str = "toast") -> str:
        return " | ".join(str(e.get("msg", "")) for e in st.ev if e["ev"] == kind)


class TestPack(unittest.TestCase):
    def test_nothing_is_lost(self):
        from core.online import Match
        t = Track(path=Path("/x/é ü.mp3"), uid=7, title="A", bpm=128.5, cues=[{"pos": 1.5, "manual": True}], from_filename={"title", "artist"})
        t._matches = [Match(source="Deezer", title="A", cover_urls=["u"], styles=[("House", 1.0, True)] if hasattr(Match("x"), "styles") else [])] \
            if "styles" in Match.__dataclass_fields__ else [Match(source="Deezer", title="A", cover_urls=["u"])]
        t._heard, t._label_no, t._moved_from = [("House", 0.5)], {"x"}, Path("/y")
        t._bizarre = threading.Lock()                                      # objet qui ne s'écrit pas : laissé de côté
        u = travail.unpack(travail.pack(t))
        for k, v in vars(t).items():
            if k != "_bizarre":
                self.assertEqual(getattr(u, k), v, k)
        self.assertIsInstance(u._heard[0], tuple)


class TestResume(Case):
    def test_closed_and_opened_again(self):
        st = self.analysed()
        a, b = self.by(st, "FISHER"), self.by(st, "Opus")
        st.api_edit([a.uid], {"genre": "Tech House", "comment": "peak time"})
        st.api_exclude([b.uid])
        before = {t.uid: st.tj(t) for t in st.tracks}
        st.close()
        st = self.studio()
        self.assertEqual({t.uid: st.tj(t) for t in st.tracks}, before)
        self.assertEqual(st.api_state()["restored"]["n"], 6)
        self.assertEqual(st.source, str(self.src))
        self.assertTrue(self.by(st, "FISHER").edited)
        self.assertEqual(st.work_json()["left"], 0)
        noise(self.dir / "autre" / "X - Y.wav", 40)                       # un numéro ne sert jamais deux fois
        st.api_analyze(paths=[str(self.dir / "autre" / "X - Y.wav")], append=True)
        self.wait(st)
        self.assertEqual(len({t.uid for t in st.tracks}), 7)
        st.api_apply()
        self.wait(st)
        self.assertEqual(sum(t.status == ST_DONE for t in st.tracks), 6)
        st.close()
        self.assertEqual(sum(t.status == ST_DONE for t in self.studio().tracks), 6)

    def test_saved_without_closing(self):
        """Plantage : ce qui a été corrigé il y a deux secondes est déjà écrit."""
        st = self.analysed()
        st.api_edit([self.by(st, "Lens").uid], {"title": "Follow (Live)"})
        time.sleep(1.6)
        self.assertEqual(self.by(self.studio(), "Lens").title, "Follow (Live)")

    def test_stopped_then_resumed(self):
        """Arrêtée au milieu, l'analyse ne reprend que le reste, sans toucher à ce qui est corrigé."""
        heard, real = [], pipeline.Pipeline.listen

        def slow(p, t):
            heard.append(t.path.name)
            if len(heard) > 2:
                time.sleep(0.15)
            real(p, t)
        st = self.studio()
        st.s.workers = 1
        with mock.patch.object(pipeline.Pipeline, "listen", slow):
            st.api_analyze()
            while len(heard) < 4:
                time.sleep(0.01)
            st.api_stop()
            self.wait(st)
            left = len(st.left)
            self.assertTrue(1 <= left <= 4, left)
            half = next(t for t in st.tracks if getattr(t, "_partial", False))
            st.api_edit([half.uid], {"title": "Mon titre", "genre": "Trance"})
            st.close()
            st = self.studio()
            self.assertEqual((len(st.tracks), len(st.left)), (6, left))
            done = {t.path.name for t in st.tracks if not getattr(t, "_partial", False)}
            heard.clear()
            st.api_resume()
            self.wait(st)
        self.assertFalse(done & set(heard))
        self.assertEqual((len(st.tracks), st.left), (6, {}))
        self.assertTrue(all(t.sound or t.quality_info for t in st.tracks))
        mine = next(t for t in st.tracks if t.edited)
        self.assertEqual((mine.title, mine.genre, mine.uid), ("Mon titre", "Trance", half.uid))

    def test_sorted_before_the_end(self):
        """Analyse arrêtée, on range ce qui est prêt, puis on reprend : rien n'est rangé deux fois."""
        n, real = [0], pipeline.Pipeline.listen

        def slow(p, t):
            n[0] += 1
            if n[0] > 2:
                time.sleep(0.15)
            real(p, t)
        st = self.studio()
        st.s.workers = 1
        with mock.patch.object(pipeline.Pipeline, "listen", slow):
            st.api_analyze()
            while n[0] < 4:
                time.sleep(0.01)
            st.api_stop()
            self.wait(st)
            wait = [t for t in st.tracks if st.half_done(t)]
            self.assertEqual(len(wait), len(st.left))
            self.assertTrue(all(st.tj(t)["part"] for t in wait))
            st.api_edit([wait[0].uid], {"genre": "Trance"})               # corrigé à la main : il peut partir
            st.api_apply()
            self.wait(st)
            self.assertEqual(sum(t.status == ST_DONE for t in st.tracks), 6 - len(wait) + 1)
            self.assertEqual(len(st.left), len(wait) - 1)
            st.close()
            st = self.studio()
            st.api_resume()
            self.wait(st)
        self.assertEqual((len(st.tracks), st.left), (6, {}))
        st.api_apply()
        self.wait(st)
        self.assertEqual((len(list(self.lib.rglob("*.wav"))), len(st.lib)), (6, 6))

    def test_another_list_keeps_the_first(self):
        st = self.analysed()
        st.api_edit([self.by(st, "FISHER").uid], {"genre": "Tech House"})
        first = st.work.id
        noise(self.dir / "autre" / "X - Y.wav", 40)
        st.api_analyze(folder=str(self.dir / "autre"))
        self.wait(st)
        self.assertEqual(len(st.tracks), 1)
        items = st.api_work_list()["items"]
        self.assertEqual([w["n"] for w in items], [1, 6])
        self.assertTrue(items[0]["now"])
        st.api_work_open(first)
        self.wait(st)
        self.assertEqual(len(st.tracks), 6)
        self.assertEqual(self.by(st, "FISHER").genre, "Tech House")
        self.assertEqual(st.s.source_dir, str(self.src))
        self.assertGreater(min(t.uid for t in st.tracks), 7)              # (les numéros 1 à 7 ont déjà servi)
        st.api_work_rename(first, "Set de samedi")
        self.assertEqual(st.api_work_list()["items"][0]["name"], "Set de samedi")
        st.api_clear()
        self.assertEqual((st.tracks, len(st.api_work_list()["items"])), ([], 2))
        st.close()
        st = self.studio()
        self.assertEqual(st.tracks, [])                                   # liste vidée : elle ne revient pas toute seule…
        st.api_work_open(first)                                           # … mais elle est toujours là
        self.assertEqual(len(st.tracks), 6)
        st.api_work_delete(first)
        self.assertEqual([len(st.tracks), len(st.api_work_list()["items"])], [0, 1])

    def test_same_folder_again_does_not_pile_up(self):
        st = self.analysed()
        for _ in range(2):
            st.api_analyze()
            self.wait(st)
        self.assertEqual(len(travail.works()), 1)

    def test_an_empty_folder_does_not_clear_the_list(self):
        st = self.analysed()
        (self.dir / "vide").mkdir()
        st.api_analyze(folder=str(self.dir / "vide"))
        self.wait(st)
        self.assertEqual(len(st.tracks), 6)

    def test_damaged_file(self):
        st = self.analysed()
        st.api_edit([self.by(st, "FISHER").uid], {"genre": "Tech House"})
        st.close()
        f = next(travail.folder().glob("*.db"))
        f.write_bytes(b"n'importe quoi" * 500)
        st = self.studio()
        self.assertEqual(self.by(st, "FISHER").genre, "Tech House")
        self.assertTrue(list(travail.folder().glob("*.abime")))           # (mis de côté, pas effacé)
        st.close()
        for x in travail.folder().glob("*.*"):
            x.write_bytes(b"\0" * 3000)
        st = self.studio()                                                # plus rien de lisible : le logiciel s'ouvre quand même
        self.assertEqual(st.tracks, [])
        st.api_work_list()

    def test_one_damaged_track(self):
        st = self.analysed()
        st.close()
        c = sqlite3.connect(next(travail.folder().glob("*.db")))
        c.execute("UPDATE morceaux SET v=? WHERE k=2", (b"abc",))
        c.commit()
        c.close()
        self.assertEqual(len(self.studio().tracks), 5)

    def test_full_disk_while_saving(self):
        st = self.analysed()
        with mock.patch.object(travail.Work, "save", side_effect=sqlite3.OperationalError("database or disk is full")):
            st.api_edit([self.by(st, "FISHER").uid], {"genre": "Tech House"})
            self.assertFalse(st.save_work())
        self.assertIn("disque est plein", self.said(st))
        self.assertTrue(st.save_work())                                   # la place est revenue : rien n'a été oublié
        self.assertEqual(self.by(self.studio(), "FISHER").genre, "Tech House")

    def test_too_many_works(self):
        for i in range(20):
            w = travail.Work(f"20260101-0000{i:02d}-abcd")
            w.save([Track(path=Path("/x.mp3"), uid=1)], counts={"n": 1, "ready": 0 if i % 2 else 1})
            w.close()
        travail.tidy()
        left = travail.works()
        self.assertEqual(len(left), travail.KEEP)
        self.assertEqual(sum(w["ready"] for w in left), 10)               # (les pas finis sont restés)


class TestFolders(Case):
    def test_folder_away_at_start(self):
        st = self.analysed()
        st.close()
        away = self.dir / "ailleurs"
        self.src.rename(away)
        st = self.studio()
        self.assertEqual(len(st.tracks), 6)
        self.assertEqual(st.work_json()["awayName"], "a trier")
        self.assertEqual(st.work_json()["absent"], 0)
        st.api_edit([self.by(st, "FISHER").uid], {"genre": "Tech House"})   # on peut continuer à vérifier
        with self.assertRaisesRegex(UserError, "n'est pas accessible"):
            st.api_apply()
        self.assertEqual(sum(t.status == ST_READY for t in st.tracks), 6)
        self.assertFalse(self.lib.exists())
        with self.assertRaises(UserError):
            st.api_relocate(str(self.dir / "cfg"))
        self.assertEqual(st.api_relocate(str(away))["n"], 6)               # « il est là maintenant »
        self.assertEqual((st.work_json()["away"], st.s.source_dir, st.source), ([], str(away), str(away)))
        st.api_apply()
        self.wait(st)
        self.assertEqual(sum(t.status == ST_DONE for t in st.tracks), 6)
        self.assertTrue(list(self.lib.rglob("*Losing It*")))

    def test_unplugged_then_back(self):
        st = self.analysed()
        self.src.rename(self.dir / "x")
        st.look()
        self.assertTrue(st.work_json()["away"])
        (self.dir / "x").rename(self.src)
        st.look()
        self.assertFalse(st.work_json()["away"])
        self.assertIn("est de retour", self.said(st))
        st.api_apply()
        self.wait(st)
        self.assertEqual(sum(t.status == ST_DONE for t in st.tracks), 6)

    def test_other_drive_letter(self):
        st = self.analysed()
        st.close()
        new = self.dir / "E" / "a trier"
        new.parent.mkdir()
        self.src.rename(new)
        with mock.patch.object(Studio, "_twin", lambda s, r, letters: str(new) if r == str(self.src) else ""):
            st = self.studio()
        self.assertEqual((st.s.source_dir, st.work_json()["away"]), (str(new), []))
        self.assertTrue(all(t.path.exists() for t in st.tracks))
        self.assertIn("changé de place", self.said(st))

    def test_files_changed_meanwhile(self):
        st = self.analysed()
        st.api_edit([self.by(st, "Prydz").uid], {"title": "Opus (Edit)"})
        st.close()
        (self.src / "house" / "FISHER - Losing It.wav").rename(self.src / "techno" / "losing it.wav")    # renommé
        (self.src / "house" / "Cloonee - Sun Goes Down.wav").unlink()                                       # effacé
        noise(self.src / "house" / "Amelie Lens - Follow.wav", 77, 5)                                       # remplacé
        noise(self.src / "techno" / "Eric Prydz - Opus.wav", 78, 5)                                         # remplacé, mais corrigé à la main
        noise(self.src / "techno" / "Nouveau - Son.wav", 79)                                                # nouveau
        st = self.studio()
        w = st.work_json()
        self.assertEqual((w["absent"], w["left"], w["fresh"]), (1, 1, 1))
        self.assertEqual(self.by(st, "FISHER").path.name, "losing it.wav")
        self.assertTrue(st.tj(self.by(st, "Cloonee"))["away"])
        self.assertEqual(self.by(st, "Prydz").title, "Opus (Edit)")
        st.api_resume()
        self.wait(st)
        st.api_fresh_add()
        self.wait(st)
        w = st.work_json()
        self.assertEqual((len(st.tracks), w["left"], w["fresh"]), (7, 0, 0))
        st.api_apply()                                                    # l'introuvable est passé, les autres sont rangés
        self.wait(st)
        self.assertEqual(sum(t.status == ST_DONE for t in st.tracks), 6)
        self.assertEqual(self.by(st, "Cloonee").status, ST_READY)
        st.api_absent_drop()
        self.assertEqual(len(st.tracks), 6)
        st.look(force=True)
        self.assertEqual(st.work_json()["fresh"], 0)                      # (ce qui est rangé n'est pas « nouveau »)

    def test_removed_from_the_list_is_not_new(self):
        st = self.analysed()
        st.api_remove([self.by(st, "FISHER").uid])
        st.close()
        st = self.studio()
        self.assertEqual((len(st.tracks), st.work_json()["fresh"]), (5, 0))


class TestLibraryAway(Case):
    def sorted_(self) -> Studio:
        st = self.analysed()
        st.api_apply()
        self.wait(st)
        self.assertEqual(len(st.lib), 6)
        return st

    def test_seen_without_its_disk(self):
        st = self.sorted_()
        st.close()
        self.lib.rename(self.dir / "debranchee")
        st = self.studio()
        self.assertEqual((len(st.lib), st.lib_away, st.work_json()["lib"]), (6, True, str(self.lib)))
        for f in (lambda: st.api_edit([st.lib[0].uid], {"genre": "Trance"}), lambda: st.api_mark([st.lib[0].uid], rating=5), lambda: st.api_duplicates(),
                  lambda: st.api_move_to([st.lib[0].uid], "Trance"), st._need_library):
            with self.assertRaisesRegex((UserError, Away), "n'est pas accessible"):
                f()
        self.assertNotEqual(st.lib[0].genre, "Trance")
        noise(self.src / "Nouveau - Son.wav", 79)
        st.api_analyze()
        self.wait(st)
        with self.assertRaisesRegex(UserError, "n'est pas accessible"):
            st.api_apply()
        self.assertFalse(self.lib.exists())                               # surtout pas une bibliothèque vide à la place
        (self.dir / "debranchee").rename(self.lib)
        st.look()
        self.assertEqual((len(st.lib), st.lib_away), (6, False))
        st.api_edit([st.lib[0].uid], {"genre": "Trance"})

    def test_library_moved(self):
        st = self.sorted_()
        st.close()
        self.lib.rename(self.dir / "Ma musique")
        st = self.studio()
        with self.assertRaisesRegex(UserError, "ne contient pas"):
            st.api_relocate(str(self.src), str(self.lib))
        uids = {t.uid for t in st.lib}
        st.api_relocate(str(self.dir / "Ma musique"), str(self.lib))
        self.assertEqual((len(st.lib), st.lib_away, st.s.dest_dir), (6, False, str(self.dir / "Ma musique")))
        self.assertEqual({t.uid for t in st.lib}, uids)
        self.assertTrue(all(t.path.exists() for t in st.tracks if t.status == ST_DONE))

    def test_corrected_after_sorting(self):
        """Un morceau rangé puis corrigé change de nom dans la bibliothèque : son original n'est pas « nouveau »."""
        st = self.sorted_()
        st.api_edit([next(t for t in st.lib if "FISHER" in t.artist).uid], {"title": "Autre titre"})
        st.api_edit([self.by(st, "Opus").uid], {"genre": "Trance"})
        st.look(force=True)
        self.assertEqual(st.work_json()["fresh"], 0)
        st.api_analyze(append=True)                                       # le même dossier déposé une deuxième fois
        self.wait(st)
        self.assertEqual((len(st.tracks), len(list(self.lib.rglob("*.wav")))), (6, 6))

    def test_vanishes_before_any_copy(self):
        st = self.sorted_()
        st.close()
        self.lib.rename(self.dir / "x")
        st._lib_copy(str(self.lib)).unlink()
        st = self.studio()
        noise(self.src / "Nouveau - Son.wav", 79)
        st.api_analyze()
        self.wait(st)
        self.assertEqual(st.work_json()["lib"], str(self.lib))
        with self.assertRaisesRegex((UserError, Away), "n'est pas accessible"):
            st.api_apply()
        self.assertFalse(self.lib.exists())

    def test_start_again_from_nothing(self):
        st = self.sorted_()
        st.close()
        shutil.rmtree(self.lib)
        st = self.studio()
        self.assertTrue(st.lib_away)
        st.api_library_new()
        self.assertEqual((st.lib, st.lib_away, self.lib.is_dir()), ([], False, True))

    def test_emptied_on_purpose(self):
        st = self.sorted_()
        st.close()
        shutil.rmtree(self.lib)
        self.lib.mkdir()
        self.assertEqual(self.studio().lib, [])

    def test_damaged_database(self):
        st = self.sorted_()
        st.close()
        (self.lib / ".musicsorter" / "library.db").write_bytes(b"xx" * 4000)
        st = self.studio()
        self.assertEqual(len(st.lib), 6)
        self.assertEqual(len(Library(self.lib).all()), 6)

    def test_undo_never_deletes_the_only_copy(self):
        st = self.sorted_()
        (self.src / "house" / "FISHER - Losing It.wav").unlink()
        st.api_undo()
        self.wait(st)
        self.assertEqual(len(list(self.lib.rglob("*.wav"))), 1)
        ready = [t for t in st.tracks if t.status == ST_READY]
        self.assertEqual(len(ready), 5)                                   # les autres sont de nouveau à ranger, corrections comprises
        self.assertTrue(all(files.inside(t.path, self.src) for t in ready))
        self.assertEqual(self.by(st, "FISHER").status, ST_DONE)           # (toujours rangé : il n'a pas bougé)
        st.api_apply()
        self.wait(st)
        self.assertEqual(len(list(self.lib.rglob("*.wav"))), 6)


class TestCut(Case):
    def test_disk_pulled_while_sorting(self):
        st, n, real = self.analysed(), [0], shutil.copy2

        def copy(a, b, **k):
            n[0] += 1
            if n[0] == 3:
                self.src.rename(self.dir / "x")
            return real(a, b, **k)
        with mock.patch.object(shutil, "copy2", copy):
            st.api_apply()
            self.wait(st)
        self.assertEqual((sum(t.status == ST_DONE for t in st.tracks), sum(t.status == ST_READY for t in st.tracks)), (2, 4))
        self.assertIn("Rangement arrêté", self.said(st))
        (self.dir / "x").rename(self.src)
        st.look(force=True)
        st.api_apply()
        self.wait(st)
        self.assertEqual(len(list(self.lib.rglob("*.wav"))), 6)

    def test_library_disk_pulled_while_sorting(self):
        st, n, real = self.analysed(), [0], shutil.copy2

        def copy(a, b, **k):
            n[0] += 1
            if n[0] == 3:
                self.lib.rename(self.dir / "x")
            return real(a, b, **k)
        with mock.patch.object(shutil, "copy2", copy):
            st.api_apply()
            self.wait(st)
        self.assertFalse(self.lib.exists())
        self.assertEqual(sum(t.status == ST_READY for t in st.tracks), 4)
        (self.dir / "x").rename(self.lib)
        st.look(force=True)
        st.api_apply()
        self.wait(st)
        self.assertEqual((len(list(self.lib.rglob("*.wav"))), len(st.lib)), (6, 6))

    def test_full_disk_while_sorting(self):
        st, n, real = self.analysed(), [0], shutil.copy2

        def copy(a, b, **k):
            n[0] += 1
            if n[0] == 4:
                Path(b).write_bytes(b"moitie")
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(a, b, **k)
        with mock.patch.object(shutil, "copy2", copy):
            st.api_apply()
            self.wait(st)
        self.assertIn("plein", self.said(st))
        self.assertEqual(len(list(self.lib.rglob("*.wav"))), 3)           # (aucun fichier à moitié écrit)
        with mock.patch.object(files, "free", return_value=1000), self.assertRaisesRegex(UserError, "Pas assez de place"):
            st.api_apply()
        st.api_apply()
        self.wait(st)
        self.assertEqual(len(list(self.lib.rglob("*.wav"))), 6)

    def test_disk_pulled_while_analysing(self):
        real, n = pipeline.Pipeline.listen, [0]

        def slow(p, t):
            n[0] += 1
            if n[0] == 3:
                self.src.rename(self.dir / "x")
                st.look()
            real(p, t)
        st = self.studio()
        st.s.workers = 1
        with mock.patch.object(pipeline.Pipeline, "listen", slow):
            st.api_analyze()
            self.wait(st)
            self.assertFalse([t for t in st.tracks if "décoder" in t.error])         # aucun faux « fichier abîmé »
            self.assertEqual(len(st.left), 4)
            (self.dir / "x").rename(self.src)
            st.look()                                                     # rebranché : il repart tout seul
            time.sleep(0.1)
            self.wait(st)
        self.assertEqual((len(st.tracks), st.left), (6, {}))
        self.assertTrue(all(t.quality_info for t in st.tracks))

    def killed(self, code: str) -> None:
        """Lance le logiciel dans un autre processus, et le tue net."""
        env = {**os.environ, "PYTHONPATH": f"{ROOT}{os.pathsep}{ROOT / 'tests'}"}
        p = subprocess.Popen([sys.executable, "-c", "import time, sys\nfrom app.studio import Studio\nfrom core import pipeline, files\n"
                              "st = Studio(); st.wake(); st.load_library(); st.catch_up()\n" + code], env=env, stdout=subprocess.PIPE)
        try:
            p.stdout.readline()
        finally:
            p.kill()
            p.wait()
            p.stdout.close()

    def test_power_cut_while_analysing(self):
        self.killed("""
real, n = pipeline.Pipeline.listen, [0]
def slow(p, t):
    n[0] += 1
    if n[0] > 2:
        time.sleep(1.6)
        if n[0] > 3: print("ici", flush=True); time.sleep(60)
    real(p, t)
pipeline.Pipeline.listen = slow
st.s.workers = 1
st.api_analyze(); time.sleep(60)""")
        st = self.studio()
        done, left = len(st.tracks), len(st.left)
        self.assertEqual(done + left, 6)
        self.assertGreaterEqual(done, 2)
        st.api_resume()
        self.wait(st)
        self.assertEqual((len(st.tracks), st.left), (6, {}))

    def test_power_cut_while_sorting(self):
        self.analysed().close()
        self.killed("""
real, n = files.settle, [0]
def slow(a, b):
    n[0] += 1
    if n[0] == 5: print("ici", flush=True); time.sleep(60)
    real(a, b)
files.settle = slow
st.api_apply(); time.sleep(60)""")
        there = list(self.lib.rglob("*.wav"))
        self.assertEqual(len([x for x in there if not x.name.startswith(files.TEMP)]), 4)
        st = self.studio()
        self.assertEqual((sum(t.status == ST_DONE for t in st.tracks), sum(t.status == ST_READY for t in st.tracks), len(st.lib)), (4, 2, 4))
        self.assertIn("il en reste 2", self.said(st))
        st.api_apply()
        self.wait(st)
        self.assertEqual((len(list(self.lib.rglob("*.wav"))), len(st.lib)), (6, 6))          # rien en double, rien à moitié
        self.assertFalse([x for x in self.lib.rglob("*(2)*")])
        self.assertIsNone(pipeline.recover([]))

    def test_power_cut_just_after_sorting(self):
        """Tout est copié, mais la liste n'a pas eu le temps d'être enregistrée."""
        self.analysed().close()
        self.killed("""
st._saver = None
def never(full=False):
    if any(t.status == "Rangé" for t in st.tracks): print("ici", flush=True); time.sleep(60)
    return True
st.save_work = never
st.api_apply(); time.sleep(60)""")
        st = self.studio()
        self.assertEqual((sum(t.status == ST_DONE for t in st.tracks), len(st.lib)), (6, 6))
        self.assertEqual(len(list(self.lib.rglob("*.wav"))), 6)

    def test_power_cut_just_after_a_correction(self):
        st = self.analysed()
        st.api_apply()
        self.wait(st)
        st.close()
        self.killed("""
st.save_work = lambda full=False: (print("ici", flush=True), time.sleep(60))
st.api_edit([next(t for t in st.tracks if "FISHER" in t.artist).uid], {"title": "Autre titre"}); time.sleep(60)""")
        st = self.studio()
        t = self.by(st, "FISHER")
        self.assertTrue(t.path.exists(), t.path)
        self.assertEqual(sorted(x.path for x in st.lib), sorted(x.path for x in st.tracks))

    def test_move_to_another_disk(self):
        """« Déplacer » vers un autre disque : l'original ne part qu'une fois la copie en place."""
        st = self.analysed()
        st.api_settings_set({"mode": "move"})
        with mock.patch.object(files, "same_drive", return_value=False):
            st.api_apply()
            self.wait(st)
        self.assertEqual((len(list(self.src.rglob("*.wav"))), len(list(self.lib.rglob("*.wav")))), (0, 6))
        self.assertFalse((self.src / "house").exists())
        st.api_undo()
        self.wait(st)
        self.assertEqual((len(list(self.src.rglob("*.wav"))), len(list(self.lib.rglob("*.wav")))), (6, 0))

    def test_short_copy_is_refused(self):
        a = noise(self.dir / "a.wav", 1)
        with mock.patch.object(shutil, "copy2", lambda x, y: Path(y).write_bytes(b"xx")), self.assertRaisesRegex(OSError, "incomplète"):
            files.copy_aside(a, self.dir / "b.wav")
        self.assertEqual([x.name for x in self.dir.iterdir() if x.is_file()], ["a.wav"])


class TestPaths(unittest.TestCase):
    def test_inside_and_same(self):
        d = Path(tempfile.mkdtemp())
        (d / "vrai" / "sous").mkdir(parents=True)
        (d / "vrai" / "sous" / "a.wav").write_bytes(b"1")
        files._real.clear()
        self.assertTrue(files.inside(d / "vrai" / "sous" / "a.wav", d / "vrai"))
        try:
            os.symlink(d / "vrai", d / "lien", target_is_directory=True)
            linked = os.path.realpath(d / "lien") == os.path.realpath(d / "vrai")
        except OSError:                                                   # (Windows ne le permet pas à tout le monde)
            linked = False
        if linked:
            self.assertTrue(files.inside(d / "lien" / "sous" / "a.wav", d / "vrai"))
            self.assertTrue(files.same(d / "lien" / "sous" / "a.wav", d / "vrai" / "sous" / "a.wav"))
        self.assertFalse(files.inside(d / "vrai2" / "a.wav", d / "vrai"))
        self.assertFalse(files.inside(d / "vrai" / ".." / "x" / "a.wav", d / "vrai"))
        self.assertFalse(files.same(d / "vrai" / "sous" / "a.wav", d / "vrai" / "a.wav"))
        self.assertEqual(files.moved("/a/b", "/c", "/a/b/d/e.mp3"), os.path.join("/c", "d/e.mp3"))
        self.assertEqual(files.moved("/a/b", "/c", "/a/bc/e.mp3"), "/a/bc/e.mp3")

    def test_library_rows_follow_the_file(self):
        d = Path(tempfile.mkdtemp())
        lib = Library(d)
        t = Track(path=d / "a.mp3", title="A", artist="B")
        lib.upsert(t, t.path)
        for i in range(30):                                               # (jamais une ancienne lecture, même à la même milliseconde)
            Library(d).update(t.path, year=str(1990 + i))
            self.assertEqual(lib.all()[0]["year"], str(1990 + i))
        with self.assertRaises(Away):
            Library(d / "absent")
        self.assertFalse((d / "absent").exists())


if __name__ == "__main__":
    unittest.main(verbosity=1)
