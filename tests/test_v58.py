"""Tests 5.8 : nouveaux repères (montée, drops multiples, grille, boucles, repères à la main)
et BPM calculé sur tout le morceau."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import analysis, rekordbox, structure                            # noqa: E402
from core.config import Settings                                           # noqa: E402
from core.library import Library                                           # noqa: E402
from core.model import Track                                               # noqa: E402
from core.pipeline import cue_options                                      # noqa: E402

SR = structure.SR


def _kick(sr):
    t = np.arange(int(0.25 * sr)) / sr
    return (np.sin(2 * np.pi * np.cumsum(50 + 90 * np.exp(-t * 35)) / sr) * np.exp(-t * 10)).astype(np.float32)


def synth(bpm: float, sections, sr: int = SR, seed: int = 0):
    """Morceau électronique synthétique. sections = [(sorte, mesures)] avec des lettres :
    k = grosse caisse, b = basse en contretemps, p = nappe, h = charleston, r = montée
    (bruit et caisse claire qui grimpent)."""
    beat = 60 / bpm
    total = sum(n for _, n in sections)
    n = int((total * 4 * beat + 2) * sr)
    y = np.zeros(n, np.float32)
    kick = _kick(sr)
    rng = np.random.default_rng(seed)
    starts, bar = [], 0
    for kind, nb in sections:
        starts.append(bar * 4 * beat)
        for b in range(bar, bar + nb):
            for q in range(4):
                i = int((b * 4 + q) * beat * sr)
                if "k" in kind:
                    y[i:i + len(kick)] += kick[:n - i]
                if "b" in kind:
                    j, m = int(((b * 4 + q) + 0.5) * beat * sr), int(beat / 2 * sr)
                    y[j:j + m] += 0.35 * np.sign(np.sin(2 * np.pi * 55 * np.arange(m) / sr))[:n - j]
                if "h" in kind:
                    j, m = int(((b * 4 + q) + 0.5) * beat * sr), int(0.03 * sr)
                    y[j:j + m] += 0.12 * rng.standard_normal(m).astype(np.float32)[:n - j]
            i, m = int(b * 4 * beat * sr), int(4 * beat * sr)
            if "p" in kind:
                tt = np.arange(m) / sr
                y[i:i + m] += (0.06 * (np.sin(2 * np.pi * 440 * tt) + np.sin(2 * np.pi * 660 * tt)))[:n - i]
            if "r" in kind:                                   # la montée : de plus en plus fort
                level = 0.01 + 0.25 * (b - bar + 1) / nb
                y[i:i + m] += (level * rng.standard_normal(m)).astype(np.float32)[:n - i]
        bar += nb
    return y, starts


class TestDetection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bpm = 140.0
        cls.y, cls.starts = synth(cls.bpm, [("kh", 16), ("p", 16), ("pr", 8), ("kbhp", 32),
                                            ("p", 16), ("kbhp", 32), ("kh", 16)])
        cls.cues = structure.detect(cls.y, cls.bpm + 0.2)
        cls.by = {c["name"]: c["pos"] for c in cls.cues}

    def near(self, name, idx, tol=None):
        tol = tol or 60 / self.bpm / 2
        self.assertIn(name, self.by, f"{name} absent : {self.by}")
        self.assertAlmostEqual(self.by[name], self.starts[idx], delta=tol, msg=name)

    def test_sections(self):
        self.near("Intro", 0)
        self.near("Break", 1)
        self.near("Drop", 3)
        self.near("Break 2", 4)
        self.near("Drop 2", 5)
        self.near("Outro", 6)

    def test_build_up(self):
        self.assertIn("Montée", self.by)
        self.assertTrue(self.starts[1] < self.by["Montée"] < self.starts[3])
        self.assertAlmostEqual(self.by["Montée"], self.starts[2], delta=4 * 60 / self.bpm * 4)

    def test_grid_and_version(self):
        g = structure.grid_of(self.cues)
        self.assertAlmostEqual(g["bpm"], self.bpm, delta=0.05)
        self.assertEqual(g["beat"], 1)
        self.assertLess(g["pos"], 0.1)
        self.assertTrue(all(c["auto"] == structure.CUE_VERSION for c in self.cues))
        self.assertFalse(structure.outdated(self.cues))
        self.assertTrue(structure.outdated([{"name": "Drop", "pos": 10.0}]))       # ancienne version

    def test_positions_on_beats(self):
        g = structure.grid_of(self.cues)
        beat = 60 / g["bpm"]
        for c in structure.visible(self.cues):
            frac = ((c["pos"] - g["pos"]) / beat) % 1
            self.assertLess(min(frac, 1 - frac), 0.02, c)

    def test_downbeat_after_pickup(self):
        """Un temps seul avant la 1re mesure (levée) : les mesures restent calées sur le drop."""
        beat = 60 / self.bpm
        pick = np.zeros(int(3 * beat * SR), np.float32)
        k = _kick(SR)
        pick[int(2 * beat * SR):int(2 * beat * SR) + len(k)] += k
        y = np.concatenate([pick, self.y])
        by = {c["name"]: c["pos"] for c in structure.detect(y, self.bpm)}
        self.assertAlmostEqual(by["Drop"], self.starts[3] + 3 * beat, delta=beat / 2)


class TestManualCues(unittest.TestCase):
    def setUp(self):
        self.cues = [{"name": "Intro", "pos": 0.1, "kind": "intro", "auto": 2},
                     {"name": "Drop", "pos": 60.1, "kind": "drop", "auto": 2},
                     {"name": "Drop 2", "pos": 120.1, "kind": "drop", "auto": 2},
                     {"name": "Grille", "kind": "grid", "pos": 0.1, "bpm": 120.0, "beat": 1, "auto": 2}]

    def test_place_snaps_and_renumbers(self):
        c = structure.place(self.cues, "drop", 30.33)
        shown = structure.visible(c)
        self.assertEqual([x["name"] for x in shown], ["Intro", "Drop", "Drop 2", "Drop 3"])
        self.assertAlmostEqual(shown[1]["pos"], 30.1, places=3)              # temps le plus proche
        self.assertTrue(all(x.get("manual") for x in shown))
        self.assertFalse(structure.outdated(c))

    def test_remove_all_keeps_choice(self):
        c = self.cues
        for x in structure.visible(c):
            c = structure.remove(c, x)
        self.assertEqual(structure.visible(c), [])
        self.assertFalse(structure.outdated(c))                               # pas recalculés tout seuls

    def test_filters(self):
        self.assertEqual(len(structure.visible(self.cues, kinds=["intro"])), 1)
        self.assertEqual(structure.visible(self.cues, auto=False), [])
        manual = structure.place(self.cues, "custom", 50, "Vocal")
        self.assertEqual(len(structure.visible(manual, auto=False)), 4)
        self.assertIn("Vocal", [x["name"] for x in structure.visible(manual, kinds=["intro"])])

    def test_old_cues_still_read(self):
        old = [{"name": "Intro", "pos": 0.0}, {"name": "Drop", "pos": 60.0}, {"name": "Outro", "pos": 200.0}]
        self.assertEqual([structure.kind_of(c) for c in old], ["intro", "drop", "outro"])
        self.assertEqual(len(structure.visible(old)), 3)

    def test_rekordbox_marks(self):
        cues = list(self.cues) + [{"name": f"Break {i}", "pos": 5.0 + 10 * i, "kind": "break", "auto": 2}
                                  for i in range(1, 6)] + \
            [{"name": "Montée", "pos": 55.0, "kind": "build", "auto": 2},
             {"name": "Outro", "pos": 200.0, "kind": "outro", "auto": 2}]
        marks = structure.rekordbox_marks(cues, hot=True, loop_beats=16)
        hot = [m for m in marks if m["Num"] not in ("-1",)]
        self.assertEqual(len(hot), 8)                                           # A à H
        names = [m["Name"] for m in hot]
        self.assertIn("Outro", names)
        self.assertNotIn("Montée", names)                                       # moins prioritaire
        self.assertEqual([m["Num"] for m in hot], [str(i) for i in range(8)])
        loops = [m for m in marks if m["Type"] == "4"]
        self.assertEqual(len(loops), 2)
        self.assertAlmostEqual(float(loops[0]["End"]) - float(loops[0]["Start"]), 8.0, places=2)
        no_hot = structure.rekordbox_marks(cues, hot=False)
        self.assertTrue(all(m["Num"] == "-1" for m in no_hot))


class TestTempoWholeTrack(unittest.TestCase):
    def test_break_in_the_middle(self):
        """Le milieu est un long break sans grosse caisse : le BPM vient de tout le morceau."""
        sr = 22050
        y, _ = synth(145.0, [("kbh", 32), ("p", 40), ("kbh", 32)], sr=sr)
        r = analysis.analyze(Path("x.wav"), len(y) / sr, want_key=False, audio=(y, sr))
        self.assertAlmostEqual(r["bpm"], 145.0, delta=0.6)

    def test_hardcore_not_halved(self):
        sr = 22050
        y, _ = synth(170.0, [("kh", 64)], sr=sr)
        self.assertAlmostEqual(analysis.tempo(y / np.abs(y).max(), sr), 170.0, delta=0.6)

    def test_boom_bap_not_doubled(self):
        """Rap à 88 : les grosses caisses irrégulières ne font pas doubler le tempo."""
        sr, bpm = 22050, 88.0
        beat = 60 / bpm
        y = np.zeros(int(60 * sr), np.float32)
        k = _kick(sr)
        t = np.arange(int(0.2 * sr)) / sr
        snare = (0.4 * np.sin(2 * np.pi * 190 * t) * np.exp(-t * 25)).astype(np.float32)
        hat = (0.15 * np.random.default_rng(2).standard_normal(int(0.03 * sr))).astype(np.float32)
        for b in range(int(60 / beat / 4) - 1):
            for pos, w in ((0, k), (1, snare), (1.75, k), (2.5, k), (3, snare)):
                i = int((b * 4 + pos) * beat * sr)
                y[i:i + len(w)] += w
            for q in range(8):
                i = int((b * 4 + q / 2) * beat * sr)
                y[i:i + len(hat)] += hat
        self.assertAlmostEqual(analysis.tempo(y, sr), 88.0, delta=0.6)


class TestExportAndLibrary(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.old = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = str(self.dir / "cfg")

    def tearDown(self):
        if self.old is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self.old
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_settings_defaults_and_cleanup(self):
        s = Settings()
        self.assertTrue(s.auto_cues)
        self.assertEqual(s.cue_kinds, ["intro", "break", "build", "drop", "outro"])
        Settings.path().parent.mkdir(parents=True, exist_ok=True)
        Settings.path().write_text(json.dumps({"cue_kinds": ["drop", "bidon"], "cue_loop_beats": 7,
                                               "settings_version": 7}), encoding="utf-8")
        s = Settings.load()
        self.assertEqual(s.cue_kinds, ["drop"])
        self.assertEqual(s.cue_loop_beats, 16)

    def test_export_grid_and_cues(self):
        root = self.dir / "lib"
        (root / "Techno").mkdir(parents=True)
        f = root / "Techno" / "a.mp3"
        f.write_bytes(b"\0" * 1000)
        cues = [{"name": "Intro", "pos": 0.05, "kind": "intro", "auto": 2},
                {"name": "Drop", "pos": 30.05, "kind": "drop", "auto": 2},
                {"name": "Grille", "kind": "grid", "pos": 0.05, "bpm": 128.004, "beat": 1, "auto": 2}]
        lib = Library(root)
        t = Track(path=f, title="A", artist="B", genre="Techno", bpm=128, cues=cues)
        lib.upsert(t, f)
        out = root / "rekordbox.xml"
        s = Settings()
        s.rb_grid = True
        s.cue_kinds = ["drop"]
        rekordbox.export_xml(lib.all(), root, out, cue_opts=cue_options(s), log=lambda *a: None)
        xml = out.read_text(encoding="utf-8")
        self.assertIn('<TEMPO Inizio="0.050" Bpm="128.00" Metro="4/4" Battito="1"', xml)
        self.assertIn('Name="Drop"', xml)
        self.assertNotIn('Name="Intro"', xml)                                   # type décoché
        # repères modifiés à la main : enregistrés dans la base
        self.assertTrue(lib.set_cues(f, structure.place(cues, "build", 20.0)))
        row = lib.all()[0]
        self.assertIn("Montée", [c["name"] for c in json.loads(row["cues"])])


if __name__ == "__main__":
    unittest.main()
