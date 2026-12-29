"""Version 7.0 : reconnaître la musique au son, réanalyser, résultats refaits."""
from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
CFG = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = CFG

import soundfile as sf  # noqa: E402

from core import empreinte as E, memo  # noqa: E402
from core.config import APP_DIR, Settings  # noqa: E402
from core.genres import GenreMapper  # noqa: E402
from core.model import ST_READY, Track  # noqa: E402
from core.online import Match  # noqa: E402
from core.pipeline import Pipeline, fresh_style  # noqa: E402
from core.reconnaissance import clip_of, nameless  # noqa: E402

SR = 22050


def song(seed: int, sec: float = 70, speed: float = 1.0) -> np.ndarray:
    """Une mélodie au hasard, avec harmoniques et percussions : un vrai morceau, vu de l'empreinte."""
    r, n = np.random.default_rng(seed), int(0.24 * SR)
    out = []
    for _ in range(int(sec / 0.24)):
        x = np.arange(n) / SR
        y = 0.04 * r.normal(size=n) * np.exp(-x * 30)
        for note in r.integers(40, 88, 3):
            f = 440 * 2 ** ((note - 69) / 12)
            y += sum(np.sin(2 * np.pi * f * k * x + r.uniform(0, 6)) / k for k in (1, 2, 3)) * 0.1 * np.exp(-x * 4)
        out.append(y)
    y = np.concatenate(out).astype(np.float32)
    return np.interp(np.arange(0, len(y), speed), np.arange(len(y)), y).astype(np.float32) if speed != 1 else y


def mp3(y: np.ndarray) -> bytes:
    b = io.BytesIO()
    sf.write(b, y, SR, format="MP3")
    return b.getvalue()


SONGS = {i: song(i) for i in range(1, 5)}


class TestPrint(unittest.TestCase):
    def test_same_and_different(self):
        full = E.Song(E.points(SONGS[1], SR))
        v = full.find(E.points(SONGS[1][20 * SR:50 * SR], SR))
        self.assertTrue(v.same, v)
        self.assertAlmostEqual(v.at, 20, delta=0.1)
        for i in (2, 3, 4):
            self.assertTrue(full.find(E.points(SONGS[i][20 * SR:50 * SR], SR)).other)

    def test_other_speed(self):
        v = E.compare(E.points(song(1, speed=1.03), SR), E.points(SONGS[1][20 * SR:50 * SR], SR))
        self.assertTrue(v.same, v)
        self.assertAlmostEqual(v.speed, 1.03, delta=0.006)

    def test_kept_exactly(self):
        p = E.points(SONGS[1], SR)
        self.assertTrue((E.unpack(E.pack(p)) == p).all())
        self.assertLess(len(E.pack(p)), 9000)
        self.assertEqual(len(E.unpack("n'importe quoi")), 0)
        self.assertFalse(E.compare(E.points(np.zeros(SR), SR), p).same)


class TestNames(unittest.TestCase):
    def test_nameless(self):
        from core.model import Track
        for n in ("Piste 01", "track 3", "audio (2)", "7f3a9c21bd", "01", "Enregistrement 4", "videoplayback"):
            self.assertTrue(nameless(Track(path=Path(f"/x/{n}.mp3"), title=n)), n)
        for n in ("Titanium", "Track Of Time", "1999", "Audio Attack"):
            self.assertFalse(nameless(Track(path=Path(f"/x/{n}.mp3"), title=n)) and n != "1999", n)
        self.assertFalse(nameless(Track(path=Path("/x/a.mp3"), title="Track 3", artist="Burial")))

    def test_clip_address(self):
        self.assertEqual(clip_of(Match("Deezer", preview="/extrait/deezer/12?a=A&t=T%20U&d=200")), ("deezer", "12", "A", "T U", 200.0))
        self.assertEqual(clip_of(Match("iTunes", preview="https://audio-ssl.itunes.apple.com/x.m4a"))[0], "apple")
        self.assertIsNone(clip_of(Match("YouTube", preview="yt:abc")))


class Site(unittest.TestCase):
    """Un faux Deezer : des morceaux, avec leur vrai extrait."""
    base = 0

    def setUp(self):
        Site.base += 100                              # (les verdicts sont retenus par numéro de morceau)
        self.dir = Path(tempfile.mkdtemp())
        self.shop: dict[int, dict] = {}
        self.asked: list[str] = []
        self.calls = 0
        p = mock.patch("core.http.HttpClient._request", lambda me, method, url, **k: self.answer(method, url, **k))
        p.start()
        self.addCleanup(p.stop)
        self.s = Settings(use_itunes=False, use_youtube=False, use_audius=False, use_musicbrainz=False, use_spotify=False, use_discogs=False, fetch_covers=False)

    def sell(self, id: int, artist: str, title: str, n: int, genre: str = "House", dur: float = 70, album: str = "Album") -> None:       # noqa: A002
        n0, id = id, self.base + id                                      # noqa: A001
        self.shop[id] = {"id": id, "title": title, "artist": {"name": artist}, "album": {"id": id, "title": f"{album} {n0}"}, "duration": dur,
                         "preview": f"https://cdnt-preview.dzcdn.net/{id}.mp3", "_n": n, "_g": genre}

    def answer(self, method, url, params=None, data=None, files=None, **_k):
        self.asked.append(url)
        r = mock.Mock(status_code=200, headers={})
        js = None
        if "dzcdn" in url:
            self.calls += 1
            it = self.shop[int(url.rsplit("/", 1)[1][:-4])]
            r.iter_content = lambda n: [mp3(SONGS[it["_n"]][20 * SR:50 * SR])]
        elif "/search" in url:
            words = [w for w in params["q"].lower().split()]
            js = {"data": [x for x in self.shop.values() if all(w in f"{x['artist']['name']} {x['title']}".lower() for w in words)]}
        elif "/album/" in url:
            it = self.shop[int(url.rsplit("/", 1)[1])]
            js = {"id": it["id"], "title": it["album"]["title"], "genres": {"data": [{"name": it["_g"]}]}, "release_date": "2004-01-01", "label": "L", "tracks": {"data": []}}
        elif "/track/" in url:
            js = self.shop[int(url.rsplit("/", 1)[1])]
        elif "acoustid" in url:
            js = {"status": "ok", "results": [{"score": 0.95, "recordings": [{"id": "x", "title": "Le Vrai Titre", "artists": [{"name": "Le Vrai Artiste"}], "duration": 70, "sources": 5}]}]}
        elif "audd" in url:
            js = self.audd(data, files)
        else:
            return None
        r.json = lambda: js
        return r

    def audd(self, data, files):
        return {"status": "success", "result": None}

    def file(self, name: str, n: int) -> Path:
        f = self.dir / f"{name}.wav"
        sf.write(f, SONGS[n], SR)
        return f

    def run_one(self, path: Path, **s):
        for k, v in s.items():
            setattr(self.s, k, v)
        p = Pipeline(self.s, log=lambda *a: None)
        p.enricher.http.cache = None
        p.library_artists = lambda: set()
        return p, p.analyze([path])[0]


class TestAnalysis(Site):
    def test_namesake_is_replaced(self):
        """Deux « Heaven » : le nom et la durée ne suffisent pas, le son tranche."""
        self.sell(1, "Mauvais", "Heaven", 2, "Rock")
        self.sell(2, "Bonne", "Heaven", 1, "Trance")
        p, t = self.run_one(self.file("Heaven", 1))
        self.assertEqual((t.artist, t.title, t.genre), ("Bonne", "Heaven", "Trance"))
        self.assertEqual(t.album, "Album 2")
        self.assertEqual(t._sound, "oui")
        self.assertIn("reconnu à son empreinte", t.sources)

    def test_nobody_has_this_sound(self):
        self.sell(1, "Mauvais", "Heaven", 2, "Rock")
        p, t = self.run_one(self.file("Heaven", 1))
        self.assertEqual((t.artist, t.album), ("", ""))
        self.assertNotEqual(t.genre, "Rock")
        self.assertEqual(t._sound, "non")

    def test_sure_ones_are_not_downloaded(self):
        self.sell(1, "Bonne", "Heaven", 1, "Trance")
        self.run_one(self.file("Bonne - Heaven", 1))
        self.assertEqual(self.calls, 0)

    def test_verdict_is_remembered(self):
        self.sell(1, "Mauvais", "Heaven", 2)
        f = self.file("Heaven", 1)
        p, t = self.run_one(f)
        n = self.calls
        p, t = self.run_one(f)
        self.assertEqual(self.calls, n)

    def test_nameless_file(self):
        """« Piste 01 » : on ne cherche pas ce nom, AcoustID écoute."""
        self.sell(1, "Piste", "01", 2)
        self.sell(2, "Le Vrai Artiste", "Le Vrai Titre", 1, "Techno")
        with mock.patch("core.online.find_fpcalc", return_value="x"), mock.patch("core.reconnaissance.chromaprint", return_value="AQAA"):
            p, t = self.run_one(self.file("Piste 01", 1), acoustid_key="cle")
        self.assertEqual((t.artist, t.title, t.genre), ("Le Vrai Artiste", "Le Vrai Titre", "Techno"))

    def test_nameless_without_key(self):
        p, t = self.run_one(self.file("Piste 01", 1))
        self.assertEqual(t.title, "Piste 01")
        self.assertFalse([u for u in self.asked if "/search" in u])

    def test_paid_service_last(self):
        """AudD n'est appelé que pour un son que personne d'autre ne connaît, et s'arrête quand le crédit est vide."""
        got = []

        def audd(data, files):
            got.append(len(files["file"][1]))
            return {"status": "error", "error": {"error_code": 901}}
        self.audd = audd
        self.sell(1, "Bonne", "Heaven", 1)
        p, _t = self.run_one(self.file("Bonne - Heaven", 1), audd_token="cle")
        self.assertEqual(got, [])
        p, _t = self.run_one(self.file("Piste 02", 3), audd_token="cle")
        self.assertEqual(len(got), 1)
        self.assertLess(got[0], 700_000)
        self.assertIn("crédit", p.enricher.audd.why)
        self.assertFalse(p.enricher.audd.available)

    def test_file_says_something_else(self):
        """Le fichier a un vrai nom et le service en donne un autre : on propose, on n'écrit pas."""
        self.audd = lambda data, files: {"status": "success", "result": {"artist": "Abba", "title": "Waterloo"}}
        p, t = self.run_one(self.file("Modnyy - Disco Bootleg", 4), audd_token="cle")
        self.assertEqual((t.artist, t.title), ("Modnyy", "Disco Bootleg"))
        self.assertEqual(t._idea, "Abba – Waterloo")
        self.assertEqual(t._cands[0].title, "Waterloo")

    def test_switched_off(self):
        self.sell(1, "Mauvais", "Heaven", 2)
        self.run_one(self.file("Heaven", 1), check_sound=False)
        self.assertEqual(self.calls, 0)


class TestRedo(Site):
    def test_everything_again(self):
        self.sell(1, "Bonne", "Heaven", 1, "Trance")
        f = self.file("Bonne - Heaven", 1)
        p, t = self.run_one(f)
        t.genre = t.genre_raw = "Rap"
        t.bpm = 12
        t.rating, t.labels = 4, ["fin de soirée"]
        p.redo = True
        with mock.patch.object(memo, "get", side_effect=memo.get) as seen:
            n = p.redo_one(t)
        self.assertTrue(seen.called)
        self.assertEqual((n.uid, n.genre, n.status, n.rating, n.labels), (t.uid, "Trance", ST_READY, 4, ["fin de soirée"]))
        self.assertNotEqual(n.bpm, 12)

    def test_corrections_stay_if_asked(self):
        self.sell(1, "Bonne", "Heaven", 1, "Trance")
        p, t = self.run_one(self.file("Bonne - Heaven", 1))
        t.title, t.edited, t.genre, t._style_locked = "Mon Titre", True, "Rap", True
        p.redo = True
        n = p.redo_one(t, keep=True)
        self.assertEqual((n.title, n.genre, n.edited), ("Mon Titre", "Rap", True))
        n = p.redo_one(t, keep=False)
        self.assertEqual((n.title, n.genre, n.edited), ("Heaven", "Trance", False))


class TestStyles(unittest.TestCase):
    """Les styles arrivés avec la 7.0."""
    M = GenreMapper(APP_DIR / "styles.json")

    def test_names(self):
        for x, y in {"Disco": "Disco", "Nu Disco / Disco": "Nu Disco & Disco", "Funk / Soul": "Soul & Funk", "Funk": "Funk", "Soul": "Soul", "R&B/Soul": "R&B", "Rhythm & Blues": "R&B",
                     "Tecktonik": "Tecktonik", "Aleteo": "Aleteo & Guaracha", "Melodic House": "Melodic House", "Melodic House & Techno": "Melodic Techno", "Variété Française": "Variété française",
                     "Chanson": "Chanson française", "UK Hardcore": "UK Hardcore", "Gabber": "Hardcore", "No Wave": "No Wave", "New Wave": "New Wave", "Cold Wave": "Coldwave", "Drill & Bass": "Drill 'n' Bass",
                     "Drill": "Drill", "Rap": "Rap", "House": "House", "Techno": "Techno", "Hardstyle": "Hardstyle", "Rawstyle": "Rawstyle", "Deutschrap": "Rap allemand", "Bollywood": "Bollywood",
                     "DJ Tools / Acapellas": "DJ Tools", "Danse de salon": "Danses de salon", "Electro": "Électro"}.items():
            self.assertEqual(self.M.canonical(x), y, x)

    def test_well_made(self):
        import json
        from core.genres import norm_genre
        S, owner = json.loads((APP_DIR / "styles.json").read_text(encoding="utf-8"))["styles"], {}
        for k, v in S.items():
            self.assertFalse(set(k) & set('/\\:*?"<>|'), k)                       # un nom de dossier valable sous Windows
            self.assertTrue(not v.get("famille") or v["famille"] in S, k)
            self.assertTrue(all(x in S for x in v.get("recouvre", []) + v.get("vient_de", [])), k)
            for a in {norm_genre(x) for x in [k, *v["alias"]]}:
                self.assertEqual(owner.setdefault(a, k), k, a)                  # un nom ne mène qu'à un seul style
            self.assertTrue(k in self.M.colors or not v.get("depuis"), k)

    def test_words_in_titles(self):
        for x in ("Mambo Remix", "Halloween Edit", "Go Go Mix", "Milky Way Remix"):
            self.assertIsNone(self.M.title_style(x), x)
        self.assertEqual(self.M.title_style("Phonk House Remix"), "Phonk House")

    def test_already_sorted_elsewhere(self):
        t = Track(path=Path("/x/y.mp3"), title="A", artist="B", genre="Melodic Techno", genre_raw="Melodic House")
        self.assertEqual(fresh_style(t, self.M)[0], "Melodic House")                # (elle n'est pas de la même famille)

    def test_found_by_its_other_names(self):
        self.assertIn("gabber", self.M.also["Hardcore"])
        self.assertIn("vogue", self.M.also["Ballroom & Vogue"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
