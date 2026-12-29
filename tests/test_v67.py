"""Version 6.7 : MusicSorter installé, et ses mises à jour."""
from __future__ import annotations

import hashlib
import http.server
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("XDG_CONFIG_HOME", tempfile.mkdtemp())

from app.studio import Studio, UserError  # noqa: E402
from core import majour  # noqa: E402
from core.config import VERSION  # noqa: E402

NEXT = "99.1.0"


def start_script(root: Path):
    """outils/windows/demarrage.py, comme s'il était dans ce dossier d'installation."""
    f = root / "demarrage.py"
    f.write_bytes((ROOT / "outils" / "windows" / "demarrage.py").read_bytes())
    spec = importlib.util.spec_from_file_location("demarrage", f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.root = self.dir / "Programs" / "MusicSorter"
        (self.root / "moteur").mkdir(parents=True)
        (self.root / "moteur" / "moteur.json").write_text('{"moteur": 1}')
        self.version(VERSION, ok=True)
        self.env = mock.patch.dict(os.environ, {"MUSICSORTER_RACINE": str(self.root), "XDG_CONFIG_HOME": str(self.dir / "cfg"), "APPDATA": str(self.dir / "cfg")})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def version(self, v: str, ok: bool = False) -> Path:
        d = self.root / "versions" / v
        d.mkdir(parents=True)
        (d / "musicsorter.py").write_text("")
        (d / "maj.json").write_text(json.dumps({"app": "MusicSorter", "version": v, "fichiers": {}}))
        if ok:
            (d / "ok").write_text("")
        return d

    def pack(self, v: str = NEXT, extra: dict | None = None, engine: int = 1, spoil: str = "", **over) -> Path:
        files = {"musicsorter.py": b"print('nouveau')", "core/a.py": b"x = 1", "racine/demarrage.py": b"# nouveau demarrage\n", **(extra or {})}
        sheet = {"app": "MusicSorter", "version": v, "moteur": engine, "nouveautes": {"titre": "T", "points": [["bolt", "A", "B"]]},
                 "fichiers": {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}, **over}
        p = self.dir / f"MusicSorter-{v}.msmaj"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("maj.json", json.dumps(sheet))
            for n, b in files.items():
                z.writestr(n, b"autre chose" if n == spoil else b)
        return p


class TestInstall(Case):
    def test_beside_the_running_one(self):
        (self.root / "demarrage.py").write_text("# ancien")
        self.assertEqual(majour.install(self.pack()), NEXT)
        d = self.root / "versions" / NEXT
        self.assertEqual((d / "core" / "a.py").read_text(), "x = 1")
        self.assertEqual((self.root / "demarrage.py").read_text(), "# nouveau demarrage\n")
        self.assertTrue((self.root / "versions" / VERSION / "musicsorter.py").exists())
        self.assertEqual(majour.waiting(), NEXT)
        self.assertEqual(majour.install(self.pack()), NEXT)               # deux fois de suite : pas de souci

    def test_refused_files(self):
        def no(p, why):
            with self.assertRaisesRegex(majour.BadUpdate, why):
                majour.install(p)
            self.assertEqual(sorted(x.name for x in (self.root / "versions").iterdir()), [VERSION])
        no(self.pack(spoil="core/a.py"), "abîmée")
        no(self.pack(extra={"../../dehors.py": b"x"}), "interdit")
        no(self.pack(extra={"C:\\Windows\\x.dll": b"x"}), "interdit")
        no(self.pack(v=VERSION), "déjà")
        no(self.pack(v="1.0.0"), "plus ancienne")
        no(self.pack(engine=2), "installateur")
        no(self.pack(app="AutreChose"), "pas une mise à jour")
        no(self.pack(fichiers={"musicsorter.py": "0" * 64}), "incomplète")
        short = self.dir / "coupe.msmaj"
        short.write_bytes(self.pack().read_bytes()[:200])
        no(short, "abîmé")
        text = self.dir / "texte.msmaj"
        text.write_text("bonjour")
        no(text, "abîmé")
        self.assertFalse((self.dir / "dehors.py").exists())

    def test_not_installed(self):
        with mock.patch.dict(os.environ, {"MUSICSORTER_RACINE": ""}):
            self.assertIsNone(majour.root())
            with self.assertRaisesRegex(majour.BadUpdate, "installateur"):
                majour.install(self.pack())
            majour.confirm()

    def test_going_back(self):
        with self.assertRaises(majour.BadUpdate):
            majour.go_back()
        self.version("0.8.0")                                             # jamais démarrée : ce n'est pas une version où revenir
        self.version("0.7.0", ok=True)
        self.assertEqual(majour.previous(), "0.7.0")
        self.assertEqual(majour.go_back(), "0.7.0")
        self.assertTrue(majour.refused(VERSION))
        self.assertEqual(start_script(self.root).choose()[0], "0.7.0")

    def test_old_ones_leave(self):
        for v in ("0.4.0", "0.5.0", "0.6.0"):
            self.version(v, ok=True)
        self.version("0.6.5")
        (self.root / "versions" / "0.9.0.tmp").mkdir()
        d = majour.data_dir() / "mises-a-jour"
        d.mkdir(parents=True, exist_ok=True)
        for n in (f"MusicSorter-{VERSION}.msmaj", "MusicSorter-0.6.0.exe", f"MusicSorter-{NEXT}.exe"):
            (d / n).write_text("x")
        majour.confirm()
        self.assertEqual(sorted(x.name for x in (self.root / "versions").iterdir()), ["0.5.0", "0.6.0", VERSION])
        self.assertEqual([x.name for x in d.iterdir()], [f"MusicSorter-{NEXT}.exe"])


class TestStart(Case):
    def test_newest_complete_one(self):
        m = start_script(self.root)
        self.assertEqual(m.choose()[0], VERSION)
        d = self.version("99.10.0")
        self.version("99.9.0")
        (self.root / "versions" / "99.20.0").mkdir()                      # copie interrompue : pas de maj.json
        self.assertEqual(m.choose()[0], "99.10.0")
        self.assertEqual(m.choose()[0], "99.10.0")
        self.assertEqual(m.choose()[0], "99.9.0")                         # deux démarrages sans jamais s'afficher
        self.assertTrue((d / "refusee").exists())
        self.assertEqual(majour.failed(), "99.10.0")

    def test_quitting_does_not_count(self):
        d = self.version("99.10.0")
        m = start_script(self.root)
        for _ in range(5):
            self.assertEqual(m.choose(count=False)[0], "99.10.0")
        self.assertFalse((d / "essais").exists())

    def test_last_chance(self):
        """Tout est refusé : on lance quand même la plus récente plutôt que rien."""
        (self.root / "versions" / VERSION / "refusee").write_text("x")
        self.assertEqual(start_script(self.root).choose()[0], VERSION)


class TestChannel(Case):
    def setUp(self):
        super().setUp()
        self.site = self.dir / "site"
        self.site.mkdir()

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *a, d=str(self.site), **k):
                super().__init__(*a, directory=d, **k)

            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}/derniere.json"
        self.ch = mock.patch.object(majour, "channel", return_value=self.url)
        self.ch.start()

    def tearDown(self):
        self.ch.stop()
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def publish(self, v: str = NEXT, **over) -> None:
        p = self.pack(v)
        (self.site / p.name).write_bytes(p.read_bytes())
        d = {"app": "MusicSorter", "version": v, "moteur": 1, "fichier": p.name, "taille": p.stat().st_size, "sha256": majour.digest(p), "nouveautes": {"titre": "T"}, **over}
        (self.site / "derniere.json").write_text(json.dumps(d))

    def studio(self) -> tuple[Studio, list]:
        ev: list = []
        st = Studio(ev.append)
        self.addCleanup(setattr, st, "closing", True)
        return st, ev

    def test_comes_by_itself(self):
        self.publish()
        st, ev = self.studio()
        st.find_update()
        self.assertEqual((st._up["state"], st._up["version"]), ("prete", NEXT))
        self.assertEqual(majour.waiting(), NEXT)
        self.assertIn("charge", [e["update"]["state"] for e in ev if e["ev"] == "update"])

    def test_asks_first_if_wanted(self):
        self.publish()
        st, _ev = self.studio()
        st.s.maj_auto = False
        st.find_update()
        self.assertEqual((st._up["state"], majour.waiting()), ("dispo", ""))
        st.get_update()
        self.assertEqual(st._up["state"], "prete")

    def test_nothing_new(self):
        self.publish(VERSION)
        self.assertIsNone(majour.look())
        st, _ev = self.studio()
        self.assertEqual(st.api_update_check()["state"], "")

    def test_refused_version_does_not_come_back(self):
        self.publish()
        d = self.version(NEXT)
        (d / "refusee").write_text("retour demandé")
        st, _ev = self.studio()
        self.assertIsNone(st.find_update())
        self.assertEqual(st._up["state"], "")
        st.api_update_check()                                             # … sauf si tu la redemandes
        self.assertEqual(st._up["state"], "prete")
        self.assertFalse(majour.refused(NEXT))

    def test_damaged_download(self):
        self.publish(sha256="0" * 64)
        st, _ev = self.studio()
        st.find_update()
        self.assertEqual((st._up["state"], majour.waiting()), ("dispo", ""))
        self.assertIn("abîmé", st._up["error"])
        self.assertEqual([p.suffix for p in (self.dir / "cfg").rglob("MusicSorter-*")], [])

    def test_bad_announces(self):
        for text in ("pas du json", '{"app": "Autre", "version": "99.0"}', '{"app": "MusicSorter", "version": "../../x"}', '{"app": "MusicSorter", "version": "99.0.0"}'):
            (self.site / "derniere.json").write_text(text)
            with self.assertRaises((majour.BadUpdate, ValueError)):
                majour.look()
        with self.assertRaisesRegex(majour.BadUpdate, "https"):
            majour.look("http://exemple.com/derniere.json")
        self.publish(fichier="http://exemple.com/x.msmaj")
        with self.assertRaisesRegex(majour.BadUpdate, "https"):
            majour.look()

    def test_no_internet(self):
        self.srv.shutdown()
        self.srv.server_close()
        st, _ev = self.studio()
        with self.assertRaisesRegex(UserError, "Impossible de vérifier"):
            st.api_update_check()
        self.srv = mock.Mock()

    def test_new_engine_needs_the_installer(self):
        exe = self.site / "MusicSorter-Installer.exe"
        exe.write_bytes(b"MZ" + b"x" * 5000)
        self.publish(moteur=2, installateur={"fichier": exe.name, "taille": 5002, "sha256": majour.digest(exe)})
        st, _ev = self.studio()
        st.find_update()
        self.assertEqual((st._up["state"], st._up["heavy"]), ("prete", True))
        st.api_update_peek(str(self.pack("99.0.5")))                      # un autre fichier ouvert puis refusé : l'installateur attend toujours
        st.api_update_later()
        self.assertEqual((st._up["state"], st._up["version"], st._up["heavy"]), ("prete", NEXT, True))
        with mock.patch("subprocess.Popen") as run:
            st.api_update_restart()
        cmd = run.call_args[0][0]
        self.assertTrue(cmd.endswith(f"/S /RELANCE /D={self.root}"), cmd)

    def test_restart(self):
        st, ev = self.studio()
        st.desktop = mock.Mock()
        with mock.patch("subprocess.Popen") as run:
            st.api_update_restart()
        self.assertEqual(run.call_args[0][0][1:], ["--apres", str(os.getpid())])
        time.sleep(0.9)
        st.desktop.quit.assert_called_once()
        self.assertIn("quit", [e["ev"] for e in ev])


class TestNotes(unittest.TestCase):
    def test_every_release_says_what_changed(self):
        n = majour.news()
        self.assertTrue(n.get("titre"))
        icons = (ROOT / "app" / "ui" / "js" / "lib.js").read_text(encoding="utf-8")
        for ic, title, text in n["points"]:
            self.assertIn(f"{ic}: \"", icons)
            self.assertTrue(title and text)


if __name__ == "__main__":
    unittest.main(verbosity=1)
