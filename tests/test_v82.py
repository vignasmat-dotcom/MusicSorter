"""Version 8.2 : test club, réparer, extended maison, et l'égaliseur du casque."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_HOME = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _HOME
os.environ["HOME"] = os.environ["USERPROFILE"] = _HOME

from app.studio import Studio, UserError  # noqa: E402
from core import casque, club, ecrire, extended, history, identity, longues, media, reparer, structure, tags, versions, voix  # noqa: E402
from core.library import Library  # noqa: E402
from core.mixer import split_bass  # noqa: E402
from core.model import ST_READY, Track  # noqa: E402

SR, BPM = 44100, 128.0
BEAT = 60 / BPM
BAR = 4 * BEAT
CUES = [{"name": "Intro", "pos": 0.0, "kind": "intro", "auto": 3}, {"name": "Drop", "pos": 8 * BAR, "kind": "drop", "auto": 3}, {"name": "Break", "pos": 24 * BAR, "kind": "break", "auto": 3},
        {"name": "Drop 2", "pos": 28 * BAR, "kind": "drop", "auto": 3}, {"name": "Grille", "kind": "grid", "pos": 0.0, "bpm": BPM, "beat": 1, "auto": 3}]


def put(y: np.ndarray, x: np.ndarray, at: float, g=(1.0, 1.0)) -> None:
    i = int(round(at * SR))
    n = min(len(x), len(y) - i)
    if n > 0:
        y[i:i + n] += x[:n, None] * np.array(g, np.float32)


def song(bars: int = 40, seed: int = 1, drums=((8, 24), (28, 40)), music=((0, 40),), bass: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """Un faux morceau d'électro à 128 BPM, en stéréo : (tout, la batterie seule). Kick et clap au centre, accords larges, basse à contretemps."""
    r, n = np.random.default_rng(seed), int(bars * BAR * SR) + SR
    t = np.arange(int(0.3 * SR)) / SR
    kick = (np.sin(2 * np.pi * (50 * t + 4 * (1 - np.exp(-t * 40)))) * np.exp(-t * 11) * 0.75).astype(np.float32)
    kick[:220] += r.normal(0, 0.12, 220).astype(np.float32) * np.linspace(1, 0, 220, dtype=np.float32)
    clap = (r.normal(0, 0.22, 5000) * np.exp(-np.arange(5000) / 900)).astype(np.float32)
    clap -= np.convolve(clap, np.ones(25) / 25, "same").astype(np.float32)
    hat = np.diff(r.normal(0, 0.1, 2200)).astype(np.float32) * np.exp(-np.arange(2199) / 500, dtype=np.float32)
    D, M = np.zeros((n, 2), np.float32), np.zeros((n, 2), np.float32)
    for a, b in drums:
        for k in range(a * 4, b * 4):
            put(D, kick, k * BEAT)
            put(D, hat, (k + 0.5) * BEAT, (1.0, 0.85))
            if k % 2:
                put(D, clap, k * BEAT)
            if bass:
                s = np.arange(int(0.42 * BEAT * SR)) / SR
                put(M, (np.sin(2 * np.pi * (41.2 if (k // 16) % 2 else 49.0) * s) * 0.35 * np.minimum(1, s * 200) * np.minimum(1, (s[-1] - s) * 100)).astype(np.float32), (k + 0.52) * BEAT)
    chords = [(220.0, 277.2, 329.6), (196.0, 246.9, 293.7), (174.6, 220.0, 261.6), (164.8, 207.7, 246.9)]
    for a, b in music:
        for k in range(a, b):
            s = np.arange(int(BAR * SR)) / SR
            for i, f in enumerate(chords[k % 4]):
                x = (0.05 * sum(np.sin(2 * np.pi * f * h * s + i) / h for h in (1, 2, 3, 4)) * np.minimum(1, s * 30) * np.minimum(1, (s[-1] - s) * 30)).astype(np.float32)
                put(M, x, k * BAR, (1.0, 0.15) if i % 2 else (0.1, 1.0))
    M += r.normal(0, 0.0006, M.shape).astype(np.float32)
    return D + M, D


def level(y: np.ndarray) -> float:
    return float(10 * np.log10((y.astype(np.float64) ** 2).mean() + 1e-15))


class Club(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.y = song(24, drums=((2, 24),))[0]

    def judge(self, y, quality=None):
        p = self.dir / "x.wav"
        sf.write(str(p), y, SR, subtype="FLOAT")
        m = club.measure(p)
        self.assertIsNotNone(m)
        back = club.read(m.pack())
        self.assertAlmostEqual(back.loud, m.loud, delta=0.06)
        self.assertLess(float(np.abs(back.bands - m.bands).max()), 0.26)
        return m, {c["k"]: c for c in club.judge(m, quality, m.bands, m.loud)["checks"]}, club.judge(m, quality, m.bands, m.loud)["verdict"]

    def test_un_morceau_sain(self):
        m, c, v = self.judge(self.y * 0.9)
        self.assertEqual([k for k, x in c.items() if x["level"]], [])
        self.assertEqual(v, "pret")
        self.assertLess(m.bass, 0.2)

    def test_des_basses_a_l_envers_disparaissent_en_mono(self):
        low = split_bass(self.y, 110, 180)
        bad = self.y.copy()
        bad[:, 1] -= 2 * low[:, 1]
        m, c, v = self.judge(bad * 0.8)
        self.assertEqual((c["mono"]["level"], v), (2, "non"))
        self.assertGreater(m.bass, 15)

    def test_saturation_cote_et_fichier(self):
        _, c, v = self.judge(np.clip(self.y * 4, -0.9, 0.9))
        self.assertEqual(c["coupe"]["level"], 2)
        _, c, _ = self.judge(self.y * np.array([0.9, 0.5], np.float32))
        self.assertGreater(c["cote"]["v"], 3)
        self.assertEqual([self.judge(self.y * 0.9, q)[1]["fichier"]["level"] for q in ({"verdict": "gonflée", "kbps": 128}, {"verdict": "gonflée", "kbps": 96}, {"verdict": "abîmée"}, {"verdict": "bonne"})], [1, 2, 2, 0])

    def test_plus_faible_que_ta_musique(self):
        m, _, _ = self.judge(self.y * 0.9)
        quiet = club.judge(m, None, m.bands, m.loud + 6)
        self.assertEqual([(c["k"], c["gain"]) for c in quiet["checks"] if c["level"]], [("volume", 6.0)])
        self.assertEqual(club.usual([m] * 5)[2], 0)                                # cinq morceaux ne suffisent pas pour dire ce qui est habituel
        self.assertEqual(club.usual([m] * 12)[2], 12)

    def test_rien_a_mesurer(self):
        p = self.dir / "vide.wav"
        sf.write(str(p), np.zeros((SR * 30, 2)), SR)
        self.assertIsNone(club.measure(p))
        self.assertTrue(all(club.read(s) is None for s in ("", "-", "1|2|3", "1|a|b|c|d|e|f|g|h")))
        stop = threading.Event()
        stop.set()
        self.assertIsNone(club.measure(p, stop))


class Reparer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.y = (song(20, drums=((0, 20),), music=((0, 20),))[0][:int(30 * SR)] * 0.8).astype(np.float32)

    def look(self, y):
        return reparer.look("", CUES, None, (y, SR))[0]

    def test_rien_a_faire(self):
        b = self.look(self.y)
        self.assertEqual([k for k, v in b.found().items() if v], [])
        r = reparer.repair(self.y, SR, b, {"clics": None})
        np.testing.assert_array_equal(r.before, r.after)

    def test_les_craquements(self):
        r, bad = np.random.default_rng(3), self.y.copy()
        at = np.sort(r.choice(np.arange(SR, len(bad) - SR, 900), 120, replace=False))
        for i in at:
            n = r.integers(2, 9)
            bad[i:i + n] += (r.choice([-1, 1]) * r.uniform(0.3, 0.7) * np.exp(-np.arange(n) / 3))[:, None]
        b = self.look(bad)
        self.assertTrue(b.found()["clics"])
        c = reparer.repair(bad, SR, b, {"clics": 1}, CUES)
        out = c.after.astype(np.float32) / 32767 / c.gain
        before, after = level(bad - self.y), level(out - self.y)
        self.assertLess(after, before - 7)                                         # le bruit ajouté a presque disparu (restent ceux qui tombent sur un coup)
        self.assertGreater(c.clicks, 80)

    def test_les_cretes_coupees(self):
        """La vraie forme revient sous les crêtes, et rien ne bouge ailleurs."""
        full = (song(20, drums=())[0][:int(20 * SR)] * 2.2).astype(np.float32)
        top = float(np.quantile(np.abs(full), 0.99))
        bad = np.clip(full, -top, top)
        b = self.look(bad)
        self.assertTrue(b.found()["coupe"])
        c = reparer.repair(bad, SR, b, {"coupe": True}, CUES)
        out, hit = c.after.astype(np.float32) / 32767 / c.gain, np.abs(bad) >= top * 0.9995
        self.assertLess(level((out - full)[hit]), level((bad - full)[hit]) - 20)
        self.assertLess(float(np.abs((out - bad)[~hit]).max()), 1e-3)
        self.assertLessEqual(int(np.abs(c.after.astype(int)).max()), int(0.971 * 32767))

    def test_basses_en_mono_et_equilibre(self):
        low = split_bass(self.y, 110, 180)
        bad = self.y.copy()
        bad[:, 1] -= 2 * low[:, 1]
        b = self.look(bad * 0.7)
        self.assertTrue(b.found()["mono"] and b.flip)
        r = reparer.repair(bad * 0.7, SR, b, {"mono": True}, CUES)
        out = r.after.astype(np.float32) / 32767 / r.gain
        after = self.look(out)
        self.assertLess(after.bass, 0.1)
        self.assertAlmostEqual(level(split_bass(out, 100, 150)), level(split_bass(bad * 0.7, 100, 150)), delta=0.6)      # … à la même force
        b = self.look(self.y * np.array([0.9, 0.55], np.float32))
        self.assertTrue(b.found()["cote"])
        r = reparer.repair(self.y * np.array([0.9, 0.55], np.float32), SR, b, {"cote": True}, CUES)
        self.assertLess(abs(self.look(r.after.astype(np.float32) / 32767).side), 0.1)

    def test_on_peut_arreter(self):
        stop = threading.Event()
        stop.set()
        with self.assertRaises(reparer.Stopped):
            reparer.repair(self.y, SR, self.look(self.y), {"clics": 2}, CUES, stop)


class Extended(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.y, cls.d = song()
        cls.p = extended.study(*extended.mono(cls.y, SR), CUES)

    def test_le_plan(self):
        p = self.p
        self.assertAlmostEqual(p.bpm, BPM, delta=0.02)
        self.assertLess(abs(p.one), 0.004)
        self.assertEqual(round((p.end - p.one) / p.bar), 40)
        for first, _, quiet, bars in p.loops:                                     # là où le kick tape, jamais dans le calme
            self.assertTrue(8 <= first and first + bars <= 24 or 28 <= first and first + bars <= 40, p.loops)
            self.assertLess(quiet, 2)
        self.assertEqual((p.intro, p.outro), (0, 0))

    def test_la_batterie_est_bien_isolee(self):
        D = extended.loop_of(self.y, SR, self.p, 0)
        first, _, _, bars = self.p.loops[0]
        a = int(round((self.p.one + first * self.p.bar) * SR))
        mix, true = self.y[a:a + len(D) // (4 // bars)], self.d[a:a + len(D) // (4 // bars)]
        D = D[:len(mix)]

        def err(x, hi):
            x, t = (x - split_bass(x, 200, 300), true - split_bass(true, 200, 300)) if hi else (split_bass(x, 100, 180), split_bass(true, 100, 180))
            k = float((x * t).sum() / ((t * t).sum() + 1e-12))
            return 10 * np.log10(((k * t) ** 2).sum() / (((x - k * t) ** 2).sum() + 1e-12))
        self.assertGreater(err(D, True), err(mix, True) + 6)                       # les accords…
        self.assertGreater(err(D, False), err(mix, False) + 6)                     # … et la basse ont presque disparu

    def test_le_morceau_ne_bouge_pas_d_un_echantillon(self):
        D = extended.loop_of(self.y, SR, self.p, 0)
        for intro, outro in ((32, 32), (64, 0), (0, 16)):
            v = extended.build(self.y, SR, self.p, D, intro, outro, True, self.p.loops[0][2])
            self.assertAlmostEqual(v.start, intro * BEAT, delta=0.003)
            self.assertAlmostEqual(len(v.sound) / SR, (intro + outro) * BEAT + (40 * BAR if outro else self.p.last), delta=0.05)
            k, a, b = int(round(v.shift * SR)), 10 * SR, 30 * SR
            self.assertLess(float(np.abs(v.sound[k + a:k + b] - self.y[a:b]).max()), 1e-4)
            self.assertAlmostEqual(v.shift, v.start - self.p.one, delta=1e-3)
            if outro:
                self.assertAlmostEqual(v.outro, v.start + 40 * BAR, delta=0.003)

    def test_les_kicks_tombent_sur_les_temps(self):
        v = extended.build(self.y, SR, self.p, extended.loop_of(self.y, SR, self.p, 0), 32, 32, False)
        low = np.abs(split_bass(v.sound, 100, 180)).max(1)
        for b in [*range(1, 30), *range(32 + 160 + 1, 32 + 160 + 30)]:
            i = int(round(b * BEAT * SR))
            self.assertGreater(low[i:i + int(0.06 * SR)].max(), 4 * low[max(0, i - int(0.05 * SR)):max(1, i - int(0.012 * SR))].max(), b)      # rien juste avant, un coup juste après
        gap = v.sound[int(31.2 * BEAT * SR):int(31.9 * BEAT * SR)]
        self.assertLess(level(gap), -50)                                          # un vide avant le départ

    def test_les_reperes_suivent(self):
        v = extended.build(self.y, SR, self.p, extended.loop_of(self.y, SR, self.p, 0), 32, 32)
        c = extended.carry(CUES, v, self.p)
        self.assertEqual([(x["name"], round(x["pos"] / BAR, 1)) for x in c[:-1]], [("Intro", 0.0), ("Départ", 8.0), ("Drop", 16.0), ("Break", 32.0), ("Drop 2", 36.0), ("Outro", 48.0)])
        g = structure.grid_of(c)
        self.assertEqual((round(g["pos"] / BEAT) % 1, g["beat"], round(g["bpm"])), (0, 1, 128))
        self.assertLess(g["pos"], 0.005)
        self.assertFalse(structure.outdated(c))
        alone = extended.carry(CUES, extended.build(self.y, SR, self.p, extended.loop_of(self.y, SR, self.p, 0), 0, 32), self.p)
        self.assertEqual([x["name"] for x in alone[:2]], ["Intro", "Drop"])        # sans nouvelle intro, la sienne reste

    def test_il_a_deja_une_intro(self):
        y, _ = song(40, drums=((0, 24), (28, 40)), music=((8, 32),), bass=False)
        p = extended.study(*extended.mono(y, SR), CUES)
        self.assertGreaterEqual(p.intro, 28)
        self.assertGreaterEqual(p.outro, 28)

    def test_ce_qui_ne_s_y_prete_pas(self):
        m = extended.mono(self.y, SR)
        for y, cues in ((m, []), ((m[0][:m[1] * 20], m[1]), CUES), ((np.zeros(m[1] * 90, np.float32), m[1]), CUES), (extended.mono(song(30, drums=())[0], SR), CUES)):
            with self.assertRaises(extended.Impossible) as e:
                extended.study(*y, cues)
            self.assertTrue(str(e.exception).endswith("."))

    def test_la_vraie_piste_de_batterie(self):
        first, _, _, bars = self.p.loops[0]
        a = int((first * BAR - 1) * SR)
        e = int(((first + bars) * BAR + 1) * SR)
        self.assertTrue(extended.has_kick(self.d[a:e], self.y[a:e], SR, self.p, first, bars, a))
        hi = self.d[a:e] - split_bass(self.d[a:e], 200, 300)                       # (le kick d'un hardstyle, rangé avec la basse)
        self.assertFalse(extended.has_kick(hi, self.y[a:e], SR, self.p, first, bars, a))
        D = extended.loop_of(self.y, SR, self.p, 0, self.d[a:e], a)
        i = int(round(self.p.one * SR + first * BAR * SR))
        self.assertLess(level(D[:SR] - self.d[i:i + SR]), level(self.d[i:i + SR]) - 30)


class Ecrire(unittest.TestCase):
    def test_au_format_de_l_original(self):
        d = Path(tempfile.mkdtemp())
        y = song(8, drums=((0, 8),))[0]
        t = Track(path=d / "x.flac", title="Essai", artist="Moi", genre="Techno", bpm=128.0)
        self.assertEqual([ecrire.suffix_for(Path(f"a{x}")) for x in (".FLAC", ".mp3", ".m4a", ".ogg", ".wav", ".aiff")], [".flac", ".mp3", ".mp3", ".mp3", ".wav", ".aiff"])
        sf.write(str(d / "src.flac"), y, SR, subtype="PCM_24")
        for ext in (".flac", ".wav", ".aiff", *([".mp3"] if media.available() else [])):
            p = d / f"out{ext}"
            ecrire.write(y, SR, p, t, d / "src.flac")
            self.assertAlmostEqual(sf.info(str(p)).duration, len(y) / SR, delta=0.1)
            self.assertEqual(tags.read_track(p).title, "Essai")
        self.assertIn("24", sf.info(str(d / "out.flac")).subtype)
        self.assertEqual(sorted(x.name for x in d.iterdir() if x.suffix == ".wav"), ["out.wav"])      # pas de reste
        stop = threading.Event()
        stop.set()
        with self.assertRaises(ecrire.Stopped):
            ecrire.write(y, SR, d / "non.flac", t, d / "src.flac", 320, stop)
        self.assertFalse((d / "non.flac").exists())


class Atelier(unittest.TestCase):
    """Toute la chaîne, sur une vraie petite bibliothèque."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp()) / "Ma musique"
        (self.root / "Techno").mkdir(parents=True)
        self.lib, self.ev = Library(self.root), []
        self.y = song()[0]
        self.src = self.root / "Techno" / "Moi - Vague (Radio Edit).flac"
        sf.write(str(self.src), np.clip(self.y * 1.9, -0.9, 0.9), SR, subtype="PCM_16")
        t = Track(path=self.src, title="Vague (Radio Edit)", artist="Moi", genre="Techno", bpm=BPM, key="Am", energy=6, duration=len(self.y) / SR, rating=4, lossless=True, sample_rate=SR)
        t.cues, t.voice, t.labels = [dict(c) for c in CUES], voix.pack([[10.0, 20.0], [60.0, 65.0]]), ["ouverture"]
        tags.write_track(self.src, t)
        self.lib.upsert(t, self.src)
        self.s = Studio(lambda e: self.ev.append(e))
        self.s.s.dest_dir, self.s.s.online_lookup = str(self.root), False
        self.s.load_library()
        self.t = self.s.lib[0]

    def tearDown(self):
        self.s.close()

    def wait(self, name="atelier", most=120):
        end = time.time() + most
        while name in self.s.jobs and time.time() < end:
            time.sleep(0.02)
        got = [e for e in self.ev if e["ev"] == "atelier"]
        self.ev.clear()
        self.assertFalse([e for e in got if e.get("wrong")], got)
        return got

    def files(self):
        return sorted(str(p.relative_to(self.root)).replace("\\", "/") for p in self.root.rglob("*") if p.is_file() and ".musicsorter" not in str(p))

    def test_en_club(self):
        d = self.s.api_club(self.t.uid)
        self.assertEqual(d["verdict"], "non")
        self.assertEqual(len(d["bands"]), len(d["hz"]))
        self.assertEqual({c["k"] for c in d["checks"] if c["level"] == 2} & {"coupe"}, {"coupe"})
        self.assertEqual(self.lib.row(self.src)["club"], self.t.club)              # gardé : rien à remesurer la prochaine fois
        self.assertEqual(self.s.detail(self.t)["club"], "non")
        r = self.s.api_clubs()
        self.assertEqual((r["n"]["non"], r["left"], [x["uid"] for x in r["items"]]), (1, 0, [self.t.uid]))
        with self.assertRaises(UserError):
            self.s.api_clubs_check()

    def test_reparer_garder_annuler(self):
        self.s.api_repair(self.t.uid)
        found = {x["k"]: x for x in self.wait()[-1]["found"]}
        self.assertTrue(found["coupe"]["on"])
        with self.assertRaises(UserError):
            self.s.api_repair_keep(self.t.uid)                                    # rien n'est encore réparé
        self.s.api_repair_make(self.t.uid, {"coupe": True, "clics": None})
        got = self.wait()
        trial = got[-1]["trial"]
        self.assertGreater(len([e for e in got if "p" in e]), 2)
        y, sr = self.s.heard("trials", trial["id"])
        self.assertEqual((y.shape[1], sr, trial["done"]), (4, SR, ["coupe"]))      # avant et après, côte à côte
        self.assertEqual(self.s.trial_wave(trial["id"])[:4], b"MSW1")
        before = self.src.read_bytes()
        self.s.api_repair_keep(self.t.uid)
        self.assertEqual(self.wait()[-1]["kept"], self.t.uid)
        t = self.s.lib[0]
        self.assertEqual((t.uid, t.path, t.title, t.rating, t.labels, t.cues), (self.t.uid, self.src, "Vague (Radio Edit)", 4, ["ouverture"], CUES))
        self.assertEqual(self.files(), ["Techno/Moi - Vague (Radio Edit).flac", "_Archives/Techno/Moi - Vague (Radio Edit).flac"])
        self.assertNotEqual(self.src.read_bytes(), before)
        self.s.api_club(t.uid)
        self.assertEqual(next(c for c in self.s.club_json(self.s.lib[0])["checks"] if c["k"] == "coupe")["level"], 0)
        self.assertEqual([(e["kind"], e["undoable"]) for e in history.entries()[:1]], [("reparer", True)])
        self.s.api_bench_close()
        self.assertEqual((self.s._bench, self.s.trials), (None, {}))
        self.s.api_undo()
        self.wait("annuler")
        self.assertEqual(self.files(), ["Techno/Moi - Vague (Radio Edit).flac"])
        self.assertEqual(self.src.read_bytes(), before)

    def test_extended_garder_annuler(self):
        info = self.s.api_extended(self.t.uid)
        self.assertEqual(info["title"], "Vague (Extended maison)")
        plan = self.wait()[-1]["plan"]
        self.assertEqual((round(plan["bpm"]), plan["intro"], plan["outro"]), (128, 0, 0))
        with self.assertRaises(UserError):
            self.s.api_extended_make(self.t.uid, 0, 0)
        self.s.api_extended_make(self.t.uid, 32, 16)
        trial = self.wait()[-1]["trial"]
        self.assertAlmostEqual(trial["start"], 15.0, delta=0.01)
        self.s.api_extended_keep(self.t.uid, "  Vague   (Extended maison) ")
        uid = self.wait()[-1]["kept"]
        t = next(x for x in self.s.lib if x.uid == uid)
        self.assertEqual((t.title, t.path.name, t.genre, t.rating, t.labels, versions.of_track(t)), ("Vague (Extended maison)", "Moi - Vague (Extended maison).flac", "Techno", 4, ["ouverture"], "Extended"))
        self.assertAlmostEqual(t.duration, 15 + 40 * BAR + 16 * BEAT, delta=0.1)
        self.assertEqual(voix.unpack(t.voice), [[25.0, 35.0], [75.0, 80.0]])       # les passages chantés suivent
        self.assertEqual([c["name"] for c in t.cues][:3], ["Intro", "Départ", "Drop"])
        self.assertEqual(tags.read_track(t.path).title, "Vague (Extended maison)")
        self.assertEqual(len(self.files()), 2)
        self.s.api_bench_close()
        self.s.api_undo()
        self.wait("annuler")
        self.assertEqual(self.files(), ["Techno/Moi - Vague (Radio Edit).flac"])

    def test_fermer_pendant_l_enregistrement(self):
        self.s.api_extended(self.t.uid)
        self.wait()
        self.s.api_extended_make(self.t.uid)
        self.wait()
        self.s.api_extended_keep(self.t.uid)
        self.s.api_bench_close()                                                  # la fenêtre se ferme : le fichier est quand même fini
        end = time.time() + 60
        while "atelier" in self.s.jobs and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(len(self.files()), 2)
        self.assertIsNone(self.s._bench)

    def test_un_morceau_de_la_liste_a_trier(self):
        d = Path(tempfile.mkdtemp())
        p = d / "essai.wav"
        sf.write(str(p), self.y * 0.9, SR, subtype="PCM_16")
        t = Track(path=p, uid=70001, title="Essai - Radio Edit", artist="Moi", genre="Techno", bpm=BPM, duration=len(self.y) / SR, lossless=True, status=ST_READY)
        t.cues = [dict(c) for c in CUES]
        self.s._on_track(t)
        self.assertEqual(self.s.api_extended(t.uid)["title"], "Essai (Extended maison)")
        self.wait()
        self.s.api_extended_make(t.uid, 16, 0)
        self.wait()
        self.s.api_extended_keep(t.uid)
        uid = self.wait()[-1]["kept"]
        new = self.s.get(uid)
        self.assertEqual((new.path, new.status, new.uid != t.uid), (d / "Moi - Essai (Extended maison).wav", t.status, True))
        self.assertFalse(self.s._fixable(t))
        self.s.api_repair(t.uid)
        self.wait()
        self.s.api_repair_make(t.uid, {"clics": 0})
        self.wait()
        with self.assertRaises(UserError):                                        # pas encore rangé : rien à remplacer
            self.s.api_repair_keep(t.uid)

    def test_un_morceau_absent_ou_trop_long(self):
        self.t.duration = 3000.0
        for f in (self.s.api_extended, self.s.api_repair, self.s.api_club):
            with self.assertRaises(UserError):
                f(self.t.uid)
        self.t.duration = 90.0
        self.src.unlink()
        for f in (self.s.api_extended, self.s.api_repair, self.s.api_club):
            with self.assertRaises(UserError):
                f(self.t.uid)


class Noms(unittest.TestCase):
    def test_c_est_toujours_l_original(self):
        for x in ("Extended maison", "Home Extended", "Eigen Extended"):
            v = identity.version(f"Tsunami ({x})")
            self.assertEqual((v["base"], v["credit"], versions.detect(f"Tsunami ({x})")), ("Tsunami", set(), "Extended"))
        self.assertEqual(identity.version("Song (Maison Remix)")["credit"], {"maison"})

    def test_plus_a_chercher_une_fois_fabriquee(self):
        a = Track(path=Path("a.mp3"), title="Tsunami (Radio Edit)", artist="DVBBS", duration=147.0)
        b = Track(path=Path("b.mp3"), title="Tsunami (Extended maison)", artist="DVBBS", duration=172.0)
        f = longues.Finder(None)
        self.assertEqual(f.wanted([a]), [a])
        self.assertEqual(f.wanted([a, b]), [])
        f.db["morceaux"][longues.key_of(a)] = {"t": time.time(), "r": None}
        a.uid = 7
        self.assertEqual((f.alone([a]), f.alone([a, b])), ([7], []))


class Ecouteurs(unittest.TestCase):
    INDEX = """# Index
- [Sennheiser HD 25](./Rtings/Bruel%20&%20Kjaer%205128%20over-ear/Sennheiser%20HD%2025) by Rtings on Bruel & Kjaer 5128
- [Essai X1](./oratory1990/over-ear/Essai%20X1) by oratory1990
- [Essai X1](./crinacle/GRAS%2043AG-7%20over-ear/Essai%20X1) by crinacle on GRAS 43AG-7
- [Essai X1 (ANC on)](./crinacle/711%20in-ear/Essai%20X1%20(ANC%20on)) by crinacle on 711
"""
    EQ = """Preamp: -6.5 dB
Filter 1: ON LSC Fc 105 Hz Gain 6.7 dB Q 0.70
Filter 2: ON PK Fc 220 Hz Gain -3,4 dB Q 0.91
Filter 3: OFF PK Fc 900 Hz Gain 2.0 dB Q 1.00
Filter 4: ON LP Fc 900 Hz
Filter 5: ON HSC Fc 10000 Hz Gain -1.2 dB Q 0.70
"""

    def test_lire_une_correction(self):
        self.assertEqual(casque.parse(self.EQ), [{"t": "LSC", "f": 105.0, "g": 6.7, "q": 0.7}, {"t": "PK", "f": 220.0, "g": -3.4, "q": 0.91}, {"t": "HSC", "f": 10000.0, "g": -1.2, "q": 0.7}])
        self.assertEqual(casque.parse("n'importe quoi"), [])

    def test_le_catalogue(self):
        rows = casque.read_index(self.INDEX)
        self.assertEqual([r[0] for r in rows], ["Sennheiser HD 25", "Essai X1", "Essai X1 (ANC on)"])
        self.assertEqual(rows[1][1:], ["oratory1990/over-ear/Essai X1", "oratory1990"])            # la meilleure mesure
        self.assertEqual([x["name"] for x in casque.search("essai x1", rows)], ["Essai X1", "Essai X1 (ANC on)"])
        self.assertEqual(casque.search("hd25", rows)[0]["name"], "Sennheiser HD 25")
        self.assertEqual(casque.search("   ", rows), [])
        asked = []

        def get(url):
            asked.append(url)
            return self.EQ
        p = casque.profile("Essai X1 (ANC on)", rows, get)
        self.assertEqual((p["by"], len(p["bands"]), asked), ("crinacle", 3, [casque.SITE + "crinacle/711%20in-ear/Essai%20X1%20%28ANC%20on%29/Essai%20X1%20%28ANC%20on%29%20ParametricEQ.txt"]))
        self.assertEqual(casque.profile("Essai X1 (ANC on)", rows)["bands"], p["bands"])            # gardée : plus besoin d'internet
        with self.assertRaises(casque.NoProfile):
            casque.profile("Inconnu", rows, get)

    def test_les_modeles_livres(self):
        P = casque.pack()
        self.assertGreater(len(P), 120)
        self.assertTrue({"Sennheiser HD 25", "Pioneer HDJ-2000", "Audio-Technica ATH-M50x", "Samsung Galaxy Buds2 Pro"} <= set(P))
        for n, v in P.items():
            self.assertTrue(v["by"] and 3 <= len(v["bands"]) <= 24, n)
            self.assertTrue(all(b["t"] in ("PK", "LSC", "HSC") and 10 <= b["f"] <= 24000 and abs(b["g"]) <= 24 and b["q"] > 0 for b in v["bands"]), n)
        self.assertTrue(casque.popular()[0]["dj"])
        self.assertIn("MIT License", (ROOT / "core" / "casques-LICENCE.txt").read_text(encoding="utf-8"))

    def test_sans_internet(self):
        s = Studio(lambda e: None)
        try:
            s.s.online_lookup = False
            r = s.api_phones("hd 25")
            self.assertTrue(r["items"] and r["why"])
            self.assertEqual(s.api_phones_get("Sennheiser HD 25")["name"], "Sennheiser HD 25")
            with self.assertRaises(UserError):
                s.api_phones_get("Klipsch X10")
            with self.assertRaises(UserError):
                s.api_phones_read("bonjour")
            self.assertEqual(len(s.api_phones_read(self.EQ)["bands"]), 3)
            self.assertGreater(s.api_phones()["n"], 120)
        finally:
            s.close()


class Interface(unittest.TestCase):
    def test_les_evenements_ont_leur_place(self):
        src = (ROOT / "app" / "ui" / "js" / "store.js").read_text(encoding="utf-8")
        for ev in ("atelier", "clubs"):
            self.assertRegex(src, rf"\b{ev}\(e?\) {{ bus\.emit")

    def test_l_historique_sait_les_dire(self):
        for k in ("reparer", "extended"):
            self.assertIn(k, history.KINDS)
            self.assertIn(k, history.UNDOABLE)
            self.assertIn(k, Studio.EFFECTS)

    def test_tout_est_traduit(self):
        for lang in ("en", "nl"):
            d = json.loads((ROOT / "app" / "ui" / "langues" / f"{lang}.json").read_text(encoding="utf-8"))
            for m in ("Je n'ai pas trouvé de tempo régulier dans ce morceau.", "Ce modèle n'a pas de correction utilisable.", "J'isole sa batterie…", "Ça n'a pas marché ({0}).", "Morceau réparé", "comme d'habitude"):
                self.assertIn(m, d)


if __name__ == "__main__":
    unittest.main(verbosity=1)
