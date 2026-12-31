"""Version 7.4 : ambiances, photo en fond, fenêtre détachée des platines, mode tactile, exercices d'oreille."""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_HOME = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _HOME

from app import desktop  # noqa: E402
from app.server import Server  # noqa: E402
from app.studio import Studio, UserError  # noqa: E402
from core import fond, sync  # noqa: E402
from core.config import Settings, data_dir  # noqa: E402

UI = ROOT / "app" / "ui"


class Photo(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        self.addCleanup(fond.forget)

    def photo(self, name="p.jpg", size=(3200, 1800), **k):
        y, x = np.mgrid[0:size[1], 0:size[0]]
        im = Image.fromarray(np.dstack([x * 255 // size[0], y * 255 // size[1], (x // 40 + y // 40) % 2 * 255]).astype("uint8"))
        im.save(self.d / name, **k)
        return str(self.d / name)

    def test_nette_ou_floue(self):
        sig = fond.keep(self.photo())
        self.assertRegex(sig, r"^[0-9a-f]{10}$")
        sharp = Image.open(io.BytesIO(fond.view(0, 1900)))
        self.assertEqual(sharp.size, (1920, 1080))
        soft = Image.open(io.BytesIO(fond.view(60, 3000)))
        self.assertEqual(soft.size, (1280, 720))                             # floue : une petite image suffit
        edge = lambda im: float(np.abs(np.diff(np.asarray(im.convert("RGB"))[..., 2].astype(float), axis=1)).mean())  # noqa: E731
        self.assertGreater(edge(sharp), 3 * edge(soft))
        self.assertIs(fond.view(60, 3000), fond.view(60, 2000))              # gardée en mémoire

    def test_geante_tournee_et_transparente(self):
        fond.keep(self.photo("g.jpg", (7000, 5000)))
        w, h = Image.open(fond.file()).size
        self.assertTrue(w >= 3840 and h >= 2160 and w < 7000)
        ex = Image.Exif()
        ex[274] = 6                                                          # photo de téléphone tenue debout
        fond.keep(self.photo("t.jpg", (800, 400), exif=ex))
        self.assertEqual(Image.open(fond.file()).size, (400, 800))
        Image.new("RGBA", (64, 64), (255, 0, 0, 90)).save(self.d / "a.png")
        fond.keep(str(self.d / "a.png"))
        self.assertEqual(Image.open(fond.file()).mode, "RGB")

    def test_rien_et_oubliee(self):
        self.assertIsNone(fond.view())
        fond.keep(self.photo(size=(300, 200)))
        fond.forget()
        self.assertIsNone(fond.view())

    def test_propre_a_ce_pc(self):
        self.assertTrue({"backdrop", "backdrop_dim", "touch_mode"} <= sync.LOCAL)


class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.st = Studio()
        cls.srv = Server(cls.st)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.st.close()

    def get(self, path, **h):
        return urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.srv.port}{path}", headers={"X-Token": self.srv.token, **h}), timeout=10)

    def test_la_bonne_ambiance_tout_de_suite(self):
        s = self.st.s
        for mode, skin, want in (("dark", "neon", 'data-theme="dark" data-skin="neon"'), ("light", "neon", 'data-theme="light" data-skin="clair"'),
                                 ("dark", 'x" onload="', 'data-theme="dark" data-skin="xonload"'), ("dark", "cabine", 'data-theme="dark" data-skin="cabine"')):
            s.theme_mode, s.skin = mode, skin
            with self.get("/") as r:
                self.assertIn(want, r.read().decode())
                tag = r.headers["ETag"]
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.get("/", **{"If-None-Match": tag})
            self.assertEqual(e.exception.code, 304)

    def test_fenetre_detachee(self):
        with self.get("/?vue=platines") as r:
            page = r.read().decode()
        self.assertIn('src="/m/js/dj/fenetre.js"', page)
        self.assertIn('class="solo"', page)
        mirror, table = (UI / "js/dj/miroir.js").read_bytes(), (UI / "js/dj/table.js").read_bytes()
        for path, want in (("/m/js/dj/table.js", mirror), ("/m/js/dj/vrai.js", table), ("/js/dj/table.js", table), ("/m/js/lib.js", (UI / "js/lib.js").read_bytes())):
            with self.get(path) as r:
                self.assertEqual(r.read(), want, path)
        for bad in ("/m/js/../../server.py", "/m/js/rien.js", "/js/dj/vrai.js"):
            with self.assertRaises(urllib.error.HTTPError):
                self.get(bad)

    def test_photo(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get("/fond?b=10")
        self.assertEqual(e.exception.code, 404)
        p = Path(_HOME) / "x.png"
        Image.new("RGB", (640, 360), (200, 30, 90)).save(p)
        self.assertEqual(self.st.api_backdrop(str(p))["id"], self.st.s.backdrop)
        with self.get("/fond?b=40&w=1920") as r:
            self.assertEqual(r.headers["Content-Type"], "image/jpeg")
        self.st.api_backdrop()
        self.assertEqual(self.st.s.backdrop, "")
        p.write_text("pas une image")
        with self.assertRaises(UserError):
            self.st.api_backdrop(str(p))

    def test_le_miroir_connait_toute_la_table(self):
        """Chaque commande de la page existe des deux côtés, et la fenêtre principale accepte ce que l'autre demande."""
        table, mirror, link = ((UI / f"js/dj/{n}.js").read_text(encoding="utf-8") for n in ("table", "miroir", "lien"))
        asked = set(re.findall(r'"(\w+)"', "".join(re.findall(r"\] = \[(.*?)\]\.map\((?:ask|tell)\)", mirror)))) | set(re.findall(r'now\("(\w+)"', mirror))
        may = set(re.search(r'new Set\("([\w ]+)"\.split', link).group(1).split())
        self.assertGreater(len(asked), 45)
        self.assertEqual(asked - may, set())
        for n in asked:
            self.assertRegex(table, rf"export (?:const|function|async function) {n}\b|; export const {n}\b", n)


class Ev(list):
    def __iadd__(self, f):
        self.append(f)
        return self


class Fenetre(unittest.TestCase):
    def test_deuxieme_ecran_et_retour(self):
        made, sent = [], []
        S = lambda x, y, w, h: NS(x=x, y=y, width=w, height=h)  # noqa: E731

        def create(title, url, **k):
            made.append(NS(title=title, url=url, k=k, width=k["width"], height=k["height"], x=k.get("x", 5), y=k.get("y", 6), events=NS(closing=Ev(), closed=Ev(), loaded=Ev()),
                           destroy=lambda: sent.append("fermée"), restore=lambda: None, show=lambda: sent.append("devant"), toggle_fullscreen=lambda: sent.append("plein")))
            return made[-1]
        wv = NS(create_window=create, screens=[S(0, 0, 1920, 1080), S(1920, 0, 2560, 1440)])
        d = desktop.Desktop(NS(s=Settings(), emit=lambda ev, **k: sent.append((ev, k))), NS(url="http://127.0.0.1:9/?k=a"))
        self.assertFalse(d.decks_window("platines"))                           # pas de vraie fenêtre : la page s'en occupe
        d.window = NS(x=100, y=50)
        with mock.patch.dict(sys.modules, webview=wv):
            self.assertTrue(d.decks_window("platines"))
            w = made[0]
            self.assertIn("vue=platines", w.url)
            self.assertTrue(1920 <= w.k["x"] < 1920 + 2560)
            d.decks_window("platines")
            self.assertEqual((len(made), sent.pop()), (1, "devant"))
            w.x, w.y = 2100, 200
            w.events.closing[0]()
            w.events.closed[0]()
            self.assertIsNone(d.decks)
            self.assertEqual(sent.pop(), ("relay", {"msg": {"to": "main", "k": "bye"}}))
            self.assertEqual(json.loads((data_dir() / "fenetre-platines.json").read_text())["x"], 2100)
            d.decks_window("platines")
            self.assertEqual(made[1].k["x"], 2100)                             # rouverte au même endroit
            d.decks = None
            wv.screens = [S(0, 0, 1920, 1080)]                                 # deuxième écran débranché
            d.decks_window("platines")
            self.assertNotIn("x", made[2].k)

    def test_couleur_de_la_fenetre(self):
        d = desktop.Desktop(NS(s=Settings()), NS(url=""))
        d.studio.s.skin = "vinyle"
        self.assertEqual(d.ground(), "#0e0a07")
        d.studio.s.theme_mode = "light"
        self.assertEqual(d.ground(), "#e8ebee")
        js = (UI / "js/themes.js").read_text(encoding="utf-8")
        for k, v in d.GROUND.items():                                          # mêmes couleurs des deux côtés
            self.assertRegex(js, rf'id: "{k}",[^}}]*b: "{v}"')


class Ambiances(unittest.TestCase):
    def test_chaque_ambiance_est_complete(self):
        css = (UI / "css/themes.css").read_text(encoding="utf-8")
        need = {"--bg", "--bg1", "--bg2", "--bg3", "--bg4", "--text", "--dim", "--faint", "--key", "--well", "--face", "--face2", "--screen", "--pit", "--cap0", "--cap1", "--cap2", "--cap3"}

        def lum(c):
            r = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            r = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in r]
            return 0.2126 * r[0] + 0.7152 * r[1] + 0.0722 * r[2]
        for k in desktop.Desktop.GROUND:
            m = re.search(rf'\[data-skin="{k}"\]:not\(\[data-theme="light"\]\) \{{(.*?)\n\}}', css, re.S)
            v = dict(re.findall(r"(--[\w-]+): ([^;]+);", m.group(1)))
            self.assertEqual(need - set(v), set(), k)
            for a, b, mini in (("--text", "--bg2", 12), ("--dim", "--bg1", 5.5), ("--dim", "--bg3", 4.5)):      # lisible, même le petit texte gris
                x, y = sorted((lum(v[a]), lum(v[b])), reverse=True)
                self.assertGreater((x + 0.05) / (y + 0.05), mini, f"{k} {a} sur {b}")


if __name__ == "__main__":
    unittest.main()
