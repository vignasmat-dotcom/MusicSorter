"""Tests 5.9 : onglet « Résultats » (autres infos trouvées, homonymes) et choix d'un résultat."""
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import Settings                                           # noqa: E402
from core.genres import GenreMapper                                        # noqa: E402
from core.model import Track                                               # noqa: E402
from core.online import Enricher                                           # noqa: E402


def jpeg(color, size=600):
    g = np.linspace(1.0, 0.35, size)[None, :, None] * np.linspace(1.0, 0.6, size)[:, None, None]
    arr = (np.array(color, float)[None, None, :] * g + 40 * (1 - g)).clip(0, 255).astype("uint8")
    b = io.BytesIO()
    Image.fromarray(arr).save(b, "JPEG")
    return b.getvalue()


def dz(i, title, artist, album, dur, color):
    return {"id": i, "title": title, "duration": dur, "artist": {"name": artist},
            "preview": f"https://cdn/preview{i}.mp3", "link": f"https://www.deezer.com/track/{i}",
            "album": {"id": i * 10, "title": album, "md5_image": "x", "cover_xl": f"https://cdn/{color}.jpg",
                      "cover_medium": f"https://cdn/{color}_s.jpg"}}


class FakeHttp:
    """« Selected » : le bon morceau (Charlotte de Witte) et deux homonymes."""
    def __init__(self):
        self.calls = []

    def get_json(self, url, params=None, use_cache=True, headers=None):
        p = params or {}
        q = " ".join(str(v) for v in p.values())
        self.calls.append((url, q))
        if url.endswith("api.deezer.com/search"):
            return {"data": [dz(1, "Selected", "Charlotte de Witte", "Selected EP", 300, "yellow"),
                             dz(2, "Selected", "Some Pop Singer", "Pop Hits", 180, "blue"),
                             dz(3, "Selected (Live)", "Rock Band", "Live 2001", 240, "red")]}
        if "/track/1" in url:
            return {"release_date": "2019-05-10", "track_position": 2, "isrc": "BE1234"}
        if "/album/10" in url:
            return {"genres": {"data": [{"name": "Techno/House"}]}, "label": "KNTXT",
                    "artist": {"name": "Charlotte de Witte"}, "nb_tracks": 4,
                    "md5_image": "x", "cover_xl": "https://cdn/yellow.jpg", "release_date": "2019-05-10",
                    "tracks": {"data": [{"id": 5}, {"id": 1}]}}
        if "/track/2" in url:
            return {"release_date": "2021-01-01", "track_position": 7}
        if "/album/20" in url:
            return {"genres": {"data": [{"name": "Pop"}]}, "label": "Major", "md5_image": "x",
                    "cover_xl": "https://cdn/blue.jpg"}
        if "itunes" in url:
            return {"results": [{"kind": "song", "trackId": 99, "trackName": "Selected",
                                 "artistName": "Charlotte de Witte", "collectionName": "Selected - EP",
                                 "releaseDate": "2019-05-10T07:00:00Z", "trackTimeMillis": 300000,
                                 "primaryGenreName": "Techno", "artworkUrl100": "https://a/green/100x100bb.jpg",
                                 "previewUrl": "https://a/p.m4a", "trackViewUrl": "https://music.apple.com/x"}]}
        return None

    def get_json_status(self, url, params=None, use_cache=True, headers=None):
        r = self.get_json(url, params, use_cache, headers)
        return (200 if r is not None else 0), r

    def get_bytes(self, url, max_bytes=0):
        for k, c in (("green", (0, 200, 0)), ("blue", (0, 0, 255)), ("yellow", (255, 255, 0))):
            if k in url:
                return jpeg(c, 1000)
        return None


class TestAlternatives(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.old = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = str(self.dir / "cfg")
        self.s = Settings()
        self.http = FakeHttp()
        self.enr = Enricher(self.s, GenreMapper(), self.http)

    def tearDown(self):
        if self.old is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self.old
        shutil.rmtree(self.dir, ignore_errors=True)

    def track(self):
        return Track(path=Path("Charlotte de Witte - Selected.mp3"), artist="Charlotte de Witte",
                     title="Selected", duration=301)

    def test_lists_homonyms_and_used(self):
        t = self.track()
        wrong = self.enr.deezer.details(self.enr.deezer.candidates("x", "Selected", 0)[1])   # le homonyme
        t._matches = [wrong]
        alts = self.enr.alternatives(t)
        self.assertTrue(alts[0].used)                                  # celui retenu, en premier
        self.assertEqual(alts[0].artist, "Some Pop Singer")
        names = [(m.source, m.artist) for m in alts]
        self.assertIn(("Deezer", "Charlotte de Witte"), names)
        self.assertIn(("Deezer", "Rock Band"), names)                  # même titre, autre artiste
        self.assertIn(("iTunes", "Charlotte de Witte"), names)
        self.assertEqual(len(names), len(set((m.source, m.artist, m.album) for m in alts)))   # pas de doublon
        right = [m for m in alts if m.source == "Deezer" and m.artist == "Charlotte de Witte"][0]
        self.assertGreater(right.score, [m for m in alts if m.artist == "Rock Band"][0].score)
        self.assertTrue(right.preview.startswith("/extrait/deezer/1?"))        # 6.4 : une adresse qui ne périme pas
        self.assertTrue(right.thumb.endswith("yellow_s.jpg"))
        # sans requête de détail pour la liste (rapide)
        self.assertFalse(any("/album/10" in u for u, _ in self.http.calls))

    def test_use_everything(self):
        t = self.track()
        t.album, t.year, t.genre = "Pop Hits", "2021", "Pop"
        right = [m for m in self.enr.alternatives(t) if m.source == "Deezer"
                 and m.artist == "Charlotte de Witte"][0]
        done = self.enr.use_match(t, right, {"cover", "album", "style"})
        self.assertEqual(t.album, "Selected EP")
        self.assertEqual(t.year, "2019")
        self.assertEqual(t.label, "KNTXT")
        self.assertEqual(t.tracknumber, 2)
        self.assertTrue(t.genre and t.genre != "Pop", t.genre)
        self.assertTrue(t.cover_file and Path(t.cover_file).exists())
        with Image.open(t.cover_file) as im:
            r, g, b = im.convert("RGB").getpixel((5, 5))
        self.assertGreater(r, 150)                                     # la pochette jaune
        self.assertIn("pochette", done)
        self.assertTrue(right.used)
        self.assertTrue(t.edited)

    def test_cover_only_and_identity(self):
        t = self.track()
        t.album = "Mon album"
        it = [m for m in self.enr.alternatives(t) if m.source == "iTunes"][0]
        self.enr.use_match(t, it, {"cover"})
        self.assertEqual(t.album, "Mon album")                         # rien d'autre ne change
        self.assertTrue(t.cover_file)
        other = [m for m in self.enr.alternatives(t) if m.artist == "Rock Band"][0]
        done = self.enr.use_match(t, other, {"identity"})
        self.assertEqual(t.artist, "Rock Band")
        self.assertIn("artiste", done)

    def test_precise_style_kept(self):
        """« Tout reprendre » ne remplace pas Hard Techno par le genre général de Deezer…"""
        t = self.track()
        t.genre = "Hard Techno"
        right = [m for m in self.enr.alternatives(t) if m.ids.get("deezer_track") == 1][0]
        done = self.enr.use_match(t, right, {"cover", "album", "style"})
        self.assertEqual(t.genre, "Hard Techno")
        self.assertTrue(any(d.startswith("style gardé") for d in done))
        # … sauf si on demande « le style seulement »
        self.enr.use_match(t, right, {"style"})
        self.assertEqual(t.genre, self.enr.style_of(right))

    def test_style_of(self):
        it = [m for m in self.enr.alternatives(self.track()) if m.source == "iTunes"][0]
        self.assertEqual(self.enr.style_of(it), self.enr.mapper.canonical("Techno") or "Techno")


if __name__ == "__main__":
    unittest.main()
