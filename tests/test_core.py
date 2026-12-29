"""Tests automatiques (hors ligne) : python -m unittest discover tests"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import analysis, keys, rekordbox, tags                          # noqa: E402
from core.config import Settings                                         # noqa: E402
from core.genres import GenreMapper                                      # noqa: E402
from core.library import undo_last                                       # noqa: E402
from core.model import Track                                             # noqa: E402
from core.organizer import render                                        # noqa: E402
from core.pipeline import Pipeline                                       # noqa: E402
from core.textutil import clean_title, parse_filename, safe_component    # noqa: E402

SR = 22050


def synth_song(root: int, minor: bool, bpm: float, seconds: float = 30.0) -> np.ndarray:
    """Petite chanson synthétique : accords tonals + basse + grosse caisse."""
    def tri(r, m=False):
        return [r, r + (3 if m else 4), r + 7]
    prog = [tri(root, True), tri(root, True), tri(root - 4), tri(root - 2)] if minor else \
        [tri(root), tri(root - 5), tri(root - 3, True), tri(root - 7)]
    n = int(seconds * SR)
    y = np.zeros(n)
    beat = 60 / bpm
    bar = 4 * beat
    t, i = 0.0, 0
    while t < seconds:
        for m in prog[i % len(prog)] + [prog[i % len(prog)][0] - 12]:
            f = 440 * 2 ** ((m - 69) / 12)
            tt = np.arange(int(bar * SR)) / SR
            s = sum(0.6 ** h * np.sin(2 * np.pi * f * (h + 1) * tt) for h in range(5))
            s *= np.minimum(1, tt * 30) * np.exp(-tt * 1.5) * 0.25
            a = int(t * SR)
            b = min(n, a + len(s))
            y[a:b] += s[:b - a]
        t += bar
        i += 1
    k = np.arange(int(0.15 * SR)) / SR
    kick = np.sin(2 * np.pi * (60 + 80 * np.exp(-k * 30)) * k) * np.exp(-k * 20)
    t = 0.0
    while t < seconds:
        a = int(t * SR)
        b = min(n, a + len(kick))
        y[a:b] += kick[:b - a]
        t += beat
    return (y / np.abs(y).max() * 0.8).astype(np.float32)


class TestKeys(unittest.TestCase):
    def test_camelot(self):
        self.assertEqual(keys.camelot(9, True), "8A")     # La mineur
        self.assertEqual(keys.camelot(0, False), "8B")    # Do majeur
        self.assertEqual(keys.camelot(11, False), "1B")   # Si majeur

    def test_parse(self):
        for txt, exp in (("Am", (9, True)), ("A minor", (9, True)), ("8A", (9, True)),
                         ("F#m", (6, True)), ("Bbm", (10, True)), ("Eb", (3, False)),
                         ("1d", (0, False)), ("La mineur", (9, True)), ("12B", (4, False))):
            self.assertEqual(keys.parse(txt), exp, txt)
        self.assertEqual(len(set(keys.ALL_KEYS)), 24)


class TestText(unittest.TestCase):
    def test_filename(self):
        self.assertEqual(parse_filename("01 - Daft Punk - One More Time"), ("Daft Punk", "One More Time", 1))
        self.assertEqual(parse_filename("Stromae - Alors on danse (Official Video) [VHjNhqh4WY0]"),
                         ("Stromae", "Alors on danse", 0))
        self.assertEqual(parse_filename("50 Cent - In Da Club")[0], "50 Cent")
        self.assertEqual(parse_filename("03. Intro"), ("", "Intro", 3))
        self.assertEqual(parse_filename("Jay-Z - Empire State Of Mind")[0], "Jay-Z")

    def test_clean(self):
        self.assertEqual(clean_title("Song (Official Music Video) [HD]"), "Song")
        self.assertEqual(clean_title("Song (Remix)"), "Song (Remix)")

    def test_safe(self):
        self.assertEqual(safe_component("AC/DC"), "AC-DC")
        self.assertEqual(safe_component("CON"), "_CON")
        self.assertEqual(safe_component("What? "), "What")


class TestGenres(unittest.TestCase):
    def test_mapping(self):
        m = GenreMapper()
        for raw, exp in (("Rap/Hip Hop", "Rap"), ("Deep House", "Deep House"), ("R&B", "R&B"),
                         ("Pop Rock", "Pop Rock"), ("Techno (Peak Time / Driving)", "Peak Time Techno"),
                         ("Melodic House & Techno", "Melodic Techno"), ("schranz", "Schranz"),
                         ("Drum & Bass", "Drum & Bass"), ("French Rap", "Rap FR"), ("Dance", "Électro")):
            self.assertEqual(m.canonical(raw), exp, raw)
        self.assertIsNone(m.canonical("Other"))
        self.assertEqual(m.resolve(["Other", "", "hard rock"])[0], "Hard Rock")

    def test_votes(self):
        m = GenreMapper()
        r = m.resolve_weighted
        self.assertEqual(r([("Dance", 1.5, True), ("tech house", 2.5, True), ("house", 2.5, True)])[0], "Tech House")
        self.assertEqual(r([("Techno", 3, True), ("hard techno", 2, False)])[0], "Hard Techno")
        self.assertEqual(r([("Techno", 3, True), ("hard techno", 0.4, False)])[0], "Techno")
        self.assertEqual(r([("seen live", 2, False), ("Dance", 1.5, True)])[0], "Électro")
        self.assertEqual(r([("Deep House", 6, True), ("Tech House", 3, True)])[0], "Deep House")
        self.assertTrue(m.needs_more(["Dance"]))
        self.assertTrue(m.needs_more(["Rap/Hip Hop"]))
        self.assertFalse(m.needs_more(["Tech House"]))


class TestTemplate(unittest.TestCase):
    def test_render(self):
        t = Track(path=Path("x.mp3"), artist="AC/DC", title="Highway to Hell", album="Highway to Hell",
                  year="1979", tracknumber=1, genre="Rock", key="A")
        p = render("{genre}/{albumartist}/[{year} - ]{album}/[{tracknumber:02} - ]{title}", t)
        self.assertEqual(p.as_posix(), "Rock/AC-DC/1979 - Highway to Hell/01 - Highway to Hell.mp3")
        t.year, t.tracknumber = "", 0
        p = render("{genre}/{albumartist}/[{year} - ]{album}/[{tracknumber:02} - ]{title}", t)
        self.assertEqual(p.as_posix(), "Rock/AC-DC/Highway to Hell/Highway to Hell.mp3")
        self.assertEqual(render("{camelot}/{title}", t).as_posix(), "11B/Highway to Hell.mp3")


class TestRekordbox(unittest.TestCase):
    def test_locations(self):
        self.assertEqual(rekordbox.location_to_path("file://localhost/C:/Music/A%20B%20%26%20C.mp3"),
                         "C:/Music/A B & C.mp3")
        self.assertEqual(rekordbox.location_to_path("file://localhost/Users/mat/Music/Ang%C3%A8le.m4a"),
                         "/Users/mat/Music/Angèle.m4a")
        p = Path(tempfile.gettempdir()) / "dossier à tester" / "x & y.mp3"
        self.assertEqual(rekordbox.location_to_path(rekordbox.path_to_location(p)), p.resolve().as_posix())

    def test_attributes(self):
        self.assertEqual(rekordbox.split_mix("Song (Fisher Remix)"), ("Fisher Remix", "Fisher"))
        self.assertEqual(rekordbox.split_mix("Song (Extended Mix)"), ("Extended Mix", ""))
        self.assertEqual(rekordbox.split_mix("Song"), ("", ""))
        self.assertEqual(rekordbox.colour_name("0xFF0000"), "Rouge")
        self.assertEqual(rekordbox.colour_name("0xFE0101"), "Rouge")
        self.assertEqual(rekordbox.stars_from_rating(204), 4)
        t = Track(path=Path("x.mp3"), key="Am", energy=6, bpm=124, comment="warmup")
        t.comment = rekordbox.make_comment(t, "camelot_energy")
        self.assertEqual(t.comment, "8A - Energy 6 | warmup")
        t.energy = 7
        self.assertEqual(rekordbox.make_comment(t, "camelot_bpm_energy"), "8A - 124 BPM - Energy 7 | warmup")
        self.assertEqual(rekordbox.tonality("Am", "camelot"), "8A")


class FakeDeezer:
    """Réponses au format réel de Deezer (avec numéro de piste, comme dans la vraie vie)."""
    def get_json(self, url, params=None, use_cache=True, headers=None):
        return self.get_json_status(url, params, use_cache, headers)[1]

    def get_json_status(self, url, params=None, use_cache=True, headers=None):
        if url.endswith("/search"):
            return 200, {"data": [{"id": 9, "title": "Atmosphere", "duration": 200,
                                   "artist": {"name": "FISHER"},
                                   "album": {"id": 90, "title": "Atmosphere", "md5_image": "x",
                                             "cover_xl": "https://cdn/x.jpg"}}]}
        if "/track/9" in url:
            return 200, {"bpm": 126, "track_position": 3, "disk_number": 1, "release_date": "2023-05-12"}
        if "/album/90" in url:
            return 200, {"genres": {"data": [{"name": "Dance"}]}, "nb_tracks": 1, "md5_image": "x",
                         "cover_xl": "https://cdn/x.jpg", "artist": {"name": "FISHER"},
                         "release_date": "2023-05-12", "tracks": {"data": [{"id": 7}, {"id": 8}, {"id": 9}]}}
        return 0, None

    def post_json(self, *a, **k):
        return None

    def get_bytes(self, *a, **k):
        return None


class TestOnline(unittest.TestCase):
    def test_enrich_with_track_number(self):
        """Régression : le n° de piste (entier) faisait planter toute la recherche en ligne."""
        from core.online import Enricher, prepare_identity
        s = Settings(use_itunes=False, use_musicbrainz=False, use_discogs=False)
        t = Track(path=Path("FISHER - Atmosphere.mp3"), duration=200)
        prepare_identity(t)
        enr = Enricher(s, GenreMapper(), FakeDeezer())
        enr.enrich(t)
        self.assertTrue(t._pending)                      # artiste connu : année et piste viennent après
        self.assertTrue(enr.complete(t))
        self.assertEqual((t.artist, t.title, t.tracknumber, t.year), ("FISHER", "Atmosphere", 3, "2023"))
        self.assertIn(("Dance", 1.5, True), t._online_styles)

    def test_hints(self):
        m = GenreMapper()
        self.assertEqual(m.exact_style("tech house"), "Tech House")
        self.assertIsNone(m.exact_style("Downloads"))
        self.assertEqual(m.keyword_style("Tech House Top Chart - April 2024"), "Tech House")
        self.assertIsNone(m.keyword_style("House Party"))
        from core.pipeline import artist_keys
        self.assertEqual(artist_keys("Chris Lorenzo Ft. High Jinx"), ["chris lorenzo", "high jinx"])
        # un indice faible (1 voix) ne suffit pas : la recherche continue
        self.assertTrue(m.needs_more_weighted([("melodic techno", 0.8, True)]))
        self.assertFalse(m.needs_more_weighted([("Tech House", 3.0, True)]))


class TestDeepSearch(unittest.TestCase):
    def test_variants(self):
        from core.online import artist_variants, title_variants
        self.assertEqual(artist_variants("Mathame feat. Erika Wren"), ["Mathame feat. Erika Wren", "Mathame"])
        self.assertEqual(artist_variants("Above & Beyond", strict=True), ["Above & Beyond"])
        self.assertEqual(title_variants("Nowhere (Extended Mix)"), ["Nowhere (Extended Mix)", "Nowhere"])
        self.assertEqual(title_variants("Losing It - Original Mix"), ["Losing It - Original Mix", "Losing It"])


class TestAudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import soundfile as sf
        cls.dir = Path(tempfile.mkdtemp(prefix="ms_test_"))
        cls.src = cls.dir / "src"
        cls.src.mkdir()
        sf.write(cls.src / "Artiste A - Chanson mineure.wav", synth_song(57, True, 124), SR)   # Am
        sf.write(cls.src / "Artiste B - Chanson majeure.flac", synth_song(50, False, 96), SR)  # D

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_analysis(self):
        r = analysis.analyze(self.src / "Artiste A - Chanson mineure.wav", 30)
        self.assertEqual(r["key"], "Am")
        self.assertAlmostEqual(r["bpm"], 124, delta=1.5)
        r = analysis.analyze(self.src / "Artiste B - Chanson majeure.flac", 30)
        self.assertEqual(r["key"], "D")
        self.assertAlmostEqual(r["bpm"], 96, delta=1.5)

    def test_tags_roundtrip(self):
        for name in ("Artiste A - Chanson mineure.wav", "Artiste B - Chanson majeure.flac"):
            p = self.dir / ("copie_" + name)
            shutil.copy(self.src / name, p)
            t = tags.read_track(p)
            t.title, t.artist, t.genre, t.key, t.bpm, t.year = "Titre", "Artiste", "Pop", "F#m", 128, "2020"
            from PIL import Image
            import io
            buf = io.BytesIO()
            Image.new("RGB", (300, 300), (200, 0, 0)).save(buf, "JPEG")
            tags.write_track(p, t, buf.getvalue())
            r = tags.read_track(p)
            self.assertEqual((r.title, r.artist, r.genre_raw, r.key, int(r.bpm), r.year),
                             ("Titre", "Artiste", "Pop", "F#m", 128, "2020"))
            self.assertTrue(r.has_cover)
            self.assertIsNotNone(tags.get_embedded_cover(p))

    def test_rekordbox_roundtrip(self):
        src = self.src / "Artiste A - Chanson mineure.wav"
        coll = self.dir / "collection.xml"
        coll.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<DJ_PLAYLISTS Version="1.0.0"><PRODUCT Name="rekordbox" Version="7" Company="AlphaTheta"/>
<COLLECTION Entries="1">
<TRACK TrackID="5" Name="Mon titre" Artist="Mon artiste" Genre="Deep House" AverageBpm="123.50"
 Tonality="Am" Rating="153" Colour="0x0000FF" Comments="ouverture"
 Location="{rekordbox.path_to_location(src)}">
<TEMPO Inizio="0.120" Bpm="123.50" Metro="4/4" Battito="1"/>
<POSITION_MARK Name="Drop" Type="0" Start="12.5" Num="0" Red="255" Green="0" Blue="0"/>
</TRACK></COLLECTION><PLAYLISTS><NODE Type="0" Name="ROOT" Count="0"/></PLAYLISTS></DJ_PLAYLISTS>""",
                        encoding="utf-8")
        dest = self.dir / "biblio_rb"
        s = Settings(source_dir=str(self.src), dest_dir=str(dest), online_lookup=False,
                     sort_by="custom", template="{genre}/{artist} - {title}", rb_xml=str(coll), workers=1,
                     comment_mode="camelot_energy", rb_use_data=True, rb_export=True)
        p = Pipeline(s, log=lambda m: None)
        tracks = p.analyze(p.scan())
        p.apply(tracks, p.plan(tracks))
        t = next(x for x in tracks if x.artist == "Mon artiste")
        self.assertEqual((t.bpm, t.key, t.rating, t.color, t.genre), (123.5, "Am", 3, "Bleu", "Deep House"))
        self.assertTrue(t.comment.startswith("8A - Energy ") and t.comment.endswith("| ouverture"))
        out = rekordbox.RekordboxCollection(dest / "rekordbox.xml")
        e = out.find(dest / "Deep House" / "Mon artiste - Mon titre.wav")
        self.assertIsNotNone(e)
        self.assertEqual(e["attrs"]["Tonality"], "Am")
        self.assertEqual(e["attrs"]["Rating"], "153")
        self.assertEqual(len(e["marks"]), 1)
        self.assertEqual(e["tempo"][0]["Inizio"], "0.120")

    def test_pipeline_and_undo(self):
        dest = self.dir / "bibliotheque"
        s = Settings(source_dir=str(self.src), dest_dir=str(dest), online_lookup=False, mode="copy",
                     sort_by="custom", template="{camelot}/{artist} - {title}", workers=2, make_playlists=True)
        p = Pipeline(s, log=lambda m: None)
        tracks = p.analyze(p.scan())
        stats = p.apply(tracks, p.plan(tracks))
        self.assertEqual(stats["rangés"], 2)
        self.assertTrue((dest / "8A" / "Artiste A - Chanson mineure.wav").exists())
        self.assertTrue((dest / "10B" / "Artiste B - Chanson majeure.flac").exists())
        self.assertTrue(any((dest / "_Playlists").glob("*.m3u8")))
        undo_last(dest, log=lambda m: None)
        self.assertFalse((dest / "8A").exists())
        self.assertEqual(len(list(self.src.iterdir())), 2)     # originaux intacts


if __name__ == "__main__":
    unittest.main()
