"""Tests 5.7 : décodage unique, cache des formes d'onde, recherche de mashups rapide."""
import os
import random
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import analysis, mashup, structure, waves                      # noqa: E402
from core.library import Library                                         # noqa: E402
from core.model import Track                                             # noqa: E402


class TempHome(unittest.TestCase):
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


class TestDecode(TempHome):
    def _wav(self, sr, seconds=40.0, bpm=128.0):
        import soundfile as sf
        t = np.arange(int(sr * seconds)) / sr
        y = 0.2 * np.sin(2 * np.pi * 220 * t)
        beat = 60 / bpm
        for k in range(int(seconds / beat)):
            i = int(k * beat * sr)
            y[i:i + 400] += 0.8
        f = self.dir / f"t{sr}.wav"
        sf.write(str(f), np.stack([y, y], 1).astype(np.float32), sr)
        return f

    def test_resample_exact_rates(self):
        y = np.random.default_rng(0).normal(size=48000 * 10).astype(np.float32)
        self.assertEqual(len(analysis.resample(y, 48000, 11025)), 110250)
        self.assertEqual(len(analysis.resample(y[:441000], 44100, 11025)), 110250)
        self.assertEqual(len(analysis.resample(y[:220500], 22050, 11025)), 110250)

    def test_decode_once_same_results(self):
        for sr in (44100, 48000):
            f = self._wav(sr)
            audio = analysis.decode_full(f)
            self.assertAlmostEqual(len(audio[0]) / audio[1], 40.0, delta=0.05)
            a = analysis.analyze(f, 40.0, audio=audio)
            b = analysis.analyze(f, 40.0)
            self.assertEqual(a["key"], b["key"])
            self.assertAlmostEqual(a["bpm"], b["bpm"], delta=0.6)
            y11 = analysis.resample(*audio, structure.SR)
            self.assertAlmostEqual(len(y11) / structure.SR, 40.0, delta=0.05)   # 48 kHz aussi exact

    def test_waveform_cache(self):
        f = self._wav(44100, 10)
        audio = analysis.decode_full(f)
        raw = waves.from_audio(*audio)
        t = Track(path=f, artist="A", title="B", duration=10.0)
        key = waves.key(t)
        self.assertIsNone(waves.load(key))
        waves.save(key, raw)
        self.assertEqual(waves.load(key), raw)
        # même son, autre fichier (copie rangée ailleurs, autres infos) : même clé
        copy = self.dir / "rangé.wav"
        shutil.copy(f, copy)
        self.assertEqual(waves.key(Track(path=copy, artist="X", title="Y")), key)


class TestFastSearch(unittest.TestCase):
    def test_mashups_thousands_same_tempo(self):
        random.seed(1)
        keys = ["Am", "C", "F#m", "Bb", "Em", "G"]
        ts = [Track(path=Path(f"/x/{i}.mp3"), title=f"S{i}", artist=f"A{i % 99}", key=random.choice(keys),
                    bpm=150, energy=5, genre="Hardstyle", duration=200) for i in range(3000)]
        t0 = time.time()
        rows = mashup.find_pairs(ts, 4)
        self.assertLess(time.time() - t0, 5.0)
        self.assertEqual(len(rows), 400)
        self.assertTrue(all(r["a"].camelot and r["key"] for r in rows))


class TestLibraryBatch(TempHome):
    def test_batch_writes(self):
        root = self.dir / "lib"
        root.mkdir(parents=True, exist_ok=True)
        lib = Library(root)
        lib.begin_batch()
        for i in range(120):
            lib.upsert(Track(path=root / f"{i}.mp3", title=f"T{i}", artist="A"), root / f"{i}.mp3")
        lib.end_batch()
        self.assertEqual(len(Library(root).all()), 120)


if __name__ == "__main__":
    unittest.main()
