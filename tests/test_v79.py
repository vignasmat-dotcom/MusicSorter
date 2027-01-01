"""Version 7.9 : « Dans le même genre », classements par style, et suivre un label."""
from __future__ import annotations

import io
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_HOME = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _HOME
os.environ["HOME"] = os.environ["USERPROFILE"] = _HOME

from app.studio import Studio, UserError  # noqa: E402
from core import classements as C, labels as L, oreille, tags, voisins as V  # noqa: E402
from core.config import Settings  # noqa: E402
from core.genres import GenreMapper  # noqa: E402
from core.http import HttpCache  # noqa: E402
from core.model import Track  # noqa: E402

SR = 22050
DAY = 86400


def beat(bpm: float, tone: float, seed: int = 0, sec: float = 30, hard: float = 0.9, tune: bool = False) -> np.ndarray:
    """Un faux morceau : kick, charley et une nappe (`tune` : une mélodie à lui, pour ne pas être pris pour un doublon)."""
    r, x = np.random.default_rng(seed), np.arange(int(sec * SR)) / SR
    if tune:
        tone = tone * 2 ** (r.integers(0, 12, 64)[(x * bpm / 60).astype(int) % 64] / 12)
    p = (x * bpm / 60) % 1
    y = hard * np.exp(-p * 9) * np.sin(2 * np.pi * 52 * x) + 0.12 * np.exp(-((p + 0.5) % 1) * 30) * r.normal(size=len(x))
    for k in (1, 1.5, 2):
        y += 0.12 * np.sin(2 * np.pi * tone * k * x + k) * (0.6 + 0.4 * np.sin(2 * np.pi * x * bpm / 480))
    return (y / np.abs(y).max() * 0.8).astype(np.float32)


def mp3(y: np.ndarray) -> bytes:
    b = io.BytesIO()
    sf.write(b, y, SR, format="MP3")
    return b.getvalue()


SOUNDS = {"dur": mp3(beat(150, 110, 1)), "doux": mp3(0.5 * np.sin(2 * np.pi * 220 * np.arange(30 * SR) / SR).astype(np.float32) * np.linspace(0.2, 1, 30 * SR).astype(np.float32)), "proche": mp3(beat(150, 110, 1, hard=0.85))}


class Deezer:
    """Un petit Deezer : ce qu'il faut pour les classements, les voisins et les labels."""
    BASE = "https://api.deezer.com"

    def __init__(self):
        self.asked: Counter = Counter()
        self.off = False
        self.cache = None
        self.lists: dict = {}
        self.tracks: dict = {}
        self.artists: dict = {}
        self.albums: dict = {}
        self.apple: list = []
        self.http = self

    def track(self, id, artist, title, rank=100, dur=200, sound="", add=None):              # noqa: A002
        t = {"id": id, "title": title, "duration": dur, "rank": rank, "artist": {"id": abs(hash(artist)) % 10 ** 6, "name": artist}, "album": {"id": id * 10, "cover_medium": f"https://c/{id}"}}
        if sound:
            t["preview"] = f"https://cdnt-preview.dzcdn.net/{sound}/{id}.mp3"
        if add is not None:
            t["time_add"] = int(time.time() - add * DAY)
        self.tracks[id] = t
        return t

    def get_json(self, url, params=None, use_cache=True, headers=None, now=False):          # noqa: ARG002
        if self.off:
            return None
        params, path = params or {}, url.replace(self.BASE, "")
        self.asked[re.sub(r"\d+", "#", path)] += 1
        if "itunes.apple.com" in url:
            return {"feed": {"entry": [{"im:name": {"label": t}, "im:artist": {"label": a}} for a, t in self.apple]}}
        if path == "/search/playlist":
            return {"data": [p for p in self.lists.values() if params["q"].split()[0] in p["title"].lower()]}
        if m := re.fullmatch(r"/playlist/(\d+)/tracks", path):
            return {"data": self.lists[int(m[1])]["tracks"]}
        if path == "/search/artist":
            return {"data": [a for a in self.artists.values() if params["q"].lower() in a["name"].lower()]}
        if m := re.fullmatch(r"/artist/(\d+)/(\w+)", path):
            return {"data": self.artists.get(int(m[1]), {}).get(m[2], [])}
        if m := re.fullmatch(r"/track/(\d+)", path):
            return self.tracks.get(int(m[1])) or {"error": {"code": 800}}
        if path == "/search" and (m := re.fullmatch(r'label:"(.*)"', params["q"])):
            xs = [{"album": {"id": i}, "artist": a["artist"]} for i, a in self.albums.items() if a.get("shown") and m[1].lower() in a["label"].lower()]
            return {"data": xs[params.get("index", 0):][:params["limit"]]}
        if m := re.fullmatch(r"/album/(\d+)", path):
            return self.albums.get(int(m[1])) or {"error": {"code": 800}}
        return {"data": []}

    def wake(self):
        self.asked["clic"] += 1

    def get_bytes(self, url, max_bytes=0):                                                  # noqa: ARG002
        self.asked["extrait"] += 1
        return None if "perime" in url else SOUNDS.get(url.split("/")[3])


def ago(days: int) -> str:
    return (date.today() - timedelta(days=days)).isoformat()


class Classements(unittest.TestCase):
    def setUp(self):
        self.d = d = Deezer()
        t = d.track
        fresh, old, twin = t(1, "Ran-D", "No Guts No Glory", 900000, add=10), t(2, "Zatox", "Vieux tube", 950000, add=900), t(3, "Sefa", "Seul", 100, add=5)
        d.lists = {n: {"id": n, "title": title, "nb_tracks": len(ts) + 20, "user": {"name": who}, "tracks": ts} for n, title, who, ts in (
            (11, "Hardstyle Top 100", "Deezer Dance Editor", [fresh, old, t(4, "X", "Karaoke Version", add=1)]),
            (12, "hardstyle 2027", "marc", [t(5, "Ran-D", "No Guts No Glory (Extended Mix)", 200, add=20), twin]),
            (13, "Raw Hardstyle", "jo", [t(6, "Warface", "Un raw", 999999, add=1)]),
            (14, "Hardstyle classics", "jo", [old]),
            (15, "Cuisine du monde", "x", [t(7, "Y", "Rien à voir", add=1)]))}
        m = GenreMapper()
        self.names = C.words("Hardstyle", m.also)
        self.others = ["rawstyle", "raw hardstyle", "hardstyle raw"]

    def test_le_plus_repris_et_le_plus_recent_devant(self):
        r = C.build("Hardstyle", self.names, self.others, self.d)
        self.assertEqual([x["t"] for x in r], ["No Guts No Glory", "Vieux tube", "Seul"])           # ni karaoké, ni rawstyle, ni cuisine
        self.assertEqual((r[0]["n"], r[0]["r"], r[0]["l"]), (2, 900000, "https://www.deezer.com/track/1"))      # ses deux versions ne font qu'une ligne
        self.assertTrue(r[0]["p"].startswith("/extrait/deezer/1?"))

    def test_un_style_precis_n_est_pas_un_style_large(self):
        self.assertTrue(C._says("Best of House 2027", ["house"], ["tech house", "deep house"]))
        self.assertFalse(C._says("Tech House Vibes", ["house"], ["tech house", "deep house"]))
        self.assertTrue(C._says("DnB bangers", C.words("Drum & Bass", {"Drum & Bass": ["drum and bass", "drum n bass", "dnbx", "dnb bangers"]}), []))

    def test_les_ventes_d_apple_comptent(self):
        self.d.apple = [("Sefa", "Seul")]
        self.assertEqual(C.APPLE["Trance"], 1051)
        with mock.patch.dict(C.APPLE, {"Hardstyle": 999}):
            r = C.build("Hardstyle", self.names, self.others, self.d, "BE")
        self.assertEqual([(x["t"], x["n"]) for x in r], [("No Guts No Glory", 2), ("Seul", 2), ("Vieux tube", 2)])      # (sans Apple, « Seul » est dernier)

    def test_sans_internet(self):
        self.d.off = True
        with self.assertRaises(ConnectionError):
            C.build("Hardstyle", self.names, self.others, self.d)

    def test_ce_qui_monte_et_ce_qui_entre(self):
        (Path(_HOME) / "MusicSorter" / "classements.json").unlink(missing_ok=True)
        e = lambda i: {"id": i, "a": f"A{i}", "t": f"T{i}", "d": 0, "c": "", "l": "", "r": 0, "p": "", "n": 1}        # noqa: E731
        now = time.time()
        with mock.patch.object(C.time, "time", lambda: now - 10 * DAY):
            x = C.keep("Hardstyle", [e(1), e(2), e(3)])
        self.assertEqual(C.moves(x), [])                                                             # rien à comparer la première fois
        with mock.patch.object(C.time, "time", lambda: now - 3600):
            x = C.keep("Hardstyle", [e(3), e(1), e(4)])
        self.assertEqual(C.moves(x), [2, -1, None])
        x = C.keep("Hardstyle", [e(1), e(3), e(4)])                                                  # refait une heure après : toujours comparé à l'ancien
        self.assertEqual(C.moves(x), [0, 1, None])
        self.assertTrue(C.fresh(C.load()["Hardstyle"]))
        for i in range(C.KEEP + 5):
            C.keep(f"Style {i}", [e(i)])
        self.assertEqual(len(C.load()), C.KEEP)


class MemeGenre(unittest.TestCase):
    def setUp(self):
        self.d = d = Deezer()
        d.cache = HttpCache(Path(tempfile.mkdtemp()) / "c.db")
        t = d.track
        mine = t(1, "Warface", "Live For This", 9, sound="dur")
        d.artists = {7: {"id": 7, "name": "Ran-D", "nb_fan": 90, "radio": [t(2, "D-Sturb", "Tout proche", 500, sound="proche"), t(3, "Calme", "Tout doux", 900, sound="doux"), mine],
                         "top": [t(4, "Ran-D", "Zombie", 800, sound="dur"), t(5, "Ran-D", "Mon titre (Remix)", 800, sound="dur")], "related": [{"id": 8, "name": "Rejecta"}]},
                     8: {"id": 8, "name": "Rejecta", "top": [t(10 + i, "Rejecta", f"Numéro {i}", 50, sound="doux") for i in range(9)]}, 9: {"id": 9, "name": "Ran-D", "nb_fan": 2}}
        self.t = Track(path=Path("x.mp3"), uid=1, artist="Ran-D & Inconnu", title="Mon titre", genre="Rawstyle", bpm=150, key="Am")
        y, sr = sf.read(io.BytesIO(SOUNDS["dur"]), dtype="float32")
        self.t.ear = oreille.portrait(y, sr, 5)

    def tearDown(self):
        self.d.cache.close()

    def test_qui_donne_le_ton(self):
        t = Track(path=Path("x"), artist="Daft Punk & Pharrell", title="Around the World (Westend Remix)")
        self.assertEqual(V.seeds(t), ["Westend", "Daft Punk", "Pharrell"])

    def test_des_noms_que_tu_n_as_pas(self):
        have = lambda a, t: (a, t) == ("Warface", "Live For This")                                   # noqa: E731
        r = V.names(self.t, self.d, [{"id": 99, "a": "Du classement", "t": "Un tube", "d": 200, "c": "", "l": "", "r": 1, "p": ""}], have)
        T = [x["t"] for x in r]
        self.assertTrue({"Tout proche", "Tout doux", "Zombie", "Un tube"} <= set(T), T)
        self.assertFalse({"Live For This", "Mon titre (Remix)"} & set(T))                            # déjà chez toi, et ses propres remixes
        self.assertEqual(sum(x["a"] == "Rejecta" for x in r), 5)                                     # cinq par artiste au plus

    def test_le_son_decide(self):
        seen = []
        r = V.search(self.t, self.d, [], [], lambda a, t: False, tell=lambda i, n, items: seen.append((i, n, items)))
        T = [x["title"] for x in r]
        self.assertEqual(set(T[:3]), {"Tout proche", "Zombie", "Live For This"})                     # les sons doux, pourtant plus écoutés, passent derrière
        self.assertGreaterEqual(r[0]["near"], 4)
        self.assertAlmostEqual(r[0]["bpm"], 150, delta=1)
        self.assertTrue(r[0]["cam"] and r[0]["preview"].startswith("/extrait/deezer/"))
        self.assertEqual(seen[-1][0], seen[-1][1])
        n = self.d.asked["extrait"]
        V.search(self.t, self.d, [], [], lambda a, t: False)
        self.assertEqual(self.d.asked["extrait"], n)                                                 # déjà écoutés : rien n'est retéléchargé

    def test_extrait_perime_illisible_ou_absent(self):
        e = C.entry(self.d.tracks[2])
        self.assertTrue(V.listen({**e, "u": "https://cdnt-preview.dzcdn.net/perime/2.mp3"}, self.d)["p"])      # on en redemande un frais
        x = C.entry(self.d.track(50, "A", "Sans extrait"))
        self.assertIsNone(V.listen(x, self.d))
        with mock.patch.object(self.d, "get_bytes", lambda u, m=0: b"pas du son" * 2000):
            self.assertIsNone(V.listen({**C.entry(self.d.track(51, "A", "Abîmé", sound="dur")), "u": "https://cdnt-preview.dzcdn.net/dur/51.mp3"}, self.d))

    def test_sans_internet_et_arret(self):
        self.d.off = True
        with self.assertRaises(ConnectionError):
            V.search(self.t, self.d, [], [], lambda a, t: False)
        self.d.off = False
        self.assertEqual(V.search(self.t, self.d, [], [], lambda a, t: False, stop=NS(is_set=lambda: True)), [])

    def test_chez_toi(self):
        def one(uid, title, sound):
            y, sr = sf.read(io.BytesIO(SOUNDS[sound]), dtype="float32")
            return Track(path=Path(f"{uid}"), uid=uid, artist="A", title=title, ear=oreille.portrait(y, sr, 5))
        lib = [one(2, "Pareil", "proche"), one(3, "Calme", "doux"), one(4, "Mon titre (Extended Mix)", "dur"), self.t, Track(path=Path("z"), uid=9, title="Pas écouté")]
        r = V.at_home(self.t, lib)
        self.assertEqual(r[0][0], 2)
        self.assertNotIn(4, [u for u, _ in r])                                                       # une autre version du même titre n'apprend rien
        self.assertEqual(V.at_home(Track(path=Path("z"), title="Pas écouté"), lib), [])


class Internet(unittest.TestCase):
    def test_un_clic_reessaie_tout_de_suite(self):
        """Hors ligne, le logiciel n'insiste plus pendant 25 s. Mais si tu cliques, il essaie pour de vrai."""
        import requests
        from core.http import HttpClient
        c, asked, up = HttpClient(), [], [False]

        def request(method, url, **k):                                                            # noqa: ARG001
            asked.append(url)
            if not up[0]:
                raise requests.exceptions.ConnectionError("coupé")
            return NS(status_code=200, json=lambda: {"ok": 1}, headers={})
        with mock.patch.object(c.session, "request", request), mock.patch.object(c, "_sleep", lambda s: None):
            for _ in range(3):
                self.assertIsNone(c.get_json("https://exemple.test/a", use_cache=False))
            self.assertTrue(c.offline)
            n, up[0] = len(asked), True
            self.assertIsNone(c.get_json("https://exemple.test/a", use_cache=False))
            self.assertEqual(len(asked), n)                                                       # internet est revenu, mais on ne le sait pas encore
            c.wake()
            self.assertEqual(c.get_json("https://exemple.test/a", use_cache=False), {"ok": 1})


class SansRythme(unittest.TestCase):
    """Un son très pur n'a pas de vrai sommet de rythme : la parabole donnait une période négative, et l'analyse ne finissait jamais."""

    def test_une_nappe_ne_bloque_pas_l_analyse(self):
        from core import analysis
        y = 0.5 * np.sin(2 * np.pi * 220 * np.arange(30 * SR) / SR).astype(np.float32) * np.linspace(0.2, 1, 30 * SR).astype(np.float32)
        out: list = []
        y2, sr = sf.read(io.BytesIO(mp3(y)), dtype="float32")
        th = threading.Thread(target=lambda: out.extend(analysis.tempo(x, sr) for x in (y, y2)), daemon=True)
        th.start()
        th.join(20)
        self.assertEqual(len(out), 2, "l'analyse tourne sans fin")
        self.assertTrue(all(b == 0 or 70 <= b <= 200 for b in out), out)

    def test_le_sommet_reste_a_une_trame(self):
        from core import analysis
        self.assertAlmostEqual(analysis._peak_interp(np.array([0.5, 1.0, 0.7]), 1), 1 + 0.5 * -0.2 / -0.8)
        for a in ([0.9, 0.8, 0.699], [0.9, 0.8, 0.701], [0.8, 0.8, 0.8], [0.7, 0.8, 0.9]):
            self.assertLessEqual(abs(analysis._peak_interp(np.array(a), 1) - 1), 1.0)
        self.assertEqual(analysis._peak_interp(np.array([1.0, 0.5]), 0), 0.0)

    def test_pas_de_doute_entre_un_style_et_lui_meme(self):
        from core import pipeline
        t = Track(path=Path("x.mp3"), artist="A", title="B", genre="Frenchcore", bpm=200)
        t._style_score, t._rival, t._heard = 2.9, ("Frenchcore", 2.8), [("Frenchcore", 0.3)]        # type: ignore[attr-defined]
        self.assertEqual(pipeline.shaky(t, Settings(), GenreMapper()), "")
        t._rival = ("Hardcore", 2.8)                                                                 # type: ignore[attr-defined]
        self.assertEqual(pipeline.shaky(t, Settings(), GenreMapper()), "Frenchcore ou Hardcore ?")


class SuivreUnLabel(unittest.TestCase):
    def setUp(self):
        (Path(_HOME) / "MusicSorter").mkdir(exist_ok=True)
        (Path(_HOME) / "MusicSorter" / "labels.json").unlink(missing_ok=True)
        self.d = d = Deezer()
        A = lambda i, n: {"id": i, "name": n}                                                        # noqa: E731

        def al(i, title, label, days, artist, shown=True):
            d.albums[i] = {"id": i, "title": title, "label": label, "release_date": ago(days), "record_type": "single", "nb_tracks": 2, "cover_big": "c", "link": "l", "artist": artist, "contributors": [artist], "shown": shown}
            return d.albums[i]
        ran, new, sub = A(1, "Ran-D"), A(2, "Tout nouveau"), A(3, "Sub Zero")
        al(900, "Sortie trouvée", "Dirty Workz", 5, new)
        al(100, "Vieille sortie", "Dirty Workz", 900, ran)
        al(901, "Cachée", "Dirty Workz", 3, ran, shown=False)                                        # pas dans la recherche : trouvée par l'artiste
        al(902, "Ailleurs", "Spinnin' Records", 2, ran, shown=False)
        al(903, "Co-édition", "DIRTY WORKZ / X-Bone", 20, sub, shown=False)
        al(905, "Bientôt", "Dirty Workz Records", -6, new)
        d.artists = {a["id"]: {**a, "nb_fan": 5, "albums": [{"id": i, "release_date": x["release_date"]} for i, x in d.albums.items() if x["artist"]["id"] == a["id"]]} for a in (ran, new, sub)}
        self.L = L.Labels(d)

    def test_les_noms(self):
        for a, b in (("Spinnin' Records", "SPINNIN RECORDS (NL)"), ("Armada Music", "Armada Music Bundles"), ("Dirty Workz", "Dirty Workz / X-Bone"), ("Ultra Records, LLC", "Ultra")):
            self.assertTrue(L.same(a, b), (a, b))
        for a, b in (("Spinnin' Records", "Spinnin' Deep"), ("", ""), ("Unknown", "Unknown"), ("White Label", "White Label"), ("Trance", "Trance Nation")):
            self.assertFalse(L.same(a, b), (a, b))
        self.assertEqual(L.of_library([{"label": "Armada Music"}, {"label": "ARMADA"}, {"label": "Armada Music"}, {"label": "Scantraxx"}, {"label": "White Label"}, {}]), [{"name": "Armada Music", "n": 3}, {"name": "Scantraxx", "n": 1}])

    def test_ses_sorties_meme_cachees(self):
        seen, early = [], []
        self.L.check(["Dirty Workz"], lambda n: ["Sub Zero"], tell=lambda i, n: seen.append((i, n)), show=lambda: early.append([x["titre"] for x in self.L.items(["Dirty Workz"], 60)]))
        self.assertEqual(early, [["Bientôt", "Sortie trouvée"]])                                      # les premières s'affichent sans attendre les autres
        r = self.L.items(["Dirty Workz"], 60)
        self.assertEqual([x["titre"] for x in r], ["Bientôt", "Cachée", "Sortie trouvée", "Co-édition"])
        self.assertEqual((r[0]["avenir"], r[1]["avenir"], r[1]["artistes"], r[1]["label"], seen), (True, False, ["Ran-D"], "Dirty Workz", [(0, 1)]))
        self.assertEqual([x["titre"] for x in self.L.items(["dirty workz records"], 10)], ["Bientôt", "Cachée", "Sortie trouvée"])
        self.L.seen([901])
        again = L.Labels(self.d)                                                                     # relu du disque
        self.assertEqual([x["vu"] for x in again.items(["Dirty Workz"], 60)], [False, True, False, False])
        n, total = self.d.asked["/album/#"], sum(self.d.asked.values())
        again.check(["Dirty Workz"])                                                                 # vérifié il y a peu : aucune question
        self.assertEqual(sum(self.d.asked.values()), total)
        again.check(["Dirty Workz"], force=True, show=lambda: self.fail("déjà montré"))
        self.assertEqual(self.d.asked["/album/#"], n)                                                # les fiches déjà lues ne sont pas redemandées
        self.assertGreater(again.last(["Dirty Workz"]), time.time() - 60)
        self.assertEqual(again.last(["Dirty Workz", "Jamais vu"]), 0)

    def test_sans_internet(self):
        self.d.off = True
        with self.assertRaises(ConnectionError):
            self.L.check(["Dirty Workz"])
        self.assertEqual(self.L.items(["Dirty Workz"]), [])
        (Path(_HOME) / "MusicSorter" / "labels.json").write_text('{"labels": 3', encoding="utf-8")       # fichier abîmé : on repart de zéro
        self.assertEqual(L.Labels(self.d).db, {"labels": {}, "albums": {}, "vus": []})


class Application(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        shutil.rmtree(Path(_HOME) / "MusicSorter", ignore_errors=True)
        cls.d = Path(tempfile.mkdtemp())
        (cls.d / "Dl").mkdir()
        for i, (a, title, seed, lab) in enumerate((("Ran-D", "Premier", 1, "Dirty Workz"), ("Zatox", "Deuxième", 2, "Armada Music"), ("Headhunterz", "Troisième", 3, ""))):
            p = cls.d / "Dl" / f"{a} - {title}.flac"
            sf.write(p, beat(150, 220, seed, 24 + 7 * i, tune=True), SR)
            t = tags.read_track(p)
            t.artist, t.title, t.genre, t.year, t.label, t.bpm = a, title, "Hardstyle", "2024", lab, 150
            tags.write_track(p, t)
        s = Settings.load()
        s.source_dir, s.dest_dir, s.online_lookup, s.fetch_covers, s.find_voice, s.style_by_ear = str(cls.d / "Dl"), str(cls.d / "Bib"), False, False, False, False
        s.save()
        cls.st = Studio()
        cls.ev = []
        cls.st._emit = cls.ev.append
        for go in (cls.st.api_analyze, cls.st.api_apply):
            go()
            cls.wait()
        for t, lab in zip(sorted(cls.st.lib, key=lambda t: t.title), ("Armada Music", "Dirty Workz", "")):
            t.label = lab

    @classmethod
    def tearDownClass(cls):
        cls.st.close()
        shutil.rmtree(cls.d, ignore_errors=True)

    @classmethod
    def wait(cls, sec=60):
        end = time.time() + sec
        while cls.st.jobs and time.time() < end:
            time.sleep(0.02)
        assert not cls.st.jobs, cls.st.jobs

    def setUp(self):
        self.ev.clear()
        self.net = Deezer()
        self.net.artists = {1: {"id": 1, "name": "Ran-D", "nb_fan": 3, "radio": [self.net.track(2, "D-Sturb", "Un autre", 5, sound="dur"), self.net.track(3, "Zatox", "Deuxième", 5, sound="dur")], "top": [], "related": []}}
        self.net.lists = {1: {"id": 1, "title": "Hardstyle Top 100", "nb_tracks": 40, "user": {"name": "Deezer"}, "tracks": [self.net.track(4, "Headhunterz", "Troisième (Extended Mix)", 9, add=3), self.net.track(5, "Nouveau", "Morceau", 8, add=3)]}}
        for p in (mock.patch.object(type(self.st), "seeker", NS(deezer=self.net)), mock.patch.object(type(self.st), "http", lambda s: self.net)):
            p.start()
            self.addCleanup(p.stop)
        self.st._labels = None
        self.st.s.online_lookup, self.st.s.follow_labels = True, []

    def sent(self, ev):
        return [e for e in self.ev if e["ev"] == ev]

    def test_meme_genre_de_bout_en_bout(self):
        t = next(t for t in self.st.lib if t.title == "Premier")
        self.assertEqual([x.ear for x in self.st.lib], ["", "", ""])                                  # rangés sans portrait, comme avec une ancienne version
        r = self.st.api_voisins(t.uid)
        self.assertEqual((r["title"], r["heard"], r["online"], r["home"], r["less"]), ("Premier", True, True, [], 2))
        self.wait()
        r = self.st.api_voisins_home(t.uid)                                                          # les deux autres ont été écoutés derrière
        self.assertEqual((r["less"], len(r["home"])), (0, 2))
        from core.library import Library
        self.assertTrue(all(len(x["ear"]) > 300 for x in Library(Path(self.st.s.dest_dir)).all()))          # et c'est gardé pour la prochaine fois
        last = self.sent("voisins")[-1]
        self.assertTrue(last["done"])
        self.assertEqual([x["title"] for x in last["items"]][:1], ["Un autre"])
        self.assertNotIn("Deuxième", [x["title"] for x in last["items"]])                            # tu l'as déjà
        self.net.off = True
        self.ev.clear()
        self.st.api_voisins(t.uid)
        self.wait()
        self.assertIn("internet", self.sent("voisins")[-1]["why"])
        self.st.s.online_lookup = False
        self.assertFalse(self.st.api_voisins(t.uid)["online"])
        self.assertNotIn("voisins", self.st.jobs)
        self.st.api_voisins_stop()

    def test_classement_de_bout_en_bout(self):
        C._path().unlink(missing_ok=True)
        r = self.st.api_chart("Hardstyle")
        self.assertEqual((r["items"], r["busy"]), ([], True))
        self.wait()
        c = self.sent("chart")[-1]["chart"]
        by = {x["title"]: x for x in c["items"]}
        self.assertEqual((by["Morceau"]["st"], by["Morceau"]["uids"]), ("non", []))
        self.assertIn(by["Troisième (Extended Mix)"]["st"], ("ok", "autre"))                         # ta version et la leur
        n = sum(self.net.asked.values())
        self.assertNotIn("busy", self.st.api_chart("Hardstyle"))                                     # fait aujourd'hui : rien n'est redemandé
        self.assertEqual(sum(self.net.asked.values()), n)
        self.assertEqual(self.st.api_charts()["mine"][0], {"style": "Hardstyle", "n": 3})                # rangé et dans la liste : compté une fois
        self.net.off = True
        self.ev.clear()
        r = self.st.api_chart("Hardstyle", again=True)
        self.assertEqual(len(r["items"]), 2)                                                         # hors ligne : l'ancien reste
        self.wait()
        self.assertEqual(len(self.sent("chart")[-1]["chart"]["items"]), 2)
        self.st.api_chart("Trance")
        self.wait()
        self.assertIn("internet", self.sent("chart")[-1]["why"])
        with self.assertRaises(UserError):
            self.st.api_chart("N'importe quoi")

    def test_labels_de_bout_en_bout(self):
        self.net.albums = {900: {"id": 900, "title": "Sortie", "label": "Dirty Workz", "release_date": ago(4), "record_type": "ep", "nb_tracks": 4, "artist": {"id": 1, "name": "Ran-D"}, "contributors": [], "shown": True}}
        ideas = self.st.api_follow()["ideas"]
        self.assertEqual([(x["name"], x["n"]) for x in ideas[:2]], [("Armada Music", 1), ("Dirty Workz", 1)])
        self.assertTrue(any(x.get("style") == "Hardstyle" for x in ideas[2:]))
        for bad in ("", "   ", "Unknown"):
            with self.assertRaises(UserError):
                self.st.api_follow_label(bad)
        with self.assertRaisesRegex(UserError, "Suis d'abord"):
            self.st.api_follow_check()
        r = self.st.api_follow_label("  Dirty   Workz ")
        self.assertEqual(r["follow"], ["Dirty Workz"])
        self.assertNotIn("Dirty Workz", [x["name"] for x in r["ideas"]])
        self.wait()
        self.assertTrue(self.sent("follow") and self.sent("settings"))
        x = self.st.api_follow()
        self.assertEqual([(i["titre"], i["label"], i["artistes"]) for i in x["items"]], [("Sortie", "Dirty Workz", ["Ran-D"])])
        self.assertIn("1 sortie chez tes labels", str([e.get("msg") for e in self.ev]))
        self.st.api_follow_seen([900])
        self.assertTrue(self.st.api_follow()["items"][0]["vu"])
        self.st.api_follow_label("DIRTY WORKZ RECORDS")                                              # le même, écrit autrement : une seule fois
        self.assertEqual(len(self.st.s.follow_labels), 1)
        self.wait()
        self.assertEqual(Settings.load().follow_labels, ["DIRTY WORKZ RECORDS"])
        self.ev.clear()
        self.st.api_follow_check(force=False, quiet=True)                                            # regardé tout seul : rien de neuf, on n'en parle pas
        self.wait()
        self.assertEqual([e["msg"] for e in self.sent("job") if e["state"] != "run"], [""])
        self.st.api_follow_check()                                                                   # toi, tu as cliqué : on te répond
        self.wait()
        self.assertEqual([e["msg"] for e in self.sent("job") if e["state"] == "end"][-1], "Rien de neuf chez tes labels.")
        self.net.off = True
        self.ev.clear()
        self.st.label_news().db["labels"][L.key("Dirty Workz")]["t"] = 0
        self.st.start_news()
        self.wait()
        self.assertEqual(self.sent("toast"), [])                                                     # pas d'internet au démarrage : aucun message
        self.st.api_follow_check()
        self.wait()
        self.assertIn("internet", str(self.sent("toast") + self.sent("job")))
        self.assertEqual(len(self.st.api_follow()["items"]), 1)                                      # et ce qu'on savait reste là
        self.assertEqual(self.st.api_follow_label("dirty workz", on=False)["follow"], [])
        self.st.start_news()                                                                         # aucun label : rien ne part
        self.assertNotIn("labels", self.st.jobs)


if __name__ == "__main__":
    unittest.main()
