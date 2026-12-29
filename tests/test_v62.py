"""Tests 6.2 : doutes à part, dossiers choisis à la main, versions, bords, voix, ambiance."""
import json
import sqlite3
import sys
import time
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import ambiance, bords, marks, mixer, oreille, regles, smart, versions, voix      # noqa: E402
from core.config import DOUBTS_DIR, META_DIR, Settings                    # noqa: E402
from core.genres import GenreMapper                                       # noqa: E402
from core.library import Library                                          # noqa: E402
from core.pipeline import Pipeline, doubt_of, shaky                       # noqa: E402
from test_v6 import Temp, song                                            # noqa: E402
from test_v61 import rule, track                                          # noqa: E402


class TestDoubts(Temp):
    def setUp(self):
        super().setUp()
        self.s, self.m = Settings(), GenreMapper()

    def test_why_a_style_is_not_sure(self):
        def why(**k):
            return shaky(track(title="A", artist="B", **k), self.s, self.m)
        self.assertEqual(why(genre="Trance", bpm=138, _style_score=6.0), "")
        self.assertIn("tempo inhabituel", why(genre="Trance", bpm=95, _style_score=6.0))
        self.assertEqual(why(genre="Trance", bpm=138, _style_score=3.0, _rival=("Big Room", 2.6)), "Trance ou Big Room ?")
        self.assertEqual(why(genre="Trance", bpm=138, _style_score=3.0, _rival=("Big Room", 2.6), _heard=[("Uplifting Trance", 0.5)]), "")
        self.assertIn("une seule source", why(genre="Trance", bpm=138, _style_score=1.0))

    def test_only_when_the_style_chooses_the_folder(self):
        t = track(title="A", artist="B", genre="Trance", bpm=138, _style_score=1.0)
        self.assertTrue(doubt_of(t, self.s, self.m))
        self.s.sort_by = "artist"
        self.assertFalse(doubt_of(t, self.s, self.m))
        self.s.sort_by, self.s.doubts_apart = "style", False
        self.assertFalse(doubt_of(t, self.s, self.m))

    def test_apart_then_confirmed(self):
        self.s.dest_dir = str(self.dir / "Musique")
        p = Pipeline(self.s, log=lambda *_: None)
        t = self.track("in/a.wav", title="A", artist="B", genre="Trance", bpm=138)
        t._style_score = 1.0
        p.plan([t])
        self.assertEqual(Path(t.dest).parent.name, DOUBTS_DIR)
        t.edited = t._style_locked = True                                  # « C'est bon »
        p.plan([t])
        self.assertEqual(Path(t.dest).parent.name, "Trance")
        t.folder = "Soirées/Mariage"                                       # glissé dans un autre dossier
        p.plan([t])
        self.assertEqual(Path(t.dest).relative_to(self.s.dest_dir).parts[:2], ("Soirées", "Mariage"))


class TestStudio(Temp):
    """Le même parcours que dans l'application, sans fenêtre ni internet."""
    def setUp(self):
        super().setUp()
        from app.studio import Studio
        s = Settings()
        s.source_dir, s.dest_dir, s.online_lookup = str(self.dir / "in"), str(self.dir / "Musique"), False
        s.save()
        from mutagen.wave import WAVE
        from mutagen.id3 import TCON, TIT2, TPE1
        for i, (a, b, g) in enumerate((("Ana", "Un", "Trance"), ("Bob", "Deux", "Techno"), ("Cam", "Trois", "House"))):
            p = self.file(f"in/{i}.wav", song(bpm=126 + 6 * i, secs=24, seed=i + 1))
            w = WAVE(str(p))
            w.add_tags()
            for f in (TPE1(3, [a]), TIT2(3, [b]), TCON(3, [g])):
                w.tags.add(f)
            w.save()
        self.st = Studio()
        self.st.api_analyze()
        self.wait()

    def tearDown(self):
        self.st.close()
        super().tearDown()

    def wait(self):
        t0 = time.time()
        time.sleep(0.15)
        while (self.st.jobs or self.st._paused) and time.time() - t0 < 60:
            time.sleep(0.05)
        time.sleep(0.15)
        while self.st.jobs and time.time() - t0 < 60:
            time.sleep(0.05)

    def by(self, title, lib=False):
        return next(t for t in (self.st.lib if lib else self.st.tracks) if t.title == title)

    def test_dropped_in_another_folder(self):
        t = self.by("Un")
        self.st.api_move_to([t.uid], "Techno")                             # un style : il suit, et il est retenu
        self.assertEqual((t.genre, Path(t.dest).parent.name), ("Techno", "Techno"))
        self.st.api_move_to([t.uid], "Soirées/Mariage")                    # un dossier à toi
        self.assertEqual(Path(t.dest).relative_to(self.st.s.dest_dir).parts[:2], ("Soirées", "Mariage"))
        self.st.api_edit([t.uid], {"genre": "House"})                      # nouveau style : le dossier suit de nouveau
        self.assertEqual(Path(t.dest).parent.name, "House")

    def test_voice_and_mood_reach_the_library(self):
        self.assertTrue(all(voix.heard(t.voice) and t.mood for t in self.st.tracks))
        self.st.api_confirm([t.uid for t in self.st.tracks])
        self.st.api_apply()
        self.wait()
        self.assertEqual(len(self.st.lib), 3)
        self.assertTrue(all(voix.heard(t.voice) and t.mood for t in self.st.lib))
        t = self.by("Deux", True)
        other = next(m for m in ambiance.MOODS if m != t.mood)
        self.st.api_mood([t.uid], other)
        row = Library(Path(self.st.s.dest_dir)).row(t.path)
        self.assertEqual((t.mood, row["mood"]), (other, other))
        self.st.api_playlist_save({"name": "Humeur", "rules": [{"f": "mood", "op": "in", "v": [other]}]})
        self.assertIn(t.uid, self.st._playlists()[0]["uids"])
        self.st.load_library()                                             # relu depuis la base : toujours ton choix
        self.assertEqual(self.by("Deux", True).mood, other)

    def test_sorting_waits_for_no_one(self):
        """Ranger pendant que les voix sont cherchées : l'écoute s'arrête, puis reprend."""
        for t in self.st.tracks:
            t.voice = ""
        import core.memo as memo
        memo._db().execute("DELETE FROM memo")
        self.st._listen(list(self.st.tracks))
        self.st.api_confirm([t.uid for t in self.st.tracks])
        self.st.api_apply()
        self.wait()
        self.assertEqual((len(self.st.lib), self.st.api_voices()["left"]), (3, 0))


class TestVersions(Temp):
    def test_same_song(self):
        k = versions.song_key("Avicii", "Levels")
        for x in ("Levels (Extended Mix)", "Levels (Skrillex Remix)", "Levels - Radio Edit"):
            self.assertEqual(versions.song_key("Avicii", x), k)
        self.assertNotEqual(versions.song_key("Avicii", "Wake Me Up"), k)
        self.assertNotEqual(versions.song_key("Tiësto", "Levels"), k)

    def test_your_favourite_first(self):
        a, b, c = (track(f"{i}.mp3", artist="Avicii", title=x, duration=d) for i, (x, d) in enumerate((("Levels", 200), ("Levels (Extended Mix)", 340), ("Levels (Skrillex Remix)", 280))))
        g = versions.families([a, b, c])[0]
        self.assertEqual(g["tracks"], [b, a, c])                           # l'Extended d'abord, par défaut
        self.assertEqual(versions.families([a, b, c], first="Original")[0]["tracks"][0], a)
        store = marks.get()
        store.prefer("Avicii", c.title)
        g = versions.families([a, b, c], lambda t: store.preferred(t.artist, t.title))[0]
        self.assertEqual((g["tracks"][0], g["chosen"]), (c, True))
        self.assertFalse(store.has("Avicii", c.title))                     # (ça ne compte pas comme une note)
        self.assertEqual(versions.families([a, track("9.mp3", artist="Avicii", title="Levels", duration=201)]), [])      # simple doublon
        rows = [{"artist": t.artist, "title": t.title, "version": versions.of_track(t)} for t in (a, b, c)]
        self.assertEqual([r["title"] for r in smart.one_version(rows)], [c.title])


class TestEdges(unittest.TestCase):
    def test_cut_or_not(self):
        sr = 22050
        y = song(bpm=128, secs=60, sr=sr, seed=4)[:, 0]
        fade = y * np.minimum(1, np.linspace(6, 0, len(y)))
        whole, cut = bords.measure(fade, sr), bords.measure(y[:int(41.3 * sr)], sr)
        self.assertEqual(bords.flaws(whole, 60), [])
        self.assertEqual(bords.flaws(cut, 41.3)[0][0], "coupe")
        self.assertEqual(bords.flaws({**cut, "normal": True}, 41.3), [])                     # « c'est normal »
        self.assertEqual(bords.flaws({**cut, "officiel": 42}, 41.3), [])                     # même durée en ligne : entier
        self.assertIn("il manque", bords.flaws({**cut, "officiel": 200}, 41.3)[0][1])

    def test_shorter_than_announced(self):
        """Téléchargement interrompu : l'en-tête annonce encore la durée complète."""
        q = {"net": -30.0, "debut": 0.0, "fin": 0.0, "son": 248.7}
        self.assertEqual(bords.flaws(q, 430.4), [["coupe", "s'arrête net à 4:08, il manque 3:01", 181.7]])
        self.assertEqual(bords.flaws({**q, "son": 429.9}, 430.4), [])

    def test_silence(self):
        sr = 22050
        y = song(bpm=128, secs=30, sr=sr, seed=5)[:, 0] * np.linspace(1, 0.01, 30 * sr).astype(np.float32)
        q = bords.measure(np.concatenate([np.zeros(3 * sr, np.float32), y, np.zeros(8 * sr, np.float32)]), sr)
        self.assertEqual([x[0] for x in bords.flaws(q, 41)], ["debut", "fin"])
        self.assertAlmostEqual(q["debut"], 3.3, delta=0.4)

    def test_dj_edits_end_on_a_phrase(self):
        beat = 60 / 128
        cues = [{"kind": "grid", "name": "Grille", "pos": 0.0, "bpm": 128.0, "beat": 1}]
        self.assertTrue(bords.on_phrase(64 * beat, cues))
        self.assertFalse(bords.on_phrase(64 * beat + 0.7, cues))
        self.assertFalse(bords.on_phrase(30, []))


@unittest.skipUnless(voix.available(), "modèle absent")
class TestVoice(Temp):
    def test_text_and_kinds(self):
        S = [[12.3, 45.1], [60.0, 72.5]]
        self.assertEqual(voix.unpack(voix.pack(S)), S)
        self.assertEqual((voix.unpack(voix.pack([])), voix.unpack(""), voix.unpack("-"), voix.unpack("0:1-2"), voix.unpack("1:abc")), ([], None, None, None, None))
        self.assertEqual((voix.heard("1:"), voix.heard("-"), voix.heard(""), voix.heard(None)), (True, True, False, False))
        self.assertEqual([voix.kind(x, 100) for x in (None, [], [[0, 20]], [[0, 50]])], ["", "Instrumental", "Un peu de voix", "Chanté"])
        self.assertEqual((voix.kind(None, 0, "Acapella"), voix.kind([[0, 90]], 100, "Instrumental")), ("Chanté", "Instrumental"))
        self.assertAlmostEqual(voix.overlap([[0, 10], [20, 30]], [[5, 25]]), 10)

    def test_hesitations_are_smoothed(self):
        x = np.full(400, -3.0, np.float32)
        x[100:200] = 3                                                     # 25,6 s de voix
        x[140:142] = -2                                                    # une respiration
        x[300] = 4                                                         # un bruit bref
        S = voix.passages(x)
        self.assertEqual(len(S), 1)
        self.assertAlmostEqual(S[0][0], 25.6, delta=0.3)
        self.assertAlmostEqual(S[0][1], 51.2, delta=0.3)

    def test_no_voice_in_a_beat_or_in_silence(self):
        self.assertEqual(voix.kind(voix.listen(song(bpm=128, secs=40, sr=22050, seed=2)[:, 0], 22050), 40), "Instrumental")
        self.assertEqual(voix.listen(np.zeros(22050 * 20, np.float32), 22050), [])
        self.assertIsNone(voix.listen(song(secs=20, sr=22050)[:, 0], 22050, lambda: True))

    def test_never_listened_twice(self):
        p = Pipeline(Settings(), log=lambda *_: None)
        f = self.file("a.wav", song(secs=20))
        a, b = track(f, duration=20), track(f, duration=20)
        self.assertTrue(p.give_voice(a) and voix.heard(a.voice) and a.ear)
        calls, real = [], voix.listen
        voix.listen = lambda *x, **k: calls.append(1) or real(*x, **k)
        try:
            self.assertTrue(p.give_voice(b))
        finally:
            voix.listen = real
        self.assertEqual((b.voice, calls), (a.voice, []))
        f = self.dir / "casse.wav"
        f.write_bytes(b"pas du son" * 400)
        bad = track(f, duration=20)
        p.give_voice(bad)
        self.assertEqual(bad.voice, "-")                                   # illisible : pas la peine d'insister
        gone = track(self.dir / "absent.wav", duration=20)
        self.assertFalse(p.give_voice(gone))
        self.assertEqual(gone.voice, "")                                   # déplacé entre-temps : ce n'est pas une panne


class TestApart(unittest.TestCase):
    """Deux voix ne se superposent pas pendant une transition."""
    def deck(self, voice, **k):
        return mixer.Deck(path=Path("x"), duration=240, period=60 / 128, first=0, last=127, voice=voice,
                          cues=[("intro", 0), ("break", 32), ("drop", 48), ("outro", 112)], **k)

    def test_moved_when_it_helps(self):
        bar = 240 / 128
        a, b = self.deck([[40 * bar, 120 * bar]]), self.deck([[20 * bar, 60 * bar]])
        old, new = (mixer.Mix([a, b], bars=16, play_bars=64, apart=x).trans[0] for x in (False, True))
        self.assertGreater(old.voices, 5)
        self.assertLess(new.voices, 1.5)
        self.assertIn("deux voix", new.note)

    def test_left_alone_otherwise(self):
        bar = 240 / 128
        for va, vb in ((None, [[0, 200]]), ([], [[0, 200]]), ([[0, 100 * bar]], [[60 * bar, 90 * bar]])):
            a, b = self.deck(va), self.deck(vb)
            x, y = (mixer.Mix([a, b], bars=16, apart=q) for q in (False, True))
            self.assertEqual((x.trans[0].start, x.clips[1].in_bar, x.trans[0].bars), (y.trans[0].start, y.clips[1].in_bar, y.trans[0].bars))
        a, b = self.deck([[0, 240]]), self.deck([[0, 240]])                 # réglée à la main : on n'y touche pas
        self.assertEqual(mixer.Mix([a, b], bars=16, edits={0: {"out": 80}}).clips[0].out_bar, 80)

    def test_shown_in_the_mix(self):
        bar = 240 / 128
        d = mixer.Mix([self.deck([[4 * bar, 8 * bar]]), self.deck([])], bars=16).describe()
        self.assertAlmostEqual(d["clips"][0]["voice"][0][0], 4 * bar, delta=0.05)
        self.assertEqual((d["clips"][1]["voice"], d["transitions"][0]["voices"]), ([], 0.0))
        json.dumps(d)


class TestMood(Temp):
    def setUp(self):
        super().setUp()
        self.m = GenreMapper()

    def test_what_a_style_feels_like(self):
        b = ambiance.Mood(self.m)
        for style, bpm, mood in (("Ambient", 80, "Planant"), ("Rawstyle", 155, "Agressif"), ("Hard Techno", 150, "Agressif"), ("Techno", 130, "Sombre"),
                                 ("Eurodance", 135, "Joyeux"), ("Uplifting Trance", 138, "Planant"), ("Salsa", 100, "Joyeux"), ("Drill FR", 142, "Sombre")):
            got = b.guess(track(genre=style, bpm=bpm))
            self.assertEqual(got[0][0], mood, style)
            self.assertAlmostEqual(sum(p for _m, p in got), 1, delta=0.01)
        self.assertEqual(b.guess(track(genre="Livres audio & Podcasts")), [])
        self.assertEqual(b.guess(track(genre="")), [])
        for st in self.m.canonical_names:                                  # aucun style ne fait planter
            b.guess(track(genre=st, bpm=120))

    @unittest.skipUnless(oreille.available(), "modèle absent")
    def test_your_choice_wins_and_teaches(self):
        def ear(seed, **k):
            return oreille.portrait(song(secs=30, sr=22050, seed=seed, **k)[:, 0], 22050, 4)
        L = [track(f"{i}.mp3", title=f"T{i}", artist="A", genre="Trance", bpm=138, ear=ear(1 + i % 2, bpm=138)) for i in range(4)]
        far = track("z.mp3", title="Z", artist="Z", genre="Ambient", bpm=80, ear=oreille.portrait(np.random.default_rng(0).normal(0, .05, 22050 * 30).astype(np.float32), 22050, 4))
        ambiance.fill([*L, far], self.m)
        was, was_far = L[0].mood, dict(far._moods)
        want = "Sombre" if was != "Sombre" else "Agressif"
        before = dict(L[2]._moods)[want]
        marks.get().set_mood("A", "T0", want)
        ambiance.fill([*L, far], self.m)
        self.assertEqual((L[0].mood, L[0]._mood_mine), (want, True))
        self.assertGreater(dict(L[2]._moods)[want], before + 0.15)         # sonne pareil : il suit
        self.assertLess(abs(dict(far._moods)[want] - was_far[want]), 0.1)   # rien à voir : il ne bouge pas
        marks.get().set_mood("A", "T0", "")
        ambiance.fill([*L, far], self.m)
        self.assertEqual((L[0].mood, L[0]._mood_mine), (was, False))

    def test_rules_playlists_and_folders(self):
        t = track("a.mp3", title="A", artist="B", genre="Techno", mood="Sombre", voice="1:", duration=200)
        regles.apply(t, [rule("folder", "Nuit", ("mood", "in", ["Sombre"]), ("voice", "in", ["Instrumental"]))])
        self.assertEqual(t._ruled["folder"], "Nuit")
        r = {"title": "A", "artist": "B", "mood": "Sombre", "voice": "1:0-150", "duration": 200}
        self.assertTrue(smart.match_rule({"f": "voice", "op": "in", "v": ["Chanté"]}, r))
        self.assertFalse(smart.match_rule({"f": "mood", "op": "not", "v": ["Sombre"]}, r))
        from core.config import build_template
        from core.organizer import render
        self.assertEqual(render(build_template("style", "mood"), t).as_posix(), "Techno/Sombre/B - A.mp3")
        t.mood = ""
        self.assertEqual(render(build_template("style", "mood"), t).as_posix(), "Techno/B - A.mp3")

    def test_comment(self):
        from core.rekordbox import make_comment
        t = track(key="Am", energy=7, mood="Planant", comment="à garder")
        t.comment = make_comment(t, "camelot_energy_mood")
        self.assertEqual(t.comment, "8A - Energy 7 - Planant | à garder")
        t.mood = "Sombre"
        self.assertEqual(make_comment(t, "camelot_energy_mood"), "8A - Energy 7 - Sombre | à garder")       # remplacé, pas empilé


class TestSameStart(Temp):
    def test_a_cut_copy_has_its_own_analysis(self):
        """Le même morceau, téléchargé deux fois dont une à moitié : chacun son analyse."""
        import subprocess
        from core import analysis, memo
        y = song(secs=60)
        whole = self.file("entier.wav", y)
        L = [whole]
        ff = analysis._ffmpeg()
        for ext in ("mp3", "m4a", "flac") if ff else ():
            f = self.dir / f"entier.{ext}"
            if subprocess.run([ff, "-v", "error", "-y", "-i", str(whole), str(f)]).returncode == 0:
                L.append(f)
        for f in L:
            k = memo.audio_key(f)
            cut = self.dir / ("coupe" + f.suffix)
            cut.write_bytes(f.read_bytes()[:int(f.stat().st_size * 0.6)])
            self.assertTrue(k)
            if f.suffix != ".m4a":                                         # (sa fin contient sa table : illisible, donc jamais confondu)
                self.assertNotEqual(memo.audio_key(cut), k, f.suffix)
            self.assertEqual(memo.audio_key(self.copy(f, "copie" + f.suffix)), k)
            import mutagen
            from mutagen.id3 import APIC, TIT2
            c = self.copy(f, "tags" + f.suffix)
            m = mutagen.File(str(c))                                       # une grosse pochette ne change rien
            if f.suffix in (".wav", ".mp3"):
                if m.tags is None:
                    m.add_tags()
                m.tags.add(APIC(3, "image/jpeg", 3, "", b"\xff\xd8" + bytes(900_000)))
                m.tags.add(TIT2(3, ["Autre titre"]))
            elif f.suffix == ".flac":
                pic = mutagen.flac.Picture()
                pic.data = bytes(900_000)
                m.add_picture(pic)
            else:
                m["covr"] = [mutagen.mp4.MP4Cover(bytes(900_000))]
            m.save()
            self.assertEqual(memo.audio_key(c), k, f.suffix)

    def test_old_analysis_of_a_cut_file(self):
        """Téléchargé à moitié avant la 6.2, puis en entier : le fichier entier est réécouté."""
        from core import memo
        f = self.file("a.wav", song(secs=30))
        k = memo.audio_key(f)
        memo.put(k, quality={"verdict": "abîmée", "problemes": ["coupé : il manque 3 min 02"]})
        memo._db().execute("DELETE FROM tailles")
        memo._KEYS.clear()
        k2 = memo.audio_key(f)
        self.assertNotEqual(k2, k)
        self.assertEqual(memo.get(k2), {})
        memo._KEYS.clear()
        self.assertEqual(memo.audio_key(f), k2)                            # et la clé ne change plus

    def copy(self, f, name):
        out = self.dir / name
        out.write_bytes(f.read_bytes())
        return out


class TestUpgrade(Temp):
    def test_library_from_an_older_version(self):
        root = self.dir / "Musique"
        root.mkdir(parents=True, exist_ok=True)
        lib = Library(root)
        f = self.file("Musique/Techno/a.wav")
        lib.upsert(track(f, title="A", artist="B", genre="Techno", bpm=130, duration=200), f)
        db = root / META_DIR / "library.db"
        with sqlite3.connect(db) as c:
            for col in ("voice", "mood", "doubt", "folder"):
                c.execute(f"ALTER TABLE tracks DROP COLUMN {col}")
        t = Library(root).tracks()[0]
        self.assertEqual((t.voice, t.mood, t.doubt, t.folder, t.title), ("", "", "", "", "A"))
        out = self.dir / "x.csv"
        self.assertEqual(Library(root).export_csv(out), 1)
        self.assertIn("Ambiance", out.read_text(encoding="utf-8-sig").splitlines()[0])


if __name__ == "__main__":
    unittest.main()
