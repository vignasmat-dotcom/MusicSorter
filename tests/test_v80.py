"""Version 8.0 : le style « Couleur » dans tout le logiciel, et la page d'accueil."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from collections import Counter
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_HOME = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _HOME
os.environ["HOME"] = os.environ["USERPROFILE"] = _HOME

from app import desktop  # noqa: E402
from app.server import Server  # noqa: E402
from app.studio import Studio  # noqa: E402
from core import ecoutes, sets  # noqa: E402
from core.config import SETTINGS_VERSION, Settings  # noqa: E402
from core.model import Track  # noqa: E402

UI = ROOT / "app" / "ui"


class Accueil(unittest.TestCase):
    def setUp(self):
        self.st = Studio()

    def tearDown(self):
        self.st.close()

    def test_une_bibliotheque_vide(self):
        self.assertEqual(self.st.api_home(), {"last": 0, "fresh": [], "never": 0, "mix": None, "sets": 0})

    def test_le_dernier_ecoute_les_derniers_arrives_et_les_oublies(self):
        lib = []
        for i in range(20):
            t = Track(path=Path(_HOME) / f"{i}.mp3", uid=-(i + 1), artist=f"Artiste {i}", title=f"Titre {i}")
            t._added = f"2026-12-{i + 1:02d}T10:00:00"
            lib.append(t)
        self.st.lib = lib
        plays = ecoutes.get()
        for at, t in ((2000, lib[7]), (1000, lib[3])):                          # le 7 a été écouté après le 3
            plays.note(t.artist, t.title, 60, True, now=1_700_000_000 + at)
        d = self.st.api_home()
        self.assertEqual(d["last"], lib[7].uid)
        self.assertEqual(d["fresh"], [t.uid for t in reversed(lib)][:12])
        self.assertEqual(d["never"], 18)

    def test_le_dernier_mix(self):
        s = sets.get()
        keep = list(s.items)
        try:
            s.items[:] = []
            self.assertIsNone(self.st.api_home()["mix"])
        finally:
            s.items[:] = keep


class Couleurs(unittest.TestCase):
    def test_la_robe_se_souvient_et_se_mefie(self):
        st = Studio()
        try:
            self.assertEqual(st.robe(), {})
            st.ui["robe"] = {"--t-sol": "#112233", "--i-vif": "#abcdef", "--w-hi": "#ffffff", "--t-sol;x": "#000000", "--t-encre": "red", "autre": "#000000", "--t-fond": '#000000"><script>'}
            self.assertEqual(st.robe(), {"--t-sol": "#112233", "--i-vif": "#abcdef", "--w-hi": "#ffffff"})      # rien d'autre ne va dans la page
            st.ui["robe"] = "n'importe quoi"
            self.assertEqual(st.robe(), {})
        finally:
            st.close()

    def test_la_page_s_ouvre_dans_ses_couleurs(self):
        st = Studio()
        srv = Server(st)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def page(**h):
                return urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.port}/", headers={"X-Token": srv.token, **h}), timeout=10)
            with page() as r:
                html, tag = r.read().decode(), r.headers["ETag"]
            self.assertIn('data-theme="light" data-skin="couleur"', html)
            st.ui["robe"] = {"--t-sol": "#0a5cc4"}
            with page(**{"If-None-Match": tag}) as r:                               # une autre couleur : la page en cache ne sert plus
                self.assertEqual(r.status, 200)
                self.assertIn('style="--t-sol:#0a5cc4"', r.read().decode())
            st.s.theme_mode = "dark"
            with page() as r:
                self.assertIn('data-theme="dark" data-skin="couleur"', r.read().decode())
        finally:
            srv.shutdown()
            srv.server_close()
            st.close()

    def test_la_barre_de_titre(self):
        seen = []
        d = desktop.Desktop(NS(s=Settings(), robe=dict), NS(url=""))
        d._bar = lambda w, bg: seen.append((w, bg))
        d.window, d.decks = "fenêtre", "platines"
        with mock.patch.object(desktop, "WIN", True):
            d.theme("#0a5cc4")
        self.assertEqual({bg for _, bg in seen}, {"#0a5cc4"})
        self.assertTrue({"fenêtre", "platines"} <= {w for w, _ in seen})

    @unittest.skipUnless(shutil.which("node"), "sans Node")
    def test_tout_se_lit(self):
        r = subprocess.run(["node", str(ROOT / "tests" / "teintes.mjs")], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, "\n".join(x for x in r.stdout.splitlines() if not x.startswith("ok")) + r.stderr[-400:])


class Reglages(unittest.TestCase):
    def load(self, **data):
        p = Settings.path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data), encoding="utf-8")
        try:
            return Settings.load()
        finally:
            p.unlink()

    def test_le_nouveau_style_une_seule_fois(self):
        s = self.load(settings_version=9, skin="neon", theme_mode="dark", accent="#22cc88", dest_dir="/x")
        self.assertEqual((s.skin, s.theme_mode, s.tint, s.accent, s.dest_dir, s.settings_version), ("couleur", "light", "", "#22cc88", "/x", SETTINGS_VERSION))
        s = self.load(settings_version=SETTINGS_VERSION, skin="neon", theme_mode="dark", tint="#ffd02e")                  # choisi depuis : on n'y touche plus
        self.assertEqual((s.skin, s.theme_mode, s.tint), ("neon", "dark", "#ffd02e"))
        self.assertEqual((Settings().skin, Settings().theme_mode), ("couleur", "light"))


class Interface(unittest.TestCase):
    def test_noms_uniques(self):
        """Deux morceaux de Studio ne peuvent pas avoir une méthode du même nom : l'une cacherait l'autre."""
        seen = Counter(n for c in Studio.__mro__ if c.__module__.startswith("app.") for n, v in vars(c).items() if callable(v) and not n.startswith("__"))
        self.assertEqual([n for n, k in seen.items() if k > 1], [])

    def test_polices_et_pages(self):
        css, html, main = (UI / "css/couleur.css").read_text(encoding="utf-8"), (UI / "index.html").read_text(encoding="utf-8"), (UI / "js/main.js").read_text(encoding="utf-8")
        named = set(re.findall(r"/fonts/([\w-]+\.woff2)", css + html))
        self.assertEqual(named, {p.name for p in (UI / "fonts").glob("*.woff2")})         # ni police manquante, ni police pour rien
        for who in ("Anybody", "Hanken Grotesk"):
            self.assertIn(who, (UI / "fonts/LICENCES.txt").read_text(encoding="utf-8"))
        self.assertRegex(main, r"accueil")
        for sheet in re.findall(r'href="/(css/[\w-]+\.css)', html):
            self.assertTrue((UI / sheet).exists(), sheet)

    def test_toutes_les_teintes_partout(self):
        """Chaque variable --t-… du style existe aussi dans sa version inversée (menus, fenêtres, messages)."""
        css, js = (UI / "css/couleur.css").read_text(encoding="utf-8"), (UI / "js/teinte.js").read_text(encoding="utf-8")
        body = js[js.index("export function dress"):]
        for side, name in (("t", "V"), ("i", "I")):
            given = set(re.findall(r"(?:[{,]\s*)([a-z]+)(?=[:,\s}])", re.search(rf"\b{name} = \{{(.*?)\}}[,;]", body, re.S).expand(r",\1")))
            asked = set(re.findall(rf"var\(--{side}-([a-z]+)\)", css))
            self.assertEqual(asked - given, set(), side)


if __name__ == "__main__":
    unittest.main()
