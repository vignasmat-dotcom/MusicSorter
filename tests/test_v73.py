"""Version 7.3 : les deux platines, les contrôleurs, le son brut servi aux platines, les repères sur les pads."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_HOME = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _HOME

from app import desktop  # noqa: E402
from app.server import Server  # noqa: E402
from app.studio import Studio  # noqa: E402
from core import ampoules as A, structure  # noqa: E402
from core.config import Settings  # noqa: E402

UI = ROOT / "app" / "ui" / "js"


class Moteur(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node n'est pas là")
    def test_moteur_des_platines(self):
        r = subprocess.run(["node", str(ROOT / "tests" / "platines.mjs")], capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class Pads(unittest.TestCase):
    CUES = [{"kind": "grid", "pos": 0.0, "bpm": 120.0, "beat": 1}, {"kind": "intro", "name": "Intro", "pos": 0.0}, {"kind": "drop", "name": "Drop", "pos": 32.0}]

    def test_un_repere_pose_garde_sa_lettre(self):
        c = structure.place(self.CUES, "custom", 40.02, slot=5)
        m = {x["Num"]: float(x["Start"]) for x in structure.rekordbox_marks(c) if x["Num"] != "-1"}
        self.assertEqual(m, {"0": 0.0, "1": 32.0, "5": 40.0})
        c = structure.place(c, "custom", 48.0, slot=5)                       # un autre au même endroit du clavier : il prend la place
        self.assertEqual([x["pos"] for x in c if x.get("slot") == 5], [48.0])
        m = {x["Num"]: float(x["Start"]) for x in structure.rekordbox_marks(c) if x["Num"] != "-1"}
        self.assertEqual(m["5"], 48.0)
        self.assertEqual(len(m), 4)

    def test_neuf_reperes_huit_pads(self):
        c = self.CUES
        for i in range(8):
            c = structure.place(c, "custom", 50.0 + 4 * i)
        nums = [int(x["Num"]) for x in structure.rekordbox_marks(c) if x["Num"] != "-1"]
        self.assertEqual(sorted(nums), list(range(8)))


class Lampes(unittest.TestCase):
    def test_une_platine_acceleree(self):
        s = A.Show([], "", "tout", "neon", 100, 0.2, on_change=lambda: None)
        s.follow(A.Score.of_track(200, [{"kind": "grid", "pos": 0, "bpm": 120, "beat": 1}, {"kind": "drop", "pos": 8}]), 10.0, True, [], 1.5)
        s.at -= 2                                                              # deux secondes plus tard
        self.assertAlmostEqual(s.now(), 10 + (2 - 0.2) * 1.5, delta=0.05)
        s.follow(None, 10.0, True, None, 0)
        self.assertEqual(s.rate, 1.0)
        s.sock.close()


class Autorisations(unittest.TestCase):
    """La fenêtre répond aux demandes de notre page, et d'elle seule."""

    def test_page_a_nous_seulement(self):
        class Ev(list):
            def __iadd__(self, f):
                self.append(f)
                return self
        done, asked = Ev(), Ev()
        core = NS(PermissionRequested=asked, Profile=NS(SetPermissionStateAsync=lambda *a: got.append(a)))
        got: list = []
        kinds = NS(MidiSystemExclusiveMessages="midi", Autoplay="auto", Microphone="micro")
        mod = NS(CoreWebView2PermissionState=NS(Allow="oui"), CoreWebView2PermissionKind=kinds)
        d = desktop.Desktop(None, NS(url="http://127.0.0.1:51234/?k=abc"))
        d.window = NS(native=NS(browser=NS(webview=NS(CoreWebView2InitializationCompleted=done))))
        was, desktop.WIN = desktop.WIN, True
        sys.modules["Microsoft"] = sys.modules["Microsoft.Web"] = sys.modules["Microsoft.Web.WebView2"] = NS()
        sys.modules["Microsoft.Web.WebView2.Core"] = mod
        try:
            d._permissions()
            done[0](NS(CoreWebView2=core), NS(IsSuccess=True))
            self.assertEqual({a[1] for a in got}, {"http://127.0.0.1:51234"})
            self.assertEqual({a[0] for a in got}, {"midi", "auto", "micro"})
            for uri, kind, want in (("http://127.0.0.1:51234/", "MidiSystemExclusiveMessages", "oui"), ("http://127.0.0.1:51234/", "Geolocation", None),
                                    ("https://www.youtube.com/", "Microphone", None), ("http://127.0.0.1:512345/", "Microphone", None)):
                a = NS(Uri=uri, PermissionKind=kind, State=None)
                asked[0](None, a)
                self.assertEqual(a.State, want, uri + kind)
        finally:
            desktop.WIN = was
            for k in [k for k in sys.modules if k.startswith("Microsoft")]:
                del sys.modules[k]


class Son(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Path(tempfile.mkdtemp())
        (cls.d / "Dl").mkdir()
        r = np.random.default_rng(3)
        cls.x = (r.normal(size=(44100 * 5, 2)) * 0.1).clip(-1, 1).astype(np.float32)
        sf.write(cls.d / "Dl" / "Artiste - Titre.flac", cls.x, 44100, subtype="PCM_16")
        sf.write(cls.d / "Dl" / "Mono - Seul.wav", cls.x[:, 0], 48000, subtype="PCM_16")
        s = Settings.load()
        s.source_dir, s.dest_dir, s.online_lookup, s.fetch_covers, s.find_voice, s.style_by_ear = str(cls.d / "Dl"), str(cls.d / "Bib"), False, False, False, False
        s.save()
        cls.st = Studio()
        cls.srv = Server(cls.st)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.st.api_analyze()
        end = time.time() + 60
        while cls.st.jobs and time.time() < end:
            time.sleep(0.03)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.st.close()
        shutil.rmtree(cls.d, ignore_errors=True)

    def get(self, path):
        q = urllib.request.Request(f"http://127.0.0.1:{self.srv.port}{path}", headers={"X-Token": self.srv.token})
        return urllib.request.urlopen(q, timeout=20)

    def of(self, name):
        return next(t for t in self.st.tracks if name in t.path.name)

    def test_le_son_exact(self):
        t = self.of("Titre")
        with self.get(f"/pcm/{t.uid}") as r:
            raw = np.frombuffer(r.read(), dtype="<i2").reshape(-1, 2)
            self.assertEqual((r.headers["X-Rate"], r.headers["X-Channels"]), ("44100", "2"))
        want = sf.read(self.d / "Dl" / "Artiste - Titre.flac", dtype="int16")[0]
        self.assertEqual(len(raw), len(want))
        self.assertLessEqual(int(np.abs(raw.astype(int) - want.astype(int)).max()), 1)

    def test_mono_et_autre_frequence(self):
        t = self.of("Seul")
        with self.get(f"/pcm/{t.uid}") as r:
            raw = np.frombuffer(r.read(), dtype="<i2").reshape(-1, 2)
            self.assertEqual(r.headers["X-Rate"], "48000")
        self.assertEqual(len(raw), 44100 * 5)
        self.assertTrue((raw[:, 0] == raw[:, 1]).all())

    def test_inconnu(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get("/pcm/999999")
        self.assertEqual(e.exception.code, 404)

    def test_grille_a_la_main(self):
        t = self.of("Titre")
        t.bpm, t.cues = 120.0, [{"kind": "grid", "pos": 0.1, "bpm": 120.0, "beat": 1}, {"kind": "drop", "pos": 4.1}]
        g = self.st.api_grid(t.uid, 6.25)["grid"]
        self.assertAlmostEqual(g["pos"], 0.25)
        self.assertEqual((g["bpm"], g["beat"]), (120.0, 1))
        r = self.st.api_cues(t.uid, "add", "custom", 2.26, slot=6)
        mine = next(c for c in r["cues"] if c.get("slot") == 6)
        self.assertAlmostEqual(mine["pos"], 2.25)


class Page(unittest.TestCase):
    """Les fichiers des platines : tous là, et aucun nom de marque sur les dessins."""

    def test_fichiers(self):
        for f in ("moteur", "effets", "coups", "chargeur", "sons", "boutons", "table", "dehors", "controleurs", "gestes", "midi", "antenne"):
            self.assertTrue((UI / "dj" / f"{f}.js").exists(), f)
        page = (UI / "pages" / "platines.js").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"pioneer|alphatheta|rekordbox™", page, re.I))


if __name__ == "__main__":
    unittest.main()
