"""Tests des nouveautés v5 : outils DJ, repères, corrections retenues, doublons de la bibliothèque."""
import json
import os
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import djtools, learn, rekordbox, structure                    # noqa: E402
from core.config import Settings                                         # noqa: E402
from core.genres import GenreMapper                                      # noqa: E402
from core.library import Library, duplicate_groups, isolate_duplicates, undo_last  # noqa: E402
from core.model import Track                                             # noqa: E402
from core.pipeline import resolve_style                                  # noqa: E402


def T(title, key, bpm, energy=5, artist="A", genre="Tech House", dur=360):
    return Track(path=Path(f"/x/{artist}-{title}.mp3"), title=title, artist=artist, key=key, bpm=bpm,
                 energy=energy, genre=genre, duration=dur)


class TestHarmonic(unittest.TestCase):
    def test_camelot_relations(self):
        self.assertEqual(djtools.harmonic("8A", "8A")[0], 1.0)
        self.assertEqual(djtools.harmonic("8A", "9A")[1], "+1")
        self.assertEqual(djtools.harmonic("8A", "7A")[1], "−1")
        self.assertEqual(djtools.harmonic("12A", "1A")[1], "+1")             # la roue tourne
        self.assertTrue(djtools.harmonic("8A", "8B")[1].startswith("relative"))
        self.assertEqual(djtools.harmonic("8A", "2A")[0], 0.0)
        self.assertIn("+7", djtools.harmonic("8A", "3A")[1])                 # demi-ton au-dessus
        self.assertEqual(djtools.harmonic("", "8A")[0], 0.0)

    def test_tempo(self):
        self.assertGreater(djtools.tempo_match(128, 126)[0], 0.5)
        self.assertIn("×2", djtools.tempo_match(128, 64)[1])
        self.assertEqual(djtools.tempo_match(128, 140)[0], 0.0)

    def test_compatible(self):
        target = T("cible", "Am", 126)                  # 8A
        pool = [target, T("voisin", "Em", 127), T("loin", "F#m", 126), T("relatif", "C", 125),
                T("trop rapide", "Am", 140), T("pareil", "Am", 126, artist="B")]
        names = [r["track"].title for r in djtools.compatible(target, pool)]
        self.assertEqual(names[0], "pareil")
        self.assertIn("voisin", names)
        self.assertIn("relatif", names)
        self.assertNotIn("loin", names)
        self.assertNotIn("trop rapide", names)
        self.assertNotIn("cible", names)

    def test_build_set(self):
        rng = np.random.default_rng(3)
        keys_ = ["Am", "Em", "Bm", "F#m", "Dm", "Gm", "C", "G", "D", "F"]
        pool = [T(f"t{i}", keys_[i % len(keys_)], float(rng.integers(122, 130)), int(rng.integers(3, 10)),
                  artist=f"A{i % 7}") for i in range(60)]
        chain = djtools.build_set(pool, minutes=60, curve="montée")
        self.assertGreaterEqual(len(chain), 10)
        free = sum(1 for c in chain[1:] if c["free"])
        self.assertLessEqual(free, 2)                                       # presque tout s'enchaîne
        e = [c["track"].energy for c in chain]
        half = len(e) // 2
        self.assertLess(np.mean(e[:half]), np.mean(e[half:]))              # l'énergie monte
        self.assertEqual(len({id(c["track"]) for c in chain}), len(chain))  # pas de doublon

    def test_stats(self):
        st = djtools.stats([T("a", "Am", 126, 5), T("b", "C", 128, 7, genre="Techno")])
        self.assertEqual(st["count"], 2)
        self.assertEqual(dict(st["styles"]), {"Tech House": 1, "Techno": 1})
        self.assertEqual(st["camelot"], {"8A": 1, "8B": 1})


class TestCues(unittest.TestCase):
    def test_marks(self):
        m = structure.rekordbox_marks([{"name": "Drop", "pos": 61.2}, {"name": "Intro", "pos": 0.1}])
        mem = [x for x in m if x["Num"] == "-1"]
        hot = [x for x in m if x["Num"] != "-1"]
        self.assertEqual([x["Name"] for x in mem], ["Intro", "Drop"])
        self.assertEqual([x["Num"] for x in hot], ["0", "1"])
        self.assertEqual(hot[1]["Start"], "61.200")

    def test_detect_simple_track(self):
        sr, bpm = structure.SR, 125.0
        beat = 60 / bpm
        bars = [("k", 16), ("kb", 32), ("p", 16), ("kb", 32), ("k", 16)]
        n = int((sum(b for _, b in bars) * 4 * beat + 2) * sr)
        y = np.zeros(n, np.float32)
        tk = np.arange(int(0.3 * sr)) / sr
        kick = (np.sin(2 * np.pi * np.cumsum(50 + 80 * np.exp(-tk * 30)) / sr) * np.exp(-tk * 9)).astype(np.float32)
        bar = 0
        starts = []
        for kind, nb in bars:
            starts.append(bar * 4 * beat)
            for b in range(bar, bar + nb):
                for q in range(4):
                    i = int((b * 4 + q) * beat * sr)
                    if "k" in kind:
                        y[i:i + len(kick)] += kick[:n - i]
                    if "b" in kind:
                        j = int(((b * 4 + q) + 0.5) * beat * sr)
                        m = int(beat / 2 * sr)
                        y[j:j + m] += 0.4 * np.sign(np.sin(2 * np.pi * 55 * np.arange(m) / sr))[:n - j]
                if "p" in kind:
                    i, m = int(b * 4 * beat * sr), int(4 * beat * sr)
                    y[i:i + m] += 0.05 * np.sin(2 * np.pi * 440 * np.arange(m) / sr)
            bar += nb
        found = structure.detect(y, bpm + 0.3)
        cues = {c["name"]: c["pos"] for c in found}
        drops = [c["pos"] for c in found if c.get("kind") == "drop"]
        for name, idx in (("Intro", 0), ("Break", 2), ("Outro", 4)):
            self.assertAlmostEqual(cues[name], starts[idx], delta=beat / 4, msg=name)
        # la basse qui arrive après l'intro (house) puis le retour après le break
        self.assertEqual(len(drops), 2)
        self.assertAlmostEqual(drops[0], starts[1], delta=beat / 4)
        self.assertAlmostEqual(drops[1], starts[3], delta=beat / 4)
        grid = structure.grid_of(found)
        self.assertAlmostEqual(grid["bpm"], bpm, delta=0.05)
        self.assertEqual(grid["beat"], 1)


class TestLearn(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.old = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = str(self.dir)
        learn.forget_all()

    def tearDown(self):
        learn.forget_all()
        if self.old is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self.old
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_track_and_artist(self):
        s, mapper = Settings(), GenreMapper()
        t = T("Losing It", "", 0, artist="Zorvak", genre="")
        t.existing["genre"] = "Dance"
        resolve_style(t, s, mapper)
        self.assertNotEqual(t.genre, "Tech House")
        learn.remember("Zorvak", "Losing It (Extended Mix)", "Tech House")
        learn.remember("Zorvak", "You Little Beauty", "Tech House")
        t2 = T("Losing It", "", 0, artist="Zorvak", genre="")
        resolve_style(t2, s, mapper)
        self.assertEqual(t2.genre, "Tech House")
        self.assertIn("ta correction", t2.sources)
        t3 = T("Atmosphere", "", 0, artist="Zorvak", genre="")        # autre morceau, même artiste
        t3.existing["genre"] = "Dance"
        resolve_style(t3, s, mapper)
        self.assertEqual(t3.genre, "Tech House")
        self.assertEqual(len(learn.get()), 2)
        s.learn_corrections = False
        t4 = T("Losing It", "", 0, artist="Zorvak", genre="")
        resolve_style(t4, s, mapper)
        self.assertNotEqual(t4.genre, "Tech House")


class TestLibraryTools(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _add(self, lib, rel, title, bitrate, dur=300.0, lossless=False, cues=None):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"\0" * 100)
        t = Track(path=p, title=title, artist="Fisher", genre="Tech House", bitrate=bitrate,
                  duration=dur, lossless=lossless, key="Am", bpm=126)
        t.cues = cues or []
        lib.upsert(t, p)

    def test_duplicates_and_undo(self):
        lib = Library(self.root)
        self._add(lib, "Tech House/Fisher - Losing It.mp3", "Losing It", 128)
        self._add(lib, "Tech House/Fisher - Losing It (2).mp3", "Losing It", 320)
        self._add(lib, "House/Fisher - Losing It.flac", "Losing It", 900, lossless=True)
        self._add(lib, "Tech House/Fisher - Losing It (radio).mp3", "Losing It", 320, dur=180)   # autre durée
        self._add(lib, "Tech House/Fisher - Stop It.mp3", "Stop It", 320)
        groups = duplicate_groups(lib)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]), 3)
        self.assertTrue(groups[0][0]["path"].endswith(".flac"))            # la meilleure qualité d'abord
        moved = isolate_duplicates(self.root, [r["path"] for r in groups[0][1:]], log=lambda m: None)
        self.assertEqual(moved, 2)
        self.assertTrue((self.root / "_Doublons" / "Tech House" / "Fisher - Losing It.mp3").exists())
        self.assertEqual(duplicate_groups(lib), [])
        undo_last(self.root, log=lambda m: None)
        self.assertTrue((self.root / "Tech House" / "Fisher - Losing It.mp3").exists())
        self.assertEqual(len(duplicate_groups(lib)[0]), 3)

    def test_tracks_and_rekordbox_cues(self):
        lib = Library(self.root)
        self._add(lib, "Tech House/Fisher - Losing It.mp3", "Losing It", 320,
                  cues=[{"name": "Intro", "pos": 0.2}, {"name": "Drop", "pos": 61.5}])
        ts = lib.tracks()
        self.assertEqual(len(ts), 1)
        self.assertEqual(ts[0].cues[1]["name"], "Drop")
        self.assertEqual(ts[0].camelot, "8A")
        pl = self.root / "_Playlists"
        chain = [{"track": ts[0]}]
        djtools.save_m3u8(chain, pl / "Set - test.m3u8")
        out = self.root / "rekordbox.xml"
        rekordbox.export_xml(lib.all(), self.root, out)
        root = ET.parse(out).getroot()
        marks = root.findall(".//COLLECTION/TRACK/POSITION_MARK")
        self.assertEqual(len(marks), 4)                                     # 2 memory + 2 hot cues
        sets = [n for n in root.iter("NODE") if n.get("Name") == "Sets"]
        self.assertEqual(len(sets), 1)
        self.assertEqual(sets[0].find("NODE").get("Name"), "test")
        self.assertEqual(sets[0].find("NODE").get("Entries"), "1")
        json.dumps(ts[0].cues)


if __name__ == "__main__":
    unittest.main()


class TestMedia(unittest.TestCase):
    """Vidéos : détection, conversion en MP3, rangement après conversion."""

    @classmethod
    def setUpClass(cls):
        from core import media
        cls.media = media
        cls.exe = media.ffmpeg_exe()
        if not cls.exe:
            raise unittest.SkipTest("ffmpeg absent")
        import subprocess
        cls.dir = Path(tempfile.mkdtemp())
        cls.video = cls.dir / "Jebroer - Machinegeweer (Official Video).mp4"
        cls.audio_mp4 = cls.dir / "audio seul.mp4"
        subprocess.run([cls.exe, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10",
                        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100", "-t", "4",
                        "-c:v", "mpeg4", "-c:a", "aac", "-metadata", "title=Machinegeweer",
                        "-metadata", "artist=Jebroer", str(cls.video)], check=True)
        subprocess.run([cls.exe, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=44100",
                        "-t", "3", "-c:a", "aac", str(cls.audio_mp4)], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_detect(self):
        self.assertTrue(self.media.is_video(self.video))
        self.assertFalse(self.media.is_video(self.audio_mp4))          # un .mp4 « audio » reste de l'audio
        self.assertAlmostEqual(self.media.probe(self.video)["duration"], 4.0, delta=0.3)

    def test_convert(self):
        seen = []
        out = self.media.convert_to_mp3(self.video, bitrate=192, progress=seen.append)
        self.assertEqual(out.suffix, ".mp3")
        self.assertTrue(out.exists())
        self.assertEqual(seen[-1], 1.0)
        from core import tags
        t = tags.read_track(out)
        self.assertEqual((t.artist, t.title), ("Jebroer", "Machinegeweer"))   # infos recopiées
        self.assertAlmostEqual(t.duration, 4.0, delta=0.3)
        out2 = self.media.convert_to_mp3(self.video)                       # jamais d'écrasement
        self.assertNotEqual(out, out2)
        self.assertTrue(out2.name.endswith("(2).mp3"))

    def test_pipeline_marks_video(self):
        from core.pipeline import Pipeline
        from core.model import ST_VIDEO
        s = Settings()
        s.source_dir, s.dest_dir = str(self.dir), str(self.dir / "lib")
        s.online_lookup = False
        s.audio_analysis = False
        p = Pipeline(s, log=lambda m: None)
        self.assertIn(self.video, p.scan())
        t = p.process_one(self.video)
        self.assertTrue(t.is_video)
        self.assertEqual(t.status, ST_VIDEO)
        self.assertEqual(t.artist, "Jebroer")
        plan = p.plan([t]) if hasattr(p, "plan") else None
        self.assertFalse(t.dest)                                            # pas rangé tant que non converti
        s.convert_videos = True
        sub = self.dir / "auto"
        sub.mkdir(exist_ok=True)
        v2 = sub / self.video.name
        shutil.copy(self.video, v2)
        t2 = Pipeline(s, log=lambda m: None).process_one(v2)
        self.assertFalse(t2.is_video)
        self.assertEqual(t2.path.suffix, ".mp3")
        t3 = Pipeline(s, log=lambda m: None).process_one(v2)            # déjà convertie : pas de 2e MP3
        self.assertTrue(t3.is_video and t3.excluded)
        self.assertEqual(len(list(sub.glob("*.mp3"))), 1)
        del plan


class TestBpmOctave(unittest.TestCase):
    def test_fix(self):
        from core.pipeline import fix_bpm_octave
        m = GenreMapper()
        for bpm, style, expect in ((75, "Hardstyle", 150), (104, "Hardstyle", 156), (87, "Drum & Bass", 174),
                                   (64, "Tech House", 128), (150, "Hardstyle", 150), (128, "Pop", 128)):
            t = T("x", "", bpm, genre=style)
            fix_bpm_octave(t, m)
            self.assertAlmostEqual(t.bpm, expect, delta=0.1, msg=(bpm, style))
        t = T("x", "", 75, genre="Hardstyle")
        t.existing["bpm"] = "75"                                            # écrit dans le fichier : on garde
        fix_bpm_octave(t, m)
        self.assertEqual(t.bpm, 75)
