"""Version 8.1 : la fiche d'un artiste, la radio sans fin, les notes et « même kick »."""
from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_HOME = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _HOME
os.environ["HOME"] = os.environ["USERPROFILE"] = _HOME

from app.studio import Studio, UserError  # noqa: E402
from core import analysis, fiche, kick, listes, marks, oreille, radio, rekordbox, tags, voisins  # noqa: E402
from core.library import Library  # noqa: E402
from core.model import ST_READY, Track  # noqa: E402

SR = kick.SR
CUES = [{"name": "Intro", "pos": 0.0, "kind": "intro"}, {"name": "", "pos": 0.0, "kind": "grid", "bpm": 150.0}, {"name": "Drop", "pos": 12.8, "kind": "drop"}, {"name": "Break", "pos": 38.4, "kind": "break"},
        {"name": "Drop 2", "pos": 51.2, "kind": "drop"}, {"name": "Outro", "pos": 76.8, "kind": "outro"}]


def song(hz: float, dirt: float, tail: float, seed: int, length: float = 90.0) -> np.ndarray:
    """Un faux morceau à 150 BPM : une grosse caisse (note, saturation, longueur) sous une mélodie qui change tout le temps."""
    r, n, p = np.random.default_rng(seed), int(length * SR), 60 / 150.0
    y = np.zeros(n + SR, np.float32)
    k = np.arange(int(0.34 * SR)) / SR
    hit = np.sin(2 * np.pi * (hz * k + 2.2 * (1 - np.exp(-k * 45)))) * np.exp(-k / tail)
    hit = np.tanh(hit * (1 + dirt * 14)) * np.exp(-k / (tail * 2.2))
    for b in range(int(length / p)):
        at = b * p
        if 12.8 <= at < 38.4 or 51.2 <= at < 76.8:
            i = int(at * SR)
            y[i:i + len(hit)] += 0.8 * hit
        i = int((at + p / 2) * SR)
        f = 220 * 2 ** (r.integers(0, 18) / 12)
        y[i:i + 2400] += 0.13 * np.sin(2 * np.pi * f * np.arange(2400) / SR) * np.linspace(1, 0, 2400)
    return y[:n] + r.normal(0, 0.004, n).astype(np.float32)


class Kick(unittest.TestCase):
    def test_le_meme_kick_se_retrouve_dans_un_autre_morceau(self):
        kinds = {"rond": (48, 0.0, 0.16), "punchy": (58, 0.25, 0.09), "sature": (52, 1.0, 0.20)}
        P = {(k, s): kick.portrait(song(*v, seed=s), CUES) for k, v in kinds.items() for s in (1, 2, 3)}
        for (k, s), p in P.items():
            self.assertEqual(len(kick.read(p)), kick.DIM)
            others = [(f"{a}{b}", q) for (a, b), q in P.items() if (a, b) != (k, s)]
            found = kick.same(p, others)
            self.assertEqual({u[:-1] for u, _ in found[:2]}, {k}, (k, s, found))
            self.assertGreaterEqual(found[0][1], 4)
            self.assertTrue(all(n < found[1][1] for u, n in found if u[:-1] != k), found)

    def test_sa_silhouette(self):
        short, long_ = (kick.shape(kick.portrait(song(55, 0.2, t, 1), CUES)) for t in (0.05, 0.25))
        self.assertEqual(len(short), 17)
        self.assertTrue(all(0 <= x <= 100 for x in short + long_))
        self.assertGreater(long_[5], short[5] + 15)                               # le plus long traîne encore

    def test_sans_grille_ou_sans_kick(self):
        y = song(50, 0, 0.1, 1)
        self.assertEqual(kick.portrait(y, []), "-")
        self.assertEqual(kick.portrait(np.zeros(SR * 90, np.float32), CUES), "-")
        self.assertEqual(kick.portrait(y[:SR * 5], CUES, 90.0), "-")
        for bad in ("", "-", "1", "1abc", "2" + "A" * 168, "1" + "é" * 168):
            self.assertIsNone(kick.read(bad))
            self.assertEqual(kick.shape(bad), [])
        self.assertEqual(kick.same("-", [("a", "-")]), [])

    def test_lu_dans_le_fichier_jusqu_au_dernier_drop(self):
        f = Path(_HOME) / "kick.wav"
        y = song(50, 0.4, 0.15, 4)
        import wave
        with wave.open(str(f), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
            w.writeframes((np.clip(y, -1, 1) * 32000).astype(np.int16).tobytes())
        full, sr = analysis.decode(f)
        part, _ = analysis.decode(f, stop=30.0)
        self.assertTrue(30.0 <= len(part) / sr < 45.0)
        self.assertAlmostEqual(len(full) / sr, 90.0, delta=0.6)
        a, b = kick.read(kick.hear(f, CUES, 90.0)), kick.read(kick.portrait(y, CUES))
        self.assertLess(float(np.abs(a - b).mean()), 0.03)

    def test_garde_dans_la_bibliotheque(self):
        root = Path(tempfile.mkdtemp())
        t = Track(path=root / "a.mp3", artist="A", title="B", status=ST_READY, thud="1abc")
        t.path.write_bytes(b"x" * 64)
        lib = Library(root)
        lib.upsert(t, t.path)
        got = next(x for x in Library(root).all() if x["title"] == "B")
        self.assertEqual(got["thud"], "1abc")


def face(r, style: int) -> str:
    """Un portrait du son inventé : un centre par style, et un peu de bruit."""
    c = np.random.default_rng(1000 + style).normal(0, 1, oreille.DIM)
    return oreille.pack((c + r.normal(0, 0.35, oreille.DIM)).astype(np.float32))


class Radio(unittest.TestCase):
    def setUp(self):
        r = np.random.default_rng(3)
        self.ts = []
        for i in range(240):
            s = i % 4
            self.ts.append(Track(path=Path(f"/x/{i}.mp3"), uid=-(i + 1), artist=f"Artiste {i % 37}", title=f"Titre {i}" + (" (Remix)" if i % 11 == 0 else ""), genre=["Hardstyle", "House", "Trance", "Techno"][s],
                                 bpm=[150, 125, 138, 140][s] + float(r.normal(0, 1.5)), key="Am", duration=200.0, energy=6))
            try:
                self.ts[-1].ear = face(r, s)
            except Exception:                                                     # noqa: BLE001
                self.ts[-1].ear = ""

    def test_reste_dans_le_son_du_depart_et_ne_se_repete_pas(self):
        seed = self.ts[0]
        out, now = [seed.uid], seed
        by = {t.uid: t for t in self.ts}
        for _ in range(6):
            new = radio.following(seed, now, self.ts, out, 10, random.Random(5))
            self.assertEqual(len(new), 10)
            self.assertFalse(set(new) & set(out))
            out += new
            now = by[new[-1]]
        same = [by[u].genre == seed.genre for u in out[1:41]]
        self.assertGreater(sum(same), 32)
        who = [by[u].artist for u in out]
        self.assertTrue(all(len({who[i], who[i + 1], who[i + 2]}) > 1 for i in range(len(who) - 2)))          # jamais trois fois de suite le même

    def test_ne_s_arrete_jamais_meme_avec_dix_morceaux(self):
        few = self.ts[:10]
        seed, now, out = few[0], few[0], [few[0].uid]
        by = {t.uid: t for t in few}
        for _ in range(12):
            new = radio.following(seed, now, few, out, 5, random.Random(1))
            self.assertTrue(new)
            self.assertNotEqual(new[0], now.uid)
            out += new
            now = by[new[-1]]
        self.assertTrue(all(a != b for a, b in zip(out, out[1:])))

    def test_sans_portrait_le_style_et_le_tempo_guident(self):
        for t in self.ts:
            t.ear = ""
        new = radio.following(self.ts[1], self.ts[1], self.ts, [], 12, random.Random(2))
        by = {t.uid: t for t in self.ts}
        self.assertGreaterEqual(sum(by[u].genre == "House" for u in new), 11)

    def test_deux_morceaux_ou_dix_fois_le_meme_titre(self):
        self.assertEqual(radio.following(self.ts[0], self.ts[0], self.ts[:1], [], 5), [])
        for few in (self.ts[:2], [Track(path=t.path, uid=t.uid, artist=t.artist, title="Encore lui", bpm=128.0, duration=200.0) for t in self.ts[:10]]):
            now, out = few[0], [few[0].uid]
            for _ in range(15):
                new = radio.following(few[0], now, few, out, 5, random.Random(1))
                self.assertTrue(new)
                out += new
                now = next(t for t in few if t.uid == new[-1])
            self.assertTrue(all(a != b for a, b in zip(out, out[1:])))

    def test_vite_avec_vingt_mille_morceaux(self):
        big = [Track(path=t.path, uid=-(i + 1), artist=f"A{i % 900}", title=f"T{i}", genre=t.genre, bpm=t.bpm, key=t.key, duration=200.0, energy=6, ear=t.ear) for i, t in enumerate(self.ts * 84)]
        radio.following(big[0], big[0], big, [], 10)
        a = time.perf_counter()
        self.assertEqual(len(radio.following(big[5], big[5], big, [], 10)), 10)
        self.assertLess(time.perf_counter() - a, 3.0)


class Notes(unittest.TestCase):
    def setUp(self):
        self.st = Studio()
        self.root = Path(tempfile.mkdtemp())
        shutil.copy(self.mp3(), self.root / "a.mp3")
        self.t = Track(path=self.root / "a.mp3", uid=-1, artist="Headhunterz", title="Dragonborn", status=ST_READY)
        self.t._from_library = True
        self.st.lib = [self.t]
        self.st.by_uid = {-1: self.t}
        marks.get().data.clear()

    def tearDown(self):
        self.st.close()

    @staticmethod
    def mp3() -> Path:
        f = Path(_HOME) / "silence.mp3"
        if not f.exists():
            f.write_bytes(b"\xff\xfb\x90\x00" + b"\x00" * 413)
            f.write_bytes(f.read_bytes() * 40)
        return f

    def test_ecrite_relue_effacee(self):
        self.assertEqual(self.st.api_note(-1, "  Marche bien\n après Tsunami  "), {"note": "Marche bien après Tsunami"})
        self.assertEqual(self.st.tj(self.t)["nt"], "Marche bien après Tsunami")
        marks.get().set("Headhunterz", "Dragonborn", 4, ["peak time"])            # les étoiles ne l'effacent pas
        self.assertEqual(marks.get().note("Headhunterz", "Dragonborn"), "Marche bien après Tsunami")
        self.assertEqual(marks.get().get("Headhunterz", "Dragonborn"), (4, ["peak time"]))
        self.assertEqual(len(self.st.api_note(-1, "x" * 900)["note"]), marks.NOTE)
        self.st.api_note(-1, "")
        self.assertNotIn("nt", self.st.tj(self.t))
        self.assertEqual(marks.get().get("Headhunterz", "Dragonborn"), (4, ["peak time"]))

    def test_un_morceau_sans_titre(self):
        self.t.title = ""
        with self.assertRaises(UserError):
            self.st.api_note(-1, "bla")

    def test_suit_un_titre_corrige(self):
        self.st.tj(self.t)
        self.st.api_note(-1, "ma note")
        self.t.title = "Dragonborn (Extended Mix)"
        self.assertEqual(self.st.tj(self.t)["nt"], "ma note")
        self.assertEqual(marks.get().note("Headhunterz", "Dragonborn"), "ma note")      # un autre fichier de l'ancien titre la garde

    def test_arrive_d_un_autre_pc(self):
        self.st.tj(self.t)
        sent = []
        self.st.touch = lambda *ts: sent.extend(ts)
        k = marks.key_of("Headhunterz", "Dragonborn")
        self.assertEqual(marks.get().merge({k: {"o": "du PC du salon", "t": time.time() + 5}}), 1)
        self.st._apply_marks()
        self.assertEqual(sent, [self.t])
        self.assertEqual(self.st.tj(self.t)["nt"], "du PC du salon")

    def test_la_note_de_l_un_et_les_etoiles_de_l_autre(self):
        k, m = marks.key_of("Headhunterz", "Dragonborn"), marks.get()
        m.set("Headhunterz", "Dragonborn", 5, [])                                 # ici, plus tard que la note du PC du salon
        self.assertEqual(m.merge({k: {"o": "après Tsunami", "t": 1000}}), 1)
        self.assertEqual((m.note("Headhunterz", "Dragonborn"), m.get("Headhunterz", "Dragonborn")[0]), ("après Tsunami", 5))
        self.assertEqual(m.merge({k: {"o": "après Tsunami", "t": 1000}}), 0)      # rien de neuf la fois d'après
        self.assertEqual(m.merge({k: {"o": "", "t": time.time() + 9}}), 1)        # effacée là-bas depuis
        self.assertEqual((m.note("Headhunterz", "Dragonborn"), m.get("Headhunterz", "Dragonborn")[0]), ("", 5))
        self.assertEqual(m.merge({k: "abîmé", "autre": None}), 0)

    def test_dans_le_commentaire_si_on_le_demande(self):
        t = self.t
        t.comment, t.labels = "8A - Energy 7", ["peak time"]
        marks.get().set_note(t.artist, t.title, "après Tsunami | ou #Believe")
        self.assertEqual(tags.comment_with_labels(t), "8A - Energy 7")
        t._labels_in_comment = t._note_in_comment = True
        full = tags.comment_with_labels(t)
        self.assertEqual(full, "8A - Energy 7 | >> après Tsunami / ou Believe | #peak time")
        self.assertEqual(tags.strip_labels(full), "8A - Energy 7")
        t.comment = full                                                          # relu puis réécrit : rien ne s'empile
        self.assertEqual(tags.comment_with_labels(t), full)
        t.comment, t.labels = "", []
        self.assertEqual(tags.comment_with_labels(t), ">> après Tsunami / ou Believe")
        self.assertEqual(tags.strip_labels(">> après Tsunami / ou Believe"), "")
        self.assertEqual(tags.strip_labels("Note: 8 sur 10"), "Note: 8 sur 10")
        tags.write_marks(t.path, t)
        self.assertEqual(tags.read_track(t.path).comment, "")                                       # ce qu'on a ajouté n'est pas pris pour ton commentaire

    def test_dans_le_xml_de_rekordbox(self):
        marks.get().set_note("Headhunterz", "Dragonborn", "après Tsunami")
        lib = Library(self.root)
        self.t.rating = 3
        lib.upsert(self.t, self.t.path)
        for on, want in ((False, ""), (True, ">> après Tsunami")):
            out = self.root / "rb.xml"
            rekordbox.export_xml(lib.all(), self.root, out, note_comments=on)
            self.assertEqual(ET.parse(out).getroot().find("COLLECTION/TRACK").get("Comments"), want)


class Web:
    """Un faux Deezer, avec la forme de ses vraies réponses."""
    def __init__(self, **answers):
        self.answers, self.asked = answers, []

    def get_json(self, url, params=None, **k):
        self.asked.append(url)
        p = url.split("api.deezer.com", 1)[1]
        for end, a in self.answers.items():
            if p.endswith("/" + end):
                return a
        return {"id": 7, "name": "Headhunterz", "picture_big": "https://e-cdns/img.jpg", "nb_fan": 120000, "link": "https://www.deezer.com/artist/7"}


def piece(i, title, artist="Headhunterz", dur=200):
    return {"id": i, "title": title, "title_short": title, "duration": dur, "rank": 1000 - i, "link": f"https://www.deezer.com/track/{i}", "preview": f"https://cdnt-preview/{i}.mp3", "artist": {"id": 7, "name": artist}, "album": {"id": i, "title": "X", "cover_medium": "https://e-cdns/c.jpg", "cover_big": "https://e-cdns/b.jpg"}}


class Fiche(unittest.TestCase):
    def deezer(self, **a):
        w = Web(**a)
        return NS(http=w, BASE="https://api.deezer.com", artists={}), w

    def test_ses_titres_un_par_chanson_avec_ce_que_tu_as(self):
        have = Track(path=Path("/x/a.mp3"), uid=-1, artist="Headhunterz", title="Dragonborn", duration=200.0)
        dz, _ = self.deezer(top={"data": [piece(1, "Dragonborn"), piece(2, "Dragonborn (Radio Edit)"), piece(3, "Psychedelic"), {"id": 4}, piece(5, "Orange Heart")]})
        got = fiche.hits(7, dz, listes.Index([have]).find)
        self.assertEqual([x["title"] for x in got], ["Dragonborn", "Psychedelic", "Orange Heart"])
        self.assertEqual([x["st"] for x in got], ["ok", "non", "non"])
        self.assertEqual(got[0]["uids"], [-1])
        self.assertTrue(got[1]["preview"] and got[1]["cover"] and got[1]["link"])

    def test_ses_sorties_la_plus_recente_d_abord(self):
        soon = (date.today() + timedelta(days=9)).isoformat()
        al = lambda i, t, d, k="single": {"id": i, "title": t, "release_date": d, "record_type": k, "cover_big": "c", "link": "l"}          # noqa: E731
        dz, _ = self.deezer(albums={"data": [al(1, "Vieux", "2012-05-01"), al(2, "Le Best Of", "2026-01-01", "compile"), al(3, "Bientôt", soon), al(4, "Vieux", "2013-05-01"), al(5, "Sans date", "0000-00-00"), al(6, "Récent", "2026-10-01", "ep")]})
        got = fiche.releases(7, "Headhunterz", dz)
        self.assertEqual([x["titre"] for x in got], ["Bientôt", "Récent", "Vieux", "Le Best Of"])
        self.assertTrue(got[0]["avenir"] and not got[1]["avenir"])
        self.assertEqual(got[1]["artistes"], ["Headhunterz"])

    def test_ceux_qui_lui_ressemblent(self):
        from core import artists as A
        dz, _ = self.deezer(related={"data": [{"id": i, "name": n, "picture_medium": "p"} for i, n in enumerate(["Wildstylez", "Noisecontrollers", "Brennan Heart"])]})
        got = fiche.kin(7, dz, {A.key("Brennan Heart"): 4})
        self.assertEqual([(x["name"], x["n"]) for x in got], [("Brennan Heart", 4), ("Wildstylez", 0), ("Noisecontrollers", 0)])

    def test_ses_dates(self):
        sys.path.insert(0, str(ROOT / "tests"))
        from faux_concerts import ev
        L = [ev(1, "Tiësto", 12, "Forest National", "Bruxelles", 50.8102, 4.3266, ["Tiësto"]), ev(2, "Autre soirée", 20, "Salle", "Gand", 51.0, 3.7, ["Quelqu'un"]), ev(3, "Festival", 30, "Plage", "Ostende", 51.2, 2.9, ["Mesto", "Tiësto"])]
        ag = NS(_ask=lambda key, **p: {"_embedded": {"events": L}})
        got = fiche.dates("Tiësto", ag, "cle", ["Namur", "Wallonie", "BE", "50.4669", "4.8674"])
        self.assertEqual([x["city"] for x in got], ["Bruxelles", "Ostende"])
        self.assertTrue(30 < got[0]["km"] < 70)
        self.assertIsNone(fiche.dates("Tiësto", ag, "cle", [])[0]["km"])

    def studio(self) -> Studio:
        """Un moteur qui parle à `self.web` au lieu d'internet."""
        me = self

        class Local(Studio):
            seeker = property(lambda s: me.web)

            def http(self):
                return NS(wake=lambda: None)
        return Local()

    def wait(self, st):
        end = time.time() + 8
        while "artiste" in st.jobs and time.time() < end:
            time.sleep(0.02)

    def test_la_page_arrive_morceau_par_morceau(self):
        st = self.studio()
        try:
            got = {}
            st.emit = lambda ev, **k: got.update({x: y for x, y in k.items()}) if ev == "artist" else None
            st.s.online_lookup = True
            self.web = NS(deezer=NS(http=Web(top={"data": [piece(3, "Psychedelic")]}, albums={"data": []}, related={"data": []}), BASE="https://api.deezer.com"))
            old, voisins.artist_id = voisins.artist_id, lambda name, dz: 7
            try:
                r = st.api_artist("  Headhunterz ")
                self.wait(st)
            finally:
                voisins.artist_id = old
            self.assertEqual((r["name"], r["online"], r["key"]), ("Headhunterz", True, False))
            self.assertEqual(got["me"]["fans"], 120000)
            self.assertEqual([x["title"] for x in got["top"]], ["Psychedelic"])
            self.assertTrue(got["done"])
            self.assertNotIn("gigs", got)                                         # sans clé Ticketmaster, rien n'est demandé
            st.s.online_lookup = False
            self.assertFalse(st.api_artist("Headhunterz")["online"])
            self.assertNotIn("artiste", st.jobs)
        finally:
            st.close()

    def test_hors_ligne_et_inconnu(self):
        st = self.studio()
        try:
            st.s.online_lookup = True
            for answer, word in ((None, "connexion"), (0, "ne connaît pas")):
                got = {}
                st.emit = lambda ev, _g=got, **k: _g.update(k) if ev == "artist" else None
                self.web = NS(deezer=NS(http=Web(), BASE="https://api.deezer.com"))
                old, voisins.artist_id = voisins.artist_id, lambda name, dz, _a=answer: _a
                try:
                    st.api_artist("Quelqu'un")
                    self.wait(st)
                finally:
                    voisins.artist_id = old
                self.assertIn(word, got["why"])
                self.assertTrue(got["done"])
        finally:
            st.close()

    def test_les_noms_hors_du_navigateur(self):
        if not shutil.which("node"):
            self.skipTest("Node absent")
        r = subprocess.run(["node", str(ROOT / "tests" / "noms.mjs")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-500:])


class Interface(unittest.TestCase):
    def test_les_evenements_ont_leur_place(self):
        src = (ROOT / "app" / "ui" / "js" / "store.js").read_text(encoding="utf-8")
        for ev in ("kicks", "artist"):
            self.assertRegex(src, rf"\b{ev}\(e?\) {{ bus\.emit")

    def test_le_reglage_est_eteint_d_origine(self):
        from core.config import Settings
        self.assertFalse(Settings().notes_in_comment)
        self.assertIn('"notes_in_comment"', (ROOT / "app" / "ui" / "js" / "pages" / "reglages.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
