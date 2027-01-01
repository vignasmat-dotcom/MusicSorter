"""Version 7.6 : enregistrer son mix, et l'historique de ses sets."""
from __future__ import annotations

import json
import os
import shutil
import struct
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_HOME = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _HOME

import soundfile as sf  # noqa: E402
from app.server import serve  # noqa: E402
from app.studio import Studio, UserError  # noqa: E402
from core import media, pipeline, sets as S, waves  # noqa: E402
from core.config import Settings, data_dir  # noqa: E402

T0 = 1_798_000_000.0


def sound(sec, rate=44100, f=220.0):
    t = np.arange(int(sec * rate)) / rate
    y = (np.sin(2 * np.pi * f * t) * 12000).astype("<i2")
    return np.stack([y, y], 1)


def fresh():
    (data_dir() / "sets.json").unlink(missing_ok=True)
    S._store = None
    shutil.rmtree(S.tape_dir(), ignore_errors=True)
    return S.get()


class Historique(unittest.TestCase):
    def setUp(self):
        self.h = fresh()

    def play(self, t, n, s=120, a=None):
        return self.h.note(T0 + t, T0 + t + s, s, a or f"Artiste {n}", f"Titre {n}", bpm=150.0, cam="8A", g="Hardstyle")

    def test_un_set_se_remplit(self):
        x = self.play(0, 1)
        self.assertIs(self.play(100, 2), x)
        self.h.note(T0 + 100, T0 + 260, 160, "Artiste 2", "Titre 2")                         # le même passage, redit plus tard
        self.assertEqual([(i["b"], i["s"]) for i in x["items"]], [("Titre 1", 120), ("Titre 2", 160)])
        self.assertEqual((x["t"], x["u"]), (T0, T0 + 260))
        self.play(255, 2)                                                                      # doublé sur l'autre platine : pas deux fois
        self.assertEqual(len(x["items"]), 2)
        self.play(600, 1)                                                                      # rejoué plus tard : deux passages
        self.assertEqual(len(x["items"]), 3)
        y = self.play(600 + 120 + S.GAP + 60, 3)                                               # une demi-heure sans rien : un autre set
        self.assertIsNot(x, y)
        self.assertEqual(len(S.Sets(self.h.path).items), 2)                                    # tout est sur le disque
        self.assertIs(self.h.around(T0 + 300), x)
        self.assertIsNone(self.h.around(T0 - S.GAP - 10))

    def test_ce_qu_on_entend_dans_un_mix(self):
        x = self.play(0, 1, 200)
        self.play(180, 2, 200)
        self.play(370, 3, 200)
        r = {"id": "r", "f": "", "t": T0 + 10, "d": 365.0}
        self.assertEqual([(s, i["b"]) for s, i in S.heard_in(x, r)], [(0.0, "Titre 1"), (170.0, "Titre 2")])       # le 3e : cinq secondes seulement
        self.assertEqual(S.tracklist(x, r), "0:00 Artiste 1 - Titre 1\n2:50 Artiste 2 - Titre 2\n")
        self.assertEqual(S.tracklist(x).splitlines()[2], "3. Artiste 3 - Titre 3")
        self.assertEqual((S.clock(59.9), S.clock(3723)), ("0:59", "1:02:03"))


class Bande(unittest.TestCase):
    def setUp(self):
        fresh()

    def test_du_son_au_mp3(self):
        t, raw = S.Tape(44100), sound(8).tobytes()
        step = 44100 * 4
        for n in range(8):
            t.feed(n, raw[n * step:(n + 1) * step], T0)
            if n == 3:
                t.feed(3, raw[3 * step:4 * step], T0)                                          # un paquet renvoyé deux fois
        self.assertEqual((t.t, round(t.close(), 3)), (T0, 8.0))
        y, sr = sf.read(t.file)
        self.assertEqual(sr, 44100)
        self.assertAlmostEqual(len(y) / sr, 8, delta=0.1)
        self.assertAlmostEqual(float(np.abs(y[sr:-sr]).max()), 12000 / 32768, delta=0.02)
        n, hop, _ = struct.unpack("<Iff", t.cols.wave()[4:16])
        self.assertAlmostEqual(n * hop, 8, delta=0.05)
        again = S.wave_of(t.file)                                                              # relue dans le fichier : la même longueur
        self.assertAlmostEqual(struct.unpack("<I", again[4:8])[0], n, delta=4)

    def test_sortie_en_96_khz(self):
        t = S.Tape(96000)
        t.feed(0, sound(4, 96000).tobytes(), T0)
        t.close()
        self.assertEqual(sf.info(str(t.file)).samplerate, 48000)
        self.assertAlmostEqual(sf.info(str(t.file)).duration, 4, delta=0.1)
        with self.assertRaises(S.NoTape):
            S.Tape(1)

    def test_coupure_de_courant(self):
        t = S.Tape(44100)
        t.noted = -99.0
        for n in range(20):
            t.feed(n, sound(1).tobytes(), T0)
        t.close()
        raw = t.file.read_bytes()
        t.file.write_bytes(raw[:len(raw) * 3 // 4])                                            # coupé net, sans sa fin
        (S.tape_dir() / "vide.json").write_text("{}")
        (S.tape_dir() / "vide.mp3").write_bytes(b"x")
        L = S.left_over()
        self.assertEqual([(x["file"], x["t"]) for x in L], [(t.file, T0)])
        self.assertAlmostEqual(L[0]["d"], 15, delta=0.5)
        self.assertAlmostEqual(media.probe(t.file)["duration"], L[0]["d"], delta=0.1)
        self.assertFalse((S.tape_dir() / "vide.mp3").exists())

    def test_disque_plein(self):
        t = S.Tape(44100)
        t.feed(0, sound(4).tobytes(), T0)
        t.p.kill()
        t.p.wait()
        for n in range(1, 6):
            t.feed(n, sound(1).tobytes(), T0)
        self.assertTrue(t.broken)
        self.assertLess(t.close(), 10)

    def test_ranger(self):
        d = Path(tempfile.mkdtemp())
        src = d / "a.mp3"
        for n, want in ((1, "Mix.mp3"), (2, "Mix (2).mp3")):
            src.write_bytes(b"x" * n)
            f = S.put_away(src, [d / "pas là" / "_Mix", d / "_Mix"], "Mix")                    # le premier disque est débranché
            self.assertEqual((f.name, f.stat().st_size, src.exists()), (want, n, False))
        src.write_bytes(b"x")
        self.assertEqual(S.put_away(src, [d / "pas là" / "_Mix"], "Mix"), src)                 # nulle part où aller : il reste là
        shutil.rmtree(d)


class Application(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fresh()
        cls.d = Path(tempfile.mkdtemp())
        (cls.d / "Dl").mkdir()
        r = np.random.default_rng(1)
        for i in range(4):
            sf.write(cls.d / "Dl" / f"Artiste {i} - Titre {i}.flac", (r.normal(size=44100 * 6) * 0.1).astype(np.float32), 44100)
        s = Settings.load()
        s.source_dir, s.dest_dir, s.online_lookup, s.fetch_covers, s.find_voice, s.style_by_ear = str(cls.d / "Dl"), str(cls.d / "Bib"), False, False, False, False
        s.save()
        cls.st = Studio()
        cls.srv = serve(cls.st)
        cls.ev = []
        cls.st._emit = cls.ev.append
        for go in (cls.st.api_analyze, cls.st.api_apply):
            go()
            end = time.time() + 60
            while cls.st.jobs and time.time() < end:
                time.sleep(0.03)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.st.close()
        shutil.rmtree(cls.d, ignore_errors=True)

    def ask(self, path, data=None, **head):
        q = urllib.request.Request(f"http://127.0.0.1:{self.srv.port}{path}", data=data, headers={"X-Token": self.srv.token, **head})
        with urllib.request.urlopen(q, timeout=20) as r:
            return r.status, dict(r.headers), r.read()

    def mix(self, sec=60, t=None):
        """Un enregistrement passé par le serveur, comme le fait la page."""
        t = t or time.time() - sec
        id = self.st.api_rec_start(44100)["id"]
        for n in range(sec // 10):
            self.assertTrue(json.loads(self.ask(f"/rec/{id}?n={n}&t={t}", sound(10).tobytes())[2])["ok"])
        return id, t

    def test_1_du_rec_au_fichier(self):
        st, (a, b) = self.st, self.st.lib[:2]
        id, t = self.mix()
        st.api_sets_note([[a.uid, t - 5, t + 25, 30], [b.uid, t + 20, t + 60, 40], [987654, t, t + 50, 50]])
        x = st.api_rec_stop(id)
        r = x["recs"][0]
        f = Path(r["path"])
        self.assertEqual((f.parent, f.suffix, x["n"], x["rec"], round(r["d"])), (self.d / "Bib" / "_Mix", ".mp3", 2, id, 60))
        self.assertEqual([(w["at"], x["items"][w["i"]]["uid"]) for w in r["rows"]], [(0, a.uid), (20, b.uid)])
        self.assertEqual(f.with_suffix(".txt").read_text(encoding="utf-8"), f"0:00 {a.artist} - {a.title}\n0:20 {b.artist} - {b.title}\n")
        from mutagen.id3 import ID3
        tag = ID3(str(f))
        self.assertEqual([(c.start_time, c.end_time, str(c.sub_frames["TIT2"])) for c in sorted(tag.getall("CHAP"), key=lambda c: c.start_time)],
                         [(0, 20000, f"{a.artist} - {a.title}"), (20000, 60000, f"{b.artist} - {b.title}")])
        self.assertEqual(list(S.tape_dir().iterdir()), [])
        self.assertTrue(any(e["ev"] == "sets" for e in self.ev))
        self.assertEqual(sorted(st.api_sets_now()["uids"]), sorted([a.uid, b.uid]))
        # dans le lecteur : le fichier par tranches, et son onde
        size = f.stat().st_size
        c, h, raw = self.ask(f"/set/{id}.mp3", Range="bytes=1000-1999")
        self.assertEqual((c, h["Content-Range"], len(raw)), (206, f"bytes 1000-1999/{size}", 1000))
        self.assertEqual(len(self.ask(f"/set/{id}.mp3")[2]), size)
        self.assertEqual(self.ask(f"/onde/set/{id}")[2][:4], waves.MAGIC)
        for bad in ("/set/nimporte.mp3", "/onde/set/nimporte"):
            with self.assertRaises(urllib.error.HTTPError):
                self.ask(bad)
        # renommer : le MP3 et sa tracklist suivent
        x = st.api_sets_edit(x["id"], name="Ma soirée : 1/2")
        f = Path(x["recs"][0]["path"])
        self.assertTrue(f.exists() and f.with_suffix(".txt").exists() and f.name.startswith("Ma soirée"))
        self.assertEqual(str(ID3(str(f))["TIT2"]), "Ma soirée : 1/2")
        x = st.api_sets_edit(x["id"], drop=x["items"][1]["t"])                                 # enlevé de la tracklist
        self.assertEqual((x["n"], len(ID3(str(f)).getall("CHAP"))), (1, 1))
        # la liste, puis l'oubli
        self.assertEqual([y["title"] for y in st.api_sets()["items"]], ["Ma soirée : 1/2"])
        st.api_sets_delete(x["id"], rec=id, files=True)
        self.assertFalse(f.exists() or f.with_suffix(".txt").exists())
        st.api_sets_delete(x["id"])
        self.assertEqual(st.api_sets()["items"], [])
        with self.assertRaises(UserError):
            st.api_sets_one(x["id"])

    def test_2_rien_ou_abandon(self):
        st = self.st
        id = st.api_rec_start(44100)["id"]
        with self.assertRaises(UserError):
            st.api_rec_stop(id)                                                                # aucun son
        id, _ = self.mix(10)
        self.assertEqual(st.api_rec_stop(id, drop=True), {})
        self.assertFalse(st.rec_feed(id, 9, b"\0" * 400))
        self.assertEqual(list(S.tape_dir().iterdir()), [])
        with self.assertRaises(UserError):
            st.api_rec_stop(id)
        with mock.patch("app.scene.shutil.disk_usage", return_value=mock.Mock(free=1000)), self.assertRaises(UserError):
            st.api_rec_start(44100)

    def test_3_rien_ne_se_perd(self):
        """La page relancée, le logiciel fermé, le PC coupé : le mix est rangé quand même."""
        st = self.st
        self.mix(10)
        id, _ = self.mix(10)                                                                   # (la page relancée en redemande un)
        self.assertEqual(sum(len(x["recs"]) for x in st.api_sets()["items"]), 1)
        st._close_scene()                                                                      # le logiciel se ferme
        self.assertEqual(sum(len(x["recs"]) for x in st.api_sets()["items"]), 2)
        t = S.Tape(44100)                                                                      # coupure de courant
        t.noted = -99.0
        t.feed(0, sound(12).tobytes(), time.time() - 12)
        t.close()
        st.rescue_tapes()
        self.assertEqual(sum(len(x["recs"]) for x in st.api_sets()["items"]), 3)
        say = [e for e in self.ev if e["ev"] == "toast"][-1]
        self.assertEqual(say["goto"]["arg"]["view"], "sets")
        fresh()

    def test_4_les_mix_ne_sont_pas_des_morceaux(self):
        d = self.d / "Bib"
        (d / "_Mix").mkdir(exist_ok=True)
        (d / "_Mix" / "Mon set.mp3").write_bytes(b"x")
        self.assertFalse([p for p, _ in pipeline.music(str(d), str(d)) if "_Mix" in str(p)])


class Page(unittest.TestCase):
    def test_le_miroir_sait_tout_faire(self):
        """La fenêtre détachée demande l'enregistrement comme le reste."""
        ui = ROOT / "app" / "ui" / "js" / "dj"
        self.assertIn(" record", (ui / "lien.js").read_text(encoding="utf-8").split("const MAY")[1].split(";")[0])
        self.assertIn('record = ask("record"', (ui / "miroir.js").read_text(encoding="utf-8"))

    def test_nouveautes(self):
        from core.config import VERSION
        d = json.loads((ROOT / "app" / "nouveautes.json").read_text(encoding="utf-8"))
        v = d["7.6.0"]
        self.assertGreaterEqual(tuple(map(int, VERSION.split("."))), (7, 6, 0))
        self.assertEqual(len(v["points"]), len(v["en"]["points"]))
        self.assertEqual(len(v["points"]), len(v["nl"]["points"]))


if __name__ == "__main__":
    unittest.main(verbosity=1)
