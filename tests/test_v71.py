"""Version 7.1 : tonalité, grille au millième, kick, drops, pistes séparées."""
from __future__ import annotations

import hashlib
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_HOME = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _HOME

from app.server import serve  # noqa: E402
from app.studio import Studio, UserError  # noqa: E402
from core import analysis, grille, keys, kick, memo, oreille, pipeline, regles, separation, smart, structure, temps, tonalite  # noqa: E402
from core.config import META_DIR, STEMS_DIR, Settings  # noqa: E402
from core.model import ST_READY, Track  # noqa: E402
from core.pipeline import Pipeline  # noqa: E402

SR = 22050


def tone(f: float, n: int, sr: int, k: int = 6) -> np.ndarray:
    x = np.arange(n) / sr
    return sum(np.sin(2 * np.pi * f * i * x) / i ** 1.3 for i in range(1, k + 1))


def chords(prog, shift: int = 0, sr: int = 11025, rep: int = 14) -> np.ndarray:
    n = sr
    e = np.minimum(1, np.arange(n) / 200) * np.exp(-np.arange(n) / sr * 1.2)
    return np.concatenate([sum(tone(440 * 2 ** ((m + shift - 69) / 12), n, sr) for m in c) * e * 0.05 for _ in range(rep) for c in prog]).astype(np.float32)


def drums(bpm: float = 128, first: float = 0.2137, sec: float = 60, hard: bool = False) -> np.ndarray:
    """Une boucle de house : grosse caisse, claquement sur 2 et 4, charleston, et une basse à partir de la 9e mesure."""
    r = np.random.default_rng(0)
    y, p, x = np.zeros(int(sec * SR) + SR, np.float32), 60 / bpm, np.arange(int(0.3 * SR)) / SR
    boom = np.sin(2 * np.pi * (50 * x - 3 * np.exp(-x * 40))) * np.exp(-x * 9)
    if hard:
        boom = np.sign(np.sin(2 * np.pi * (50 * x - 3 * np.exp(-x * 40)))) * np.exp(-x * 5)
    clap, hat = r.normal(size=len(x)) * np.exp(-x * 22) * 0.35, r.normal(size=len(x)) * np.exp(-x * 90) * 0.12
    k = 0
    while first + k * p < sec - 0.4:
        i, j = int(round((first + k * p) * SR)), int(round((first + (k + 0.5) * p) * SR))
        y[i:i + len(x)] += boom * 0.8 + (clap if k % 4 in (1, 3) and not hard else 0)
        if not hard:
            y[j:j + len(x)] += hat
        if k >= 32 and not hard:
            m = int(p * SR * 0.9)
            y[i:i + m] += 0.12 * tone(440 * 2 ** (((33, 33, 36, 31)[k // 4 % 4] - 69) / 12), m, SR, 4) * np.exp(-np.arange(m) / SR * 2)
        k += 1
    return y[:int(sec * SR)]


BEAT = drums()


class TestKey(unittest.TestCase):
    MINOR, MAJOR = [(45, 57, 60, 64), (38, 57, 62, 65), (40, 56, 59, 64), (45, 57, 60, 64)], [(48, 60, 64, 67), (41, 60, 65, 69), (43, 59, 62, 67), (48, 60, 64, 67)]

    def test_heard(self):
        for shift in (0, 3, 7):
            pc, minor, sure = tonalite.listen(chords(self.MINOR, shift))
            self.assertEqual((pc, minor), ((9 + shift) % 12, True))
            self.assertGreater(sure, 0.6)
            pc, minor, _ = tonalite.listen(chords(self.MAJOR, shift))
            self.assertEqual((pc, minor), (shift, False))

    def test_chances_add_up(self):
        p = tonalite.scores(chords(self.MINOR, rep=4))
        self.assertEqual(len(p), 24)
        self.assertAlmostEqual(float(p.sum()), 1, places=4)

    def test_against_the_file(self):
        self.assertEqual(keys.unpack(keys.pack("Am", 0.934)), ("Am", 0.93))
        self.assertEqual(keys.unpack(""), ("", 0.0))
        self.assertEqual(keys.other("8A", "Cm:0.93"), ("Cm", 0.93))
        self.assertIsNone(keys.other("8A", "Am:0.93"))                      # la même, écrite autrement
        self.assertIsNone(keys.other("8A", "Cm:0.55"))                      # pas assez sûr pour contredire
        self.assertIsNone(keys.other("", "Cm:0.93"))

    def test_analysis_uses_it(self):
        y = np.repeat(chords(self.MINOR), 2)
        r = analysis.analyze(Path("x"), 0, True, False, audio=(y, SR))
        self.assertEqual((r["key"], r["kv"]), ("Am", tonalite.VERSION))


class TestGrid(unittest.TestCase):
    def test_to_the_millisecond(self):
        for start, tempo in ((0.23, 127.99), (0.19, 128.01)):
            t0, p, drift, ok = grille.fine_grid(BEAT, SR, start, 60 / tempo)
            self.assertAlmostEqual(t0, 0.2137, delta=0.0015)
            self.assertAlmostEqual(60 / p, 128, places=3)
            self.assertTrue(ok)
            self.assertFalse(drift)

    def test_cues_sit_on_it(self):
        cues = structure.detect_audio(BEAT, SR, 128.0)
        g = structure.grid_of(cues)
        self.assertAlmostEqual(g["pos"], 0.2137, delta=0.0015)
        self.assertEqual(g["bpm"], 128.0)
        for c in cues:
            beats = (c["pos"] - 0.2137) / (60 / 128)
            self.assertAlmostEqual(beats, round(beats), delta=0.01, msg=c)
        json.dumps(cues)

    def test_network_hears_the_first_beat(self):
        p = 60 / 128
        for wrong, fix in ((0, 0), (1, 3), (2, 2)):
            self.assertEqual(temps.judge(BEAT, SR, 0.2137 + wrong * p, p, [])["beat"], fix)
        half = temps.judge(BEAT, SR, 0.2137 + p / 2, p, [])
        self.assertEqual((half["shift"], half["beat"]), (0.5, 3))
        self.assertIsNone(temps.judge(BEAT, SR, 0.2137, p, [], stop=lambda: True))

    def test_tempo_without_a_grid(self):
        v = temps.find(BEAT, SR)
        self.assertAlmostEqual(v["bpm"], 128, delta=0.3)
        self.assertAlmostEqual(((v["first"] - 0.2137) / (240 / 128) + 0.5) % 1, 0.5, delta=0.05)
        self.assertEqual(temps.find(np.random.default_rng(1).normal(0, 0.1, SR * 40).astype(np.float32), SR)["bpm"], 0)

    def test_second_look(self):
        cues = structure.detect_audio(BEAT, SR, 128.0)
        g = structure.grid_of(cues)
        g["doubt"], g["beat"] = 1, 3                                          # deux temps à côté
        self.assertTrue(structure.unsure(cues))
        new = structure.second_look(BEAT, SR, 128.0, [dict(c) for c in cues])
        h = structure.grid_of(new)
        self.assertEqual((h["beat"], structure.unsure(new)), (1, False))
        mine = [dict(c) for c in cues] + [{"kind": "drop", "name": "Drop", "pos": 12.34, "manual": True}]
        new = structure.second_look(BEAT, SR, 128.0, mine)
        self.assertEqual(structure.grid_of(new)["beat"], 1)
        self.assertIn(12.34, [c["pos"] for c in new])                         # posé à la main : il ne bouge pas
        self.assertIsNone(structure.second_look(BEAT, SR, 128.0, [dict(c) for c in cues], stop=lambda: True))

    def test_faint_pulse(self):
        self.assertTrue(structure.faint([]))
        self.assertTrue(structure.faint([{"kind": "grid", "pos": 0, "bpm": 100, "beat": 1, "doubt": 2}]))
        self.assertFalse(structure.faint([{"kind": "grid", "pos": 0, "bpm": 100, "beat": 1}]))


class TestKick(unittest.TestCase):
    def test_round_or_saturated(self):
        g = [{"kind": "grid", "pos": 0.2137, "bpm": 128.0, "beat": 1}, {"kind": "drop", "pos": 15.2137}]
        soft, hard = (kick.measure(analysis.resample(drums(hard=h), SR, kick.SR), g) for h in (False, True))
        self.assertGreater(hard, soft + 15)
        self.assertEqual(kick.measure(np.zeros(SR), []), 0)

    def test_names(self):
        self.assertEqual([kick.kind(x) for x in (0, 10, 50, 90)], ["", "Rond", "Punchy", "Saturé"])
        row = {"kick": 90, "title": "a"}
        self.assertTrue(smart.match_rule({"f": "kick", "op": "in", "v": ["Saturé"]}, row))
        self.assertFalse(smart.match_rule({"f": "kick", "op": "in", "v": ["Rond"]}, row))
        self.assertTrue(smart.match_rule({"f": "kick", "op": "not", "v": ["Rond"]}, row))
        self.assertEqual(regles.row_of(Track(path=Path("a.mp3"), kick=70))["kick"], 70)


class TestEar(unittest.TestCase):
    def test_listens_in_the_drops(self):
        seen = []
        real = oreille.images_at
        with mock.patch.object(oreille, "images_at", side_effect=lambda y, sr, at: seen.append(np.asarray(at) / sr) or real(y, sr, at)):
            a = oreille.portrait(BEAT, SR, cues=[{"kind": "intro", "pos": 0}, {"kind": "drop", "pos": 20.0}, {"kind": "outro", "pos": 40.0}])
            b = oreille.portrait(BEAT, SR)
        self.assertEqual([len(x) for x in seen], [oreille.IN_DROPS, oreille.FEWER, oreille.EXCERPTS])
        self.assertTrue(((seen[0] > 18.9) & (seen[0] < 39.5)).all(), seen[0])
        self.assertEqual(len(a), len(b))                                      # même forme : comparable aux anciens
        va, vb = oreille._read(a)[0], oreille._read(b)[0]
        self.assertGreater(float(va @ vb), 0.9)


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.cfg = self.dir / "cfg"
        self._env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.cfg), "APPDATA": str(self.cfg)})
        self._env.start()
        self.src, self.lib = self.dir / "a trier", self.dir / "Musique"
        self.src.mkdir()
        self.lib.mkdir()
        s = Settings.load()
        s.online_lookup = s.rb_export = s.style_by_ear = s.find_voice = False
        s.source_dir, s.dest_dir = str(self.src), str(self.lib)
        s.save()
        self.s = s
        self.ev: list = []

    def tearDown(self):
        if hasattr(self, "st"):
            self.st.closing = True
            for j in list(self.st.jobs.values()):
                j.stop.set()
            self.wait(10)
        self._env.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def studio(self) -> Studio:
        self.st = Studio(self.ev.append)
        return self.st

    def wait(self, t: float = 40):
        end = time.time() + t
        while (self.st.jobs or self.st._paused) and time.time() < end:
            time.sleep(0.02)
        time.sleep(0.05)
        while self.st.jobs and time.time() < end:
            time.sleep(0.02)

    def tune(self, name: str = "Moi - Boucle.wav", y=None, d: Path | None = None) -> Path:
        p = (d or self.src) / name
        sf.write(p, BEAT if y is None else y, SR)
        return p


class TestPipeline(Case):
    def test_whole_track(self):
        p = Pipeline(self.s)
        f = self.tune()
        t = p.begin(f)
        p.listen(t)
        self.assertEqual(t.bpm, 128.0)                                        # pas 127,9
        self.assertTrue(t.key_heard and t.kick)
        self.assertEqual(keys.unpack(t.key_heard)[0], t.key)
        k = memo.audio_key(f)
        self.assertEqual(memo.get(k)["kv"], tonalite.VERSION)
        again = p.begin(f)
        with mock.patch.object(analysis, "decode", side_effect=AssertionError("réécouté")):
            p.listen(again)
        self.assertEqual((again.cues, again.kick, again.key_heard, again.bpm), (t.cues, t.kick, t.key_heard, 128.0))

    def test_old_key_is_not_trusted(self):
        p = Pipeline(self.s)
        f = self.tune()
        t = p.begin(f)
        p.listen(t)
        k = memo.audio_key(f)
        d = memo.get(k)
        self.assertTrue(p._from_memo(p.begin(f), d, k, True, True, False, True))
        d.pop("kv")
        self.assertFalse(p._from_memo(p.begin(f), d, k, True, True, False, True))
        self.assertTrue(p._from_memo(p.begin(f), d, k, False, True, False, True))         # le fichier a déjà la sienne

    def test_no_cues_are_remembered(self):
        p = Pipeline(self.s)
        f = self.tune("bruit.wav", np.random.default_rng(1).normal(0, 0.1, SR * 40).astype(np.float32))
        t = p.begin(f)
        p.listen(t)
        self.assertFalse(t.cues)
        again = p.begin(f)
        with mock.patch.object(analysis, "decode", side_effect=AssertionError("réécouté")):
            p.listen(again)

    def test_doubt_is_settled_in_the_background(self):
        p = Pipeline(self.s)
        f = self.tune()
        t = p.begin(f)
        p.listen(t)
        g = structure.grid_of(t.cues)
        g["doubt"], g["beat"] = 1, 3
        self.assertTrue(p.give_voice(t, voice=False))
        self.assertEqual((structure.grid_of(t.cues)["beat"], structure.unsure(t.cues)), (1, False))
        self.assertEqual(memo.get(memo.audio_key(f))["cues"], t.cues)
        self.assertFalse(p.give_voice(t, voice=False))                        # plus rien à faire

    def test_our_folder_is_not_music(self):
        d = self.lib / STEMS_DIR / "Moi - Boucle"
        d.mkdir(parents=True)
        self.tune("Moi - Boucle (Voix).wav", d=d)
        self.tune("Autre.wav", d=self.lib)
        self.assertEqual([Path(p).name for p, _e in pipeline.music(str(self.lib))], ["Autre.wav"])


class TestLibrary(Case):
    def ranged(self) -> Studio:
        self.tune()
        st = self.studio()
        st.api_analyze()
        self.wait()
        self.assertEqual([t.status for t in st.tracks], [ST_READY])
        st.api_apply()
        self.wait()
        self.assertEqual(len(st.lib), 1)
        return st

    def test_kept_in_the_library(self):
        st = self.ranged()
        t = st.lib[0]
        self.assertTrue(t.key_heard and t.kick)
        self.assertEqual(st.rows()[0]["kick"], t.kick)
        self.assertEqual(st.tj(t)["kick"], t.kick)

    def test_older_library_opens(self):
        st = self.ranged()
        import sqlite3
        db = self.lib / META_DIR / "library.db"
        c = sqlite3.connect(db)
        for col in ("key_heard", "kick", "stems"):
            c.execute(f"ALTER TABLE tracks DROP COLUMN {col}")
        c.commit()
        c.close()
        st.load_library()
        t = st.lib[0]
        self.assertEqual((t.key_heard, t.kick, t.stems), ("", 0, ""))
        self.assertEqual(st.api_stale()["n"], 1)
        mine = {"kind": "drop", "name": "Drop", "pos": 12.34, "manual": True}
        t.cues.append(mine)
        before = Path(t.path).read_bytes()
        st.api_library_relisten()
        self.wait()
        self.assertEqual(Path(t.path).read_bytes(), before)                    # le fichier ne change pas
        self.assertIn(mine, t.cues)
        self.assertTrue(t.key_heard and t.kick)
        self.assertEqual(st.api_stale()["n"], 0)
        self.assertEqual(st.api_library_relisten()["n"], 0)

    def test_two_keys(self):
        st = self.ranged()
        t = st.lib[0]
        t.key, t.key_heard = "Am", "Cm:0.91"
        self.assertEqual(st.tj(t)["kh"], ["5A", "Cm", 91])
        x = st.api_keys()["items"][0]
        self.assertEqual((x["cam"], x["hcam"], x["near"]), ("8A", "5A", False))
        self.assertEqual(st.api_keys_take([t.uid])["n"], 1)
        self.wait()
        t = st.lib[0]
        self.assertEqual(t.key, "Cm")
        self.assertEqual(st.api_keys()["items"], [])
        from core import tags
        self.assertEqual(tags.read_track(t.path).key, "Cm")
        t.key_heard = "Gm:0.95"
        st.api_keys_keep([t.uid])
        self.assertEqual((t.key, st.api_keys()["items"]), ("Cm", []))
        self.assertRaises(UserError, st.api_keys_take, [t.uid])
        t.key_heard = "Cm:0.31"
        self.assertTrue(st.tj(t)["kq"])


WORKER = '''
import json, sys, time, os
a = json.loads(sys.argv[1]); mode = open(os.path.join(os.path.dirname(a["model"]), "mode.txt")).read()
def say(**k): print(json.dumps(k), flush=True)
os.makedirs(a["out"], exist_ok=True)
say(step="separe", pct=0, device="carte graphique" if a["device"] == "auto" else "processeur", total=2)
if mode == "plante" and a["device"] == "auto": os._exit(5)
if mode == "erreur": say(error="ImportError : DLL load failed"); os._exit(1)
if mode == "long":
    open(os.path.join(a["out"], a["names"]["voix"] + ".part"), "w").write("x")
    time.sleep(60)
import numpy as np, soundfile as sf
y, sr = sf.read(a["src"], always_2d=True); y = np.repeat(y, 2, 1)[:, :2]
for i, (k, n) in enumerate(a["names"].items()):
    sf.write(os.path.join(a["out"], n), y * (i + 1) / 10, sr, format="FLAC" if a["fmt"] == "flac" else "MP3"); say(pct=(i + 1) / len(a["names"]), left=1)
say(done=True, device="processeur", seconds=1, dur=len(y) / sr)
'''


class TestStems(Case):
    def setUp(self):
        super().setUp()
        (self.dir / "worker.py").write_text(WORKER, encoding="utf-8")
        self._w = mock.patch.object(separation, "WORKER", self.dir / "worker.py")
        self._w.start()
        separation.folder().mkdir(parents=True)
        self.mode("bien")
        for p in (mock.patch.object(separation, "ready", return_value=True), mock.patch.object(separation, "supported", return_value=True)):
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        super().tearDown()
        self._w.stop()

    def mode(self, m: str):
        (separation.folder() / "mode.txt").write_text(m, encoding="utf-8")

    def one(self) -> tuple[Studio, Track]:
        self.tune(y=BEAT[:SR * 30])
        st = self.studio()
        st.api_analyze()
        self.wait()
        st.api_apply()
        self.wait()
        return st, st.lib[0]

    def test_five_files(self):
        st, t = self.one()
        self.assertEqual(st.api_stems_split([t.uid])["n"], 1)
        self.wait()
        t = st.lib[0]
        d = self.lib / t.stems
        self.assertEqual(t.stems, f"{STEMS_DIR}/Moi - Boucle")
        self.assertEqual(sorted(p.name for p in d.glob("*.flac")), sorted(f"Moi - Boucle ({x}).flac" for x in separation.LABELS.values()))
        from core import tags
        self.assertEqual(tags.read_track(d / "Moi - Boucle (Voix).flac").title, "Boucle (Voix)")
        x = st.stems_json(t)
        self.assertEqual([k["k"] for k in x["live"]], ["voix", "batterie", "basse", "melodie"])
        st.load_library()                                                      # retenu dans la base
        self.assertEqual(st.lib[0].stems, t.stems)
        # les quatre pistes côte à côte, dans un seul son
        srv = serve(st, 0)
        try:
            q = urllib.request.Request(f"http://127.0.0.1:{srv.port}/stems/{st.lib[0].uid}.wav", headers={"X-Token": srv.token, "Range": "bytes=0-43"})
            with urllib.request.urlopen(q) as r:
                head = r.read()
                self.assertEqual((r.status, int.from_bytes(head[22:24], "little"), int.from_bytes(head[32:34], "little")), (206, 8, 16))
            a = 44 + 16 * 5000
            q = urllib.request.Request(f"http://127.0.0.1:{srv.port}/stems/{st.lib[0].uid}.wav", headers={"X-Token": srv.token, "Range": f"bytes={a}-{a + 16 * 3000 - 1}"})
            with urllib.request.urlopen(q) as r:
                y = np.frombuffer(r.read(), "<i2").reshape(-1, 8).astype(float)
            self.assertEqual(len(y), 3000)
            g = [np.abs(y[:, 2 * i]).sum() for i in range(4)]                  # voix ×1, batterie ×3, basse ×4, mélodie ×5
            self.assertAlmostEqual(g[1] / g[0], 3, delta=0.1)
            self.assertAlmostEqual(g[3] / g[0], 5, delta=0.15)
        finally:
            srv.shutdown()
        self.assertEqual(st.api_stems_delete(st.lib[0].uid)["n"], 5)
        self.assertFalse(d.exists())
        self.assertTrue(Path(st.lib[0].path).exists())
        self.assertIsNone(st.detail(st.lib[0])["stems"])

    def test_voice_and_instrumental_only(self):
        st, t = self.one()
        st.api_stems_split([t.uid], ["voix", "instrumental"], "mp3")
        self.wait()
        x = st.stems_json(st.lib[0])
        self.assertEqual([k["k"] for k in x["live"]], ["voix", "instrumental"])
        self.assertTrue(x["files"][0]["name"].endswith(".mp3"))
        self.assertEqual((st.s.stems_kinds, st.s.stems_format), (["voix", "instrumental"], "mp3"))
        st.api_stems_split([t.uid], ["batterie"], "mp3")                      # on en ajoute une : les autres restent
        self.wait()
        self.assertEqual(len(st.stems_json(st.lib[0])["files"]), 3)
        (self.lib / st.lib[0].stems / x["files"][1]["name"]).unlink()          # effacé à la main
        self.assertEqual(st.stems_json(st.lib[0])["live"], [])

    def test_graphics_card_crash(self):
        st, t = self.one()
        self.mode("plante")
        st.api_stems_split([t.uid])
        self.wait()
        self.assertTrue(st.lib[0].stems)                                       # recommencé tout seul sur le processeur
        self.assertEqual(separation._device(), "cpu")

    def test_missing_part_of_windows(self):
        st, t = self.one()
        self.mode("erreur")
        st.api_stems_split([t.uid])
        self.wait()
        self.assertFalse(st.lib[0].stems)
        self.assertTrue(any(e["ev"] == "redist" for e in self.ev))

    def test_stop(self):
        st, t = self.one()
        self.mode("long")
        st.api_stems_split([t.uid])
        end = time.time() + 15
        while not st._split_now.get("device") and not list(self.lib.rglob("*.part")) and time.time() < end:
            time.sleep(0.05)
        t0 = time.time()
        st.api_stems_stop(t.uid)
        self.wait()
        self.assertLess(time.time() - t0, 5)
        self.assertEqual(list(self.lib.rglob("*.part")), [])
        self.assertFalse(st.lib[0].stems)
        self.assertNotIn("separer", st.jobs)

    def test_nothing_to_split(self):
        st, _t = self.one()
        self.assertRaises(UserError, st.api_stems_split, [999])
        self.assertRaises(UserError, st.api_stems_split, [st.lib[0].uid], ["rien"])


class TestDownload(Case):
    def serve(self, data: bytes, cut: int = 0, ranges: bool = True) -> str:
        """Petit site : coupe la première connexion après `cut` octets."""
        state = {"n": 0, "asked": []}

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                state["n"] += 1
                r = self.headers.get("Range")
                state["asked"].append(r)
                a = int(r[6:-1]) if r and ranges else 0
                self.send_response(206 if a else 200)
                self.send_header("Content-Length", str(len(data) - a))
                self.end_headers()
                self.wfile.write(data[a:a + cut] if cut and state["n"] == 1 else data[a:])

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        self.state = state
        return f"http://127.0.0.1:{srv.server_port}/x"

    def test_resumes(self):
        data = os.urandom(3_000_000)
        part = {"name": "x.bin", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "url": self.serve(data, cut=1_200_000)}
        separation.folder().mkdir(parents=True)
        seen = []
        with mock.patch.object(threading.Event, "wait", return_value=False):
            p = separation._get(part, seen.append, threading.Event())
        self.assertEqual(p.read_bytes(), data)
        self.assertEqual(self.state["asked"][0], None)
        self.assertTrue(self.state["asked"][1].startswith("bytes="))
        self.assertEqual(seen[-1], len(data))

    def test_wrong_file_is_never_kept(self):
        data = os.urandom(200_000)
        part = {"name": "x.bin", "size": len(data), "sha256": "0" * 64, "url": self.serve(data)}
        separation.folder().mkdir(parents=True)
        with mock.patch.object(threading.Event, "wait", return_value=False):
            self.assertRaises(separation.CannotSplit, separation._get, part, lambda n: None, threading.Event())
        self.assertEqual([p.name for p in separation.folder().iterdir()], [])

    def test_names_fit_windows(self):
        d, base = separation.place(Path("C:/Musique"), "Un artiste, un autre", "Titre : très / long ? " * 20)
        self.assertLessEqual(len(base), 90)
        self.assertFalse(set(base) & set('<>:"/\\|?*'))
        self.assertEqual(d.parent.name, STEMS_DIR)


class TestFiles(unittest.TestCase):
    def test_licences(self):
        for n in ("tonalite", "temps", "separation"):
            self.assertIn("MIT License", (ROOT / "core" / f"{n}-LICENCE.txt").read_text(encoding="utf-8"))

    def test_news(self):
        d = json.loads((ROOT / "app" / "nouveautes.json").read_text(encoding="utf-8"))
        icons = (ROOT / "app/ui/js/lib.js").read_text(encoding="utf-8")
        for ic, title, text in d["7.1.0"]["points"]:
            self.assertIn(f'{ic}: "', icons)
            self.assertTrue(title and text)


if __name__ == "__main__":
    unittest.main()
