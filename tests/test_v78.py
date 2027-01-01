"""Version 7.8 : « C'est quoi ce morceau ? » et la tracklist d'un mix."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_HOME = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _HOME
os.environ["HOME"] = os.environ["USERPROFILE"] = _HOME

from app import entendre  # noqa: E402
from app.entendre import Ear  # noqa: E402
from app.server import serve  # noqa: E402
from app.studio import Studio, UserError  # noqa: E402
from core import empreinte as E, entendus, memo, tags, tracklist as T, waves  # noqa: E402
from core.annuaire import Annuaire  # noqa: E402
from core.config import Settings  # noqa: E402
from core.online import Match  # noqa: E402
from core.reconnaissance import AudD  # noqa: E402

SR = 11025


def song(seed: int, sec: float = 60, speed: float = 1.0) -> np.ndarray:
    """Une mélodie au hasard, avec harmoniques et percussions : un vrai morceau, vu de l'empreinte."""
    step = 0.2 + 0.013 * (seed % 11)                       # (chacun son rythme, comme de vrais morceaux)
    r, n = np.random.default_rng(seed), int(step * SR)
    out = []
    for _ in range(int(sec * speed / step) + 1):
        x = np.arange(n) / SR
        y = 0.04 * r.normal(size=n) * np.exp(-x * 30)
        for note in r.integers(40, 88, 3):
            f = 440 * 2 ** ((note - 69) / 12)
            y += sum(np.sin(2 * np.pi * f * k * x + r.uniform(0, 6)) / k for k in (1, 2, 3)) * 0.1 * np.exp(-x * 4)
        out.append(y)
    y = np.concatenate(out).astype(np.float32)
    return np.interp(np.arange(0, len(y) - 1, speed), np.arange(len(y)), y).astype(np.float32)[:int(sec * SR)] if speed != 1 else y[:int(sec * SR)]


def room(y: np.ndarray, snr: float = 6, seed: int = 1) -> np.ndarray:
    """Le même son, entendu par un micro : un peu d'écho, et du bruit."""
    z = y + 0.35 * np.roll(y, 517) + 0.2 * np.roll(y, 1311)
    return (z + np.random.default_rng(seed).normal(size=len(z)) * np.sqrt((z ** 2).mean()) * 10 ** (-snr / 20)).astype(np.float32)


SONGS = {i: song(i) for i in range(1, 7)}
PTS = {i: E.points(y, SR) for i, y in SONGS.items()}
OTHER = song(99)


def mixed(parts, fade: float = 4.0):
    """Des morceaux enchaînés : (son, où commence chacun)."""
    n, out, at = int(fade * SR), np.zeros(0, np.float32), []
    for y in parts:
        a = max(0, len(out) - n) if at else 0
        new = np.zeros(a + len(y), np.float32)
        new[:len(out)] = out
        g = np.ones(len(y), np.float32)
        if at:
            g[:n] = np.linspace(0, 1, n)
            new[a:len(out)] *= np.linspace(1, 0, len(out) - a)
        new[a:] += y * g
        at.append(a / SR)
        out = new
    return out, at


class DansTaMusique(unittest.TestCase):
    def test_le_bon_morceau_au_bon_endroit(self):
        book = Annuaire([(i, p, 0) for i, p in PTS.items()])
        for k, a, v in ((3, 20, 1.0), (5, 7, 1.0), (2, 30, 1.03)):
            y = song(k, 60, v)[int(a * SR):int((a + 12) * SR)] if v != 1 else SONGS[k][a * SR:(a + 12) * SR]
            r = book.ask(E.points(y, SR))
            self.assertEqual((r.key, r.sure), (k, True), (k, v, r))
            self.assertAlmostEqual(r.speed, v, delta=0.012)
            if v == 1:
                self.assertAlmostEqual(r.at, a, delta=0.4)
        r = book.ask(E.points(OTHER[10 * SR:22 * SR], SR))
        self.assertFalse(r and r.sure, r)

    def test_rien_a_comparer(self):
        none = np.zeros((0, 2), np.int32)
        self.assertIsNone(Annuaire([]).ask(PTS[1][:400]))
        self.assertIsNone(Annuaire([(1, none, 0), (2, None, 0)]).ask(PTS[1][:400]))
        self.assertIsNone(Annuaire([(1, PTS[1], 0)]).ask(none))

    def test_beaucoup_de_morceaux_a_la_fois(self):
        """Plusieurs blocs, interrogés par plusieurs fils en même temps."""
        r = np.random.default_rng(4)
        fake = [(100 + i, np.stack([np.sort(r.integers(0, 9000, 400)), r.integers(0, 200, 400)], 1).astype(np.int32), 0) for i in range(650)]
        book, got = Annuaire(fake + [(i, p, 0) for i, p in PTS.items()]), {}
        self.assertEqual((len(book.blocks), book.n), (3, 656))

        def one(k):
            got[k] = book.ask(E.points(SONGS[k][15 * SR:27 * SR], SR)).key
        ts = [threading.Thread(target=one, args=(k,)) for k in PTS]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(got, {k: k for k in PTS})


class TracklistDunMix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Path(tempfile.mkdtemp())
        cls.y, cls.at = mixed([SONGS[1][:45 * SR], SONGS[4][5 * SR:50 * SR], OTHER[:45 * SR], SONGS[2][:45 * SR]])
        sf.write(cls.d / "Mix.wav", cls.y * 0.5, SR)
        cls.book = Annuaire([(i, p, 0) for i, p in PTS.items()])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def test_les_morceaux_et_les_minutes(self):
        mix, seen = T.open_mix(self.d / "Mix.wav"), []
        self.assertAlmostEqual(mix.dur, len(self.y) / SR, delta=0.3)
        hits = T.find(mix, self.book, PTS.get, progress=lambda part, h: seen.append(part))
        self.assertEqual([h.key for h in hits], [1, 4, 2])
        for h, want in zip(hits, (self.at[0], self.at[1], self.at[3])):
            self.assertAlmostEqual(h.start, want, delta=5)
        self.assertAlmostEqual(hits[1].at, 5 + hits[1].start - self.at[1], delta=0.5)              # où il en est dans son fichier
        (a, b), = T.holes(hits, mix.dur)
        self.assertTrue(self.at[2] - 4 < a < self.at[2] + 8 and self.at[3] - 4 < b < self.at[3] + 6, (a, b, self.at))
        self.assertTrue(seen and all(0 <= x <= 1.001 for x in seen))
        self.assertEqual(mix.wave[:4], waves.MAGIC)
        mix.close()
        mix.close()

    def test_arret_et_fichiers_illisibles(self):
        here = Path(tempfile.gettempdir())
        old, other = here / (T.LEFT + "vieux.pcm"), here / (T.LEFT + "en-cours.pcm")
        for f in (old, other):
            f.write_bytes(b"x")
        os.utime(old, (time.time() - 1e5,) * 2)
        mix = T.open_mix(self.d / "Mix.wav")
        self.assertEqual((old.exists(), other.exists(), Path(mix.raw).exists()), (False, True, True))      # celui d'une recherche coupée s'efface
        other.unlink()
        self.assertEqual(T.find(mix, self.book, PTS.get, stop=lambda: True), [])
        mix.close()
        self.assertFalse(Path(mix.raw).exists())
        (self.d / "faux.mp3").write_bytes(os.urandom(20000))
        for bad in ("faux.mp3", "absent.mp3"):
            with self.assertRaises(T.Unreadable):
                T.open_mix(self.d / bad)

    def test_un_bout_du_mix(self):
        y = T.piece(self.d / "Mix.wav", 30, 12)
        self.assertAlmostEqual(len(y) / SR, 12, delta=0.2)
        self.assertGreater(np.corrcoef(y[:SR * 5], self.y[30 * SR:35 * SR])[0, 1], 0.95)

    def test_texte_et_feuille_cue(self):
        rows = [{"s": 0, "a": "Showtek", "b": 'FTS "Live"'}, {"s": 75.5, "a": "", "b": ""}, {"s": 3725, "a": "", "b": "Sans artiste"}]
        self.assertEqual(entendus.text(rows), '0:00 Showtek - FTS "Live"\n1:15 ID - ID\n1:02:05 Sans artiste\n')
        c = entendus.cue(rows, Path("Mon mix.mp3"), "Mon mix")
        self.assertIn('FILE "Mon mix.mp3" MP3', c)
        self.assertIn("TITLE \"FTS 'Live'\"", c)
        self.assertIn("INDEX 01 01:15:37", c)
        self.assertIn("INDEX 01 62:05:00", c)
        self.assertEqual(c.count("\r\n"), c.count("\n"))


class Application(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Path(tempfile.mkdtemp())
        (cls.d / "Dl").mkdir()
        for i in range(1, 5):
            p = cls.d / "Dl" / f"Artiste {i} - Titre {i}.flac"
            sf.write(p, SONGS[i] * 0.6, SR)
            t = tags.read_track(p)
            t.artist, t.title, t.genre, t.year, t.rating = f"Artiste {i}", f"Titre {i}", "Hardstyle", "2024", 3
            tags.write_track(p, t)
        s = Settings.load()
        s.source_dir, s.dest_dir, s.online_lookup, s.fetch_covers, s.find_voice, s.style_by_ear = str(cls.d / "Dl"), str(cls.d / "Bib"), False, False, False, False
        s.save()
        cls.st = Studio()
        cls.srv = serve(cls.st)
        cls.ev = []
        cls.st._emit = cls.ev.append
        for go in (cls.st.api_analyze, cls.st.api_apply, cls.st.api_hear_ready):
            go()
            cls.wait()
        cls.by = {t.title: t.uid for t in cls.st.lib}

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.st.close()
        shutil.rmtree(cls.d, ignore_errors=True)

    @classmethod
    def wait(cls, sec=90):
        end = time.time() + sec
        while cls.st.jobs and time.time() < end:
            time.sleep(0.02)
        assert not cls.st.jobs, cls.st.jobs

    def setUp(self):
        self.ev.clear()

    def ask(self, path, data=None, **head):
        q = urllib.request.Request(f"http://127.0.0.1:{self.srv.port}{path}", data=data, headers={"X-Token": self.srv.token, **head})
        with urllib.request.urlopen(q, timeout=20) as r:
            return r.status, dict(r.headers), r.read()

    def listen(self, y, rate=22050, upto=99):
        """Le micro, comme la page l'envoie : des paquets d'une demi-seconde. Rend (numéro, dernière réponse)."""
        from core import analysis
        raw = (np.clip(analysis.resample(y, SR, rate) * 0.5, -1, 1) * 32767).astype("<i2")
        id, r, n = self.st.api_hear_start(rate)["id"], None, rate // 2
        for i in range(0, min(len(raw), int(upto * rate)), n):
            r = json.loads(self.ask(f"/ecoute/{id}", raw[i:i + n].tobytes())[2])["data"]
            if r["state"] != "listen":
                break
        return id, r

    def test_1_pret_et_pas_de_travail_en_trop(self):
        """Une fois prêt, plus rien ne se relance : ni tâche, ni réveil (un fil par appel, c'était l'ordinateur à genoux)."""
        d = self.st.api_hear_ready()
        self.assertEqual((d["n"], d["ready"], d["less"], d["online"], d["key"]), (4, 4, 0, False, False))
        self.assertNotIn("annuaire", self.st.jobs)
        n = threading.active_count()
        for _ in range(40):
            self.st.api_hear_ready()
            self.st._open_book()
        self.assertLessEqual(threading.active_count(), n + 1)
        self.assertFalse([e for e in self.ev if e["ev"] == "job"])

    def test_2_au_micro(self):
        id, r = self.listen(room(SONGS[3][18 * SR:42 * SR]))
        self.assertEqual((r["state"], r["best"]["uid"]), ("found", self.by["Titre 3"]))
        self.assertLess(r["sec"], 10)
        self.assertAlmostEqual(r["best"]["at"], 18 + r["sec"], delta=1)                             # là où il en est maintenant
        L = self.st.api_hear_list()["items"]
        self.assertEqual((L[0]["title"], L[0]["st"], L[0]["uids"], L[0]["by"]), ("Titre 3", "ok", [self.by["Titre 3"]], "toi"))
        self.listen(room(SONGS[3][30 * SR:54 * SR], seed=2))
        self.assertEqual(len(self.st.api_hear_list()["items"]), len(L))                             # le même tout de suite après : une seule ligne
        self.assertTrue(any(e["ev"] == "heard" for e in self.ev))
        self.assertEqual(self.st.api_hear_drop(L[0]["id"])["items"], L[1:])

    def test_3_inconnu_bruit_et_silence(self):
        for y, quiet in ((room(OTHER[5 * SR:30 * SR]), False), (np.random.default_rng(3).normal(size=25 * SR).astype(np.float32) * 0.1, False), (np.zeros(25 * SR, np.float32), True)):
            _, r = self.listen(y)
            self.assertEqual((r["state"], r["quiet"]), ("none", quiet))
            self.assertLess(r["sec"], 23)
        id, r = self.listen(room(SONGS[2][10 * SR:34 * SR]), upto=3.4)                              # arrêté à la main avant la première réponse
        self.assertEqual(r["state"], "listen")
        self.assertIn(self.st.api_hear_stop(id)["state"], ("found", "none", "maybe"))
        self.assertEqual(json.loads(self.ask("/ecoute/perdu", b"\0" * 400)[2])["data"], {"state": "off"})
        self.assertEqual(self.st.api_hear_stop("perdu"), {"state": "off"})

    def test_4_en_ligne_avec_ta_cle(self):
        id, _ = self.listen(room(OTHER[5 * SR:30 * SR]))
        with self.assertRaisesRegex(UserError, "clé AudD"):
            self.st.api_hear_online(id)
        asked = []

        def ask(a, y, sr):
            a.used += 1
            asked.append(len(y) / sr)
            return Match("Deezer", title="Opus", artist="Eric Prydz", label="Pryda", year="2015", duration=540, preview="/extrait/deezer/1", link="https://d/1", thumb="https://d/1.jpg"), True
        self.st.s.audd_token = "essai"
        try:
            with mock.patch.object(AudD, "ask", ask):
                x = self.st.api_hear_online(id)["found"]
                self.assertEqual((x["artist"], x["title"], x["st"], x["label"], x["by"], x["preview"]), ("Eric Prydz", "Opus", "non", "Pryda", "AudD", "/extrait/deezer/1"))
                self.assertAlmostEqual(asked[0], 12, delta=0.1)                                     # douze secondes, pas plus
            with mock.patch.object(AudD, "ask", lambda a, y, sr: (None, True)):
                self.assertIsNone(self.st.api_hear_online(id)["found"])
            with mock.patch.object(AudD, "ask", lambda a, y, sr: (None, False)), self.assertRaisesRegex(UserError, "ne répond pas"):
                self.st.api_hear_online(id)
            with self.assertRaisesRegex(UserError, "réécoute"):
                self.st.api_hear_online("perdu")
            self.st.seeker.audd.used = AudD.PER_RUN                                                 # ton crédit n'est jamais vidé en douce
            d = self.st.api_hear_ready()
            self.assertEqual((d["online"], d["key"], "recherches" in d["why"]), (False, True, True))
        finally:
            self.st.s.audd_token = ""

    def mix(self, name="Mon mix.wav"):
        y, at = mixed([SONGS[1][:45 * SR], SONGS[4][:45 * SR], OTHER[:50 * SR], SONGS[2][:45 * SR]])
        sf.write(self.d / name, y * 0.5, SR)
        return self.d / name, at

    def test_5_la_tracklist_d_un_mix(self):
        st, (f, _) = self.st, self.mix()
        id = st.api_tl_start(str(f))["id"]
        self.wait()
        x = st.api_tl(id)
        self.assertEqual([(r["title"], r["uid"], r["by"], r["sure"]) for r in x["rows"]], [(t, self.by[t], "toi", True) for t in ("Titre 1", "Titre 4", "Titre 2")])
        self.assertEqual((x["title"], x["here"], x["n"], len(x["gaps"]), x["tries"], x["less"]), ("Mon mix", True, 3, 1, [1], 0))
        self.assertTrue(any(e["ev"] == "tl" and e.get("done") and e["n"] == 3 for e in self.ev))
        self.assertEqual(st.api_tl_start(str(f)), {"id": id, "old": True})                           # déjà fait : rien à recalculer
        self.assertNotIn("tracklist", st.jobs)
        # dans le lecteur : le mix par tranches, et son onde
        c, h, raw = self.ask(f"/lu/{id}", Range="bytes=100-299")
        self.assertEqual((c, h["Content-Range"], len(raw)), (206, f"bytes 100-299/{f.stat().st_size}", 200))
        self.assertEqual(self.ask(f"/onde/lu/{id}")[2][:4], waves.MAGIC)
        for bad in ("/lu/perdu", "/onde/lu/perdu"):
            with self.assertRaises(urllib.error.HTTPError):
                self.ask(bad)
        # le passage sans nom, écrit à la main ; un début déplacé ; une erreur enlevée
        (a, b), = x["gaps"]
        for bad in ("", "   ", "Pas de tiret"):
            with self.assertRaisesRegex(UserError, "Artiste - Titre"):
                st.api_tl_name(id, a, b, bad)
        x = st.api_tl_name(id, a, b, "Mon copain - Bootleg")
        self.assertEqual(([r["title"] for r in x["rows"]], x["gaps"], x["rows"][2]["by"]), (["Titre 1", "Titre 4", "Bootleg", "Titre 2"], [], "main"))
        s = x["rows"][1]["s"]
        y = st.api_tl_edit(id, start=[s, s + 3.5])["rows"][1]
        self.assertAlmostEqual(y["s"], s + 3.5, delta=0.11)
        self.assertAlmostEqual(y["at"], x["rows"][1]["at"] + 3.5, delta=0.2)
        t = st.api_tl_text(id)["text"]
        self.assertTrue(t.startswith("0:00 Artiste 1 - Titre 1\n") and "Mon copain - Bootleg" in t, t)
        for kind, ext in (("txt", ".txt"), ("cue", ".cue")):
            p = Path(st.api_tl_save(id, kind)["path"])
            self.assertEqual(p, f.with_suffix(ext))
            self.assertIn("Bootleg", p.read_text(encoding="utf-8-sig"))
        x = st.api_tl_edit(id, drop=x["rows"][3]["s"], name="  Le réveillon ")
        self.assertEqual((x["title"], [r["title"] for r in x["rows"]], len(x["gaps"])), ("Le réveillon", ["Titre 1", "Titre 4", "Bootleg"], 1))
        # chercher à nouveau garde ce que tu as écrit
        self.ev.clear()
        st.api_tl_start(str(f), again=True)
        self.wait()
        x = st.api_tl(id)
        self.assertEqual((x["title"], [r["title"] for r in x["rows"]]), ("Le réveillon", ["Titre 1", "Titre 4", "Bootleg", "Titre 2"]))
        self.assertEqual([(y["id"], y["n"]) for y in st.api_tls()["items"]], [(id, 4)])
        # le fichier n'est plus là : la tracklist reste
        f.rename(f.with_name("Ailleurs.wav"))
        x = st.api_tl(id)
        self.assertEqual((x["here"], x["n"]), (False, 4))
        with self.assertRaises(urllib.error.HTTPError):
            self.ask(f"/lu/{id}")
        self.assertEqual(st.api_tl_delete(id)["items"], [])
        with self.assertRaises(UserError):
            st.api_tl(id)

    def test_6_les_passages_en_ligne(self):
        st, (f, _) = self.st, self.mix("Autre mix.wav")
        id = st.api_tl_start(str(f))["id"]
        self.wait()
        with self.assertRaisesRegex(UserError, "clé AudD"):
            st.api_tl_online(id)
        st.s.audd_token, asked = "essai", []

        def ask(a, y, sr):
            a.used += 1
            asked.append(y)
            return Match("AudD", title="Opus", artist="Eric Prydz"), True
        try:
            with mock.patch.object(AudD, "ask", ask):
                self.assertEqual(st.api_tl_online(id), {"n": 1})
                self.wait()
                x = st.api_tl(id)
                self.assertEqual(([r["title"] for r in x["rows"]], x["rows"][2]["by"], x["gaps"]), (["Titre 1", "Titre 4", "Opus", "Titre 2"], "AudD", []))
                self.assertGreater(np.abs(asked[0]).max(), 0.05)                                     # c'est bien un bout du mix
                with self.assertRaisesRegex(UserError, "Aucun passage"):
                    st.api_tl_online(id)
            st.api_tl_edit(id, drop=x["rows"][2]["s"])

            def broke(a, y, sr):
                a.why = "Ton crédit AudD est épuisé."
                return None, False
            self.ev.clear()
            with mock.patch.object(AudD, "ask", broke):
                st.api_tl_online(id)
                self.wait()
            self.assertTrue(any("épuisé" in str(e.get("msg")) for e in self.ev), self.ev)
            self.assertEqual(st.api_tl(id)["n"], 3)
        finally:
            st.s.audd_token = ""
        st.api_tl_delete(id)

    def test_7_fichiers_illisibles_et_mix_deja_dans_la_liste(self):
        st = self.st
        for bad in (str(self.d / "pas là.mp3"), ""):
            with self.assertRaises(UserError):
                st.api_tl_start(bad)
        (self.d / "faux.mp3").write_bytes(os.urandom(20000))
        st.api_tl_start(str(self.d / "faux.mp3"))
        self.wait()
        self.assertTrue(any("faux.mp3" in str(e.get("msg")) for e in self.ev), self.ev)
        self.assertEqual(st.api_tls()["items"], [])
        t = st.lib[0]
        id = st.api_tl_start(uid=t.uid)["id"]                                                        # un long fichier déjà rangé
        self.wait()
        self.assertEqual(st.api_tl(id)["path"], str(t.path))
        st.api_tl_delete(id)

    def test_8_un_morceau_arrive_pendant_une_tracklist(self):
        """Ta musique change pendant la recherche : celle qui court garde son annuaire jusqu'au bout."""
        st = self.st
        book = st._open_book()
        t = st.lib[0]
        old, t.bpm = t.bpm, (t.bpm or 120) + 7
        try:
            new = st._open_book()
            self.assertIsNot(new, book)
            self.assertEqual(book.ask(E.points(SONGS[2][20 * SR:32 * SR], SR)).key, self.by["Titre 2"])
        finally:
            t.bpm = old
        memo.audio_key(t.path)
        with mock.patch.object(entendre, "IDLE", 0.05):                                              # sans servir : la mémoire est rendue
            st._book_end.cancel()
            st._book_end = None
            st._open_book()
            time.sleep(0.4)
            self.assertIsNone(st._book)
        self.assertEqual(st._open_book().n, 4)


class Oreille(unittest.TestCase):
    def test_un_hasard_ne_revient_pas_au_meme_endroit(self):
        e = Ear(22050, "micro")
        e.best, e.seen = {"uid": 7, "at0": 30.0}, [(7, 30.0), (8, 12.0)]
        e.end()
        self.assertEqual(e.state, "none")
        e.seen.append((7, 48.0))                                                                     # le même morceau, mais ailleurs
        e.end()
        self.assertEqual(e.state, "none")
        e.seen.append((7, 30.6))
        e.end()
        self.assertEqual(e.state, "maybe")


if __name__ == "__main__":
    unittest.main()
