"""Tests 6.3 : le PC respire, les pannes rares, et les fichiers de l'interface."""
import json
import re
import struct
import sys
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import calme, mixer                                             # noqa: E402
from core.config import ACCENT, Settings                                  # noqa: E402
from core.library import Library                                          # noqa: E402
from test_v6 import Temp                                                  # noqa: E402
import test_v62                                                           # noqa: E402

UI = Path(__file__).resolve().parent.parent / "app" / "ui"


class TestCalm(unittest.TestCase):
    def test_leaves_cores_free(self):
        for cores, ram, many in ((1, 4, 2), (2, 8, 2), (4, 4, 3), (4, 16, 3), (8, 16, 6), (16, 8, 8), (32, 64, 12)):
            with mock.patch("os.cpu_count", return_value=cores), mock.patch.object(calme, "ram_gb", return_value=ram):
                self.assertEqual(calme.many(), many, (cores, ram))
                self.assertLessEqual(calme.few(), max(1, cores // 2))
                self.assertIn(calme.few(), (1, 2, 3, 4))

    def test_priority_comes_back(self):
        seen = []
        with mock.patch.object(calme, "_priority", side_effect=seen.append):
            with calme.quiet():
                with calme.quiet():                                        # deux travaux en même temps
                    pass
                self.assertEqual(seen, [calme.BELOW])
            self.assertEqual(seen, [calme.BELOW, calme.NORMAL])
            with self.assertRaises(ValueError), calme.quiet():
                raise ValueError
            self.assertEqual(seen[-1], calme.NORMAL)

    def test_ram_is_plausible(self):
        self.assertTrue(0.2 < calme.ram_gb() < 4096)


class TestSettings(Temp):
    def load(self, **data):
        p = Settings.path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data), encoding="utf-8")
        return Settings.load()

    def test_from_6_2(self):
        s = self.load(settings_version=8, accent="#ff7a1a", animations=True)
        self.assertEqual((s.accent, s.anim_mode), (ACCENT, "auto"))
        s = self.load(settings_version=8, accent="#22cc88", animations=False, theme_mode="light")
        self.assertEqual((s.accent, s.anim_mode, s.theme_mode), ("#22cc88", "off", "dark"))   # une couleur choisie reste
        self.assertEqual(self.load(settings_version=9, theme_mode="light").theme_mode, "light")
        s = self.load(settings_version=9, accent="#ff7a1a", anim_mode="lite")
        self.assertEqual((s.accent, s.anim_mode), ("#ff7a1a", "lite"))     # rechoisie depuis : on n'y touche plus
        self.assertEqual(self.load(settings_version=9, anim_mode="vite").anim_mode, "auto")


class TestLibrary(Temp):
    def test_a_file_moved_onto_itself_keeps_its_row(self):
        root = self.dir / "Musique"
        root.mkdir(parents=True, exist_ok=True)
        lib = Library(root)
        t = self.track("Musique/Techno/A - B.wav", title="B", artist="A", genre="Techno")
        lib.upsert(t, t.path)
        self.assertEqual(len(lib.all()), 1)
        lib.move_entry(t.path, t.path)
        self.assertEqual(len(lib.all()), 1)


class Base(test_v62.TestStudio):                                           # même studio de départ, pas les mêmes tests
    def sort_all(self):
        self.st.api_confirm([t.uid for t in self.st.tracks])
        self.st.api_apply()
        self.wait()


for _n in [n for n in dir(Base) if n.startswith("test_")]:
    setattr(Base, _n, None)


class TestStudio(Base):
    def test_same_names_reorganised_twice(self):
        self.sort_all()
        for t in list(self.st.lib):                                        # trois fichiers différents, puis le même nom
            self.st.api_edit([t.uid], {"title": "Pareil", "artist": "Ana", "genre": "Trance"})
            self.wait()
        n = len(self.st.lib)
        self.assertEqual((n, len({t.path for t in self.st.lib})), (3, 3))
        for by in ("artist", "style", "artist"):
            self.st.api_settings_set({"sort_by": by})
            self.st.api_reorg_apply()
            self.wait()
            self.assertEqual(self.st.api_reorg_preview()["n"], 0)          # rien à refaire : personne ne se pousse
            self.st.load_library()
            self.assertEqual(len(self.st.lib), n)
            self.assertTrue(all(t.path.exists() for t in self.st.lib))

    def test_stop_right_after_start(self):
        for _ in range(60):
            self.st.start("essai", "Essai", lambda job: job.stop.wait(5))
            self.st.cancel("essai", 5)
            self.assertNotIn("essai", self.st.jobs)
        done = []
        self.st.start("essai", "Essai", lambda job: done.append(self.st.cancel("essai", 5)))   # une tâche qui s'arrête elle-même
        self.wait()
        self.assertEqual(done, [None])

    def test_plays_on_after_the_list_is_cleared(self):
        t = self.st.tracks[0]
        self.st.api_clear()
        self.assertFalse(self.st.tracks)
        self.assertEqual(self.st.audio_path(t.uid), t.path)
        self.assertIsNone(self.st.audio_path(999999))

    def test_the_mix_you_hear_is_never_forgotten(self):
        for i in range(10):
            self.st._shelve("mixes", f"m{i}", i + 1, 3)
            if i == 2:
                self.assertEqual(self.st.heard("mixes", "m2"), 3)
        self.assertEqual(sorted(self.st.mixes), ["m2", "m7", "m8", "m9"])
        self.assertIsNone(self.st.heard("mixes", "m5"))

    def test_mix_survives_a_reorganisation(self):
        self.sort_all()
        plan = self.st.api_mix_plan([t.uid for t in self.st.lib])
        m = self.st.mixes[plan["id"]]
        self.wait()
        m._cache.clear()
        before = [t.path for t in self.st.lib]
        self.st.api_settings_set({"sort_by": "artist"})
        self.st.api_reorg_apply()
        self.wait()
        self.assertFalse(any(p.exists() for p in before))
        for k in range(0, int(m.length / mixer.SR) - 1, 10):
            self.assertGreater(float(np.abs(m.read(k * mixer.SR, (k + 1) * mixer.SR)).max()), 0.01, k)

    def test_small_waves_in_one_go(self):
        from app.server import serve
        srv = serve(self.st, 0)
        try:
            u = [t.uid for t in self.st.tracks]
            q = urllib.request.Request(f"http://127.0.0.1:{srv.port}/minis?n=64&u={u[0]},999999,{u[1]}", headers={"X-Token": srv.token})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(q, timeout=10) as r:
                raw = r.read()
            out, i = [], 0
            while i < len(raw):
                n = struct.unpack_from("<I", raw, i)[0]
                out.append(raw[i + 4:i + 4 + n])
                i += 4 + n
            self.assertEqual([bool(x) for x in out], [True, False, True])
            self.assertEqual(out[0], self.st.wave_bytes(u[0], 64))
        finally:
            srv.shutdown()

    def test_many_at_once_leaves_nothing_behind(self):
        from app.studio import UserError
        errors = []

        def poke(k):
            try:
                for i in range(12):
                    t = self.st.tracks[(k + i) % 3]
                    self.st.api_edit([t.uid], {"rating": i % 6})
                    self.st.api_detail(t.uid)
                    self.st.wave_bytes(t.uid, 64)
            except UserError:                                              # « Attends la fin… » : poli, rien de cassé
                pass
            except Exception as e:                                         # noqa: BLE001
                errors.append(e)
        ts = [threading.Thread(target=poke, args=(k,)) for k in range(6)]
        for t in ts:
            t.start()
        self.st.api_apply()
        for t in ts:
            t.join(30)
        self.wait()
        self.assertEqual(errors, [])
        self.assertFalse(self.st.jobs)
        self.assertTrue(all(t.path.exists() for t in self.st.lib))


class TestInterface(unittest.TestCase):
    """Petites fautes qui casseraient une page : icône inconnue, fichier absent, police oubliée."""
    def setUp(self):
        self.js = {p: p.read_text(encoding="utf-8") for p in UI.glob("js/**/*.js")}

    def test_every_icon_exists(self):
        lib = self.js[UI / "js" / "lib.js"]
        block = lib[lib.index("const I = {"):lib.index("const SOLID")]
        known = set(re.findall(r"(\w+): \"M", block))
        self.assertGreater(len(known), 40)
        for p, src in self.js.items():
            for name in re.findall(r"\bicon\(\"(\w+)\"", src) + re.findall(r"\bicon: \"(\w+)\"", src):
                self.assertIn(name, known, p.name)

    def test_imports_and_names(self):
        exports = {p: set(re.findall(r"export (?:async )?(?:const|let|function\*?|class) ([\w$]+)", s)) |
                   {x.split(" as ")[-1].strip() for m in re.findall(r"export \{([^}]*)\}", s) for x in m.split(",")} for p, s in self.js.items()}
        for p, src in self.js.items():
            for names, rel in re.findall(r"import \{([^}]*)\} from \"([^\"]+)\"", src):
                f = (p.parent / rel).resolve()
                self.assertTrue(f.exists(), f"{p.name} → {rel}")
                for n in (x.split(" as ")[0].strip() for x in names.split(",")):
                    if n:
                        self.assertIn(n, exports[f], f"{p.name} → {rel}")

    def test_fonts_and_colours(self):
        css, html = (UI / "css" / "app.css").read_text(encoding="utf-8"), (UI / "index.html").read_text(encoding="utf-8")
        for f in re.findall(r"url\(\"?(/fonts/[^\")]+)", css) + re.findall(r"href=\"(/fonts/[^\"]+)", html):
            self.assertTrue((UI / f.lstrip("/")).exists(), f)
        for heavy, most in (("backdrop-filter", 0), ("view-transition", 0), ("will-change", 5)):   # ce qui faisait ramer
            self.assertLessEqual(css.count(heavy), most, heavy)
        used, known = set(re.findall(r"var\((--[\w-]+)\)", css)), set(re.findall(r"(--[\w-]+)\s*:", css))
        known |= {v for s in self.js.values() for v in re.findall(r"[\"'`](--[\w-]+)[\"'`]", s)}
        self.assertEqual(used - known, set())


if __name__ == "__main__":
    unittest.main()
