"""Tests 5.4 : Rawstyle, Jumpstyle, Uptempo, Frenchcore sont des styles à part entière."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import genres as G                                               # noqa: E402
from core.config import Settings, insert_new_styles                        # noqa: E402
from core.genres import GenreMapper                                        # noqa: E402
from core.model import Track                                               # noqa: E402
from core.organizer import render                                          # noqa: E402
from core.pipeline import Pipeline, fix_bpm_octave, resolve_style          # noqa: E402


class TempHome(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.old = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = str(self.dir / "cfg")
        self.s = Settings()
        self.s.learn_corrections = False
        self.m = GenreMapper()

    def tearDown(self):
        if self.old is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self.old
        shutil.rmtree(self.dir, ignore_errors=True)

    def track(self, artist, bpm, hints=(), online=()):
        t = Track(path=self.dir / f"{artist}.mp3", artist=artist, title="Song", bpm=bpm)
        t._hint_styles = list(hints)
        t._online_styles = list(online)
        return t


class TestHardStyles(TempHome):
    def test_separate_styles_and_folders(self):
        for raw, want in (("Rawstyle", "Rawstyle"), ("Raw Hardstyle", "Rawstyle"), ("Uptempo", "Uptempo"),
                          ("Frenchcore", "Frenchcore"), ("Jumpstyle", "Jumpstyle"), ("Hardstyle", "Hardstyle"),
                          ("Euphoric Hardstyle", "Hardstyle"), ("Gabber", "Hardcore")):
            self.assertEqual(self.m.canonical(raw), want, raw)
        t = Track(path=Path("a.mp3"), artist="Warface", title="X", genre="Rawstyle")
        self.assertEqual(render("{style}/[{artist} - ]{title}", t).as_posix(), "Rawstyle/Warface - X.mp3")
        self.assertIsNone(self.m.parent("Rawstyle"))                       # pas un sous-style
        self.assertFalse(self.m.has_children("Hardstyle"))

    def test_family_vote(self):
        cands = [("Hardstyle", G.W_FOLDER, True), ("Hardstyle", G.W_DISCOGS, True),
                 ("Hardstyle", G.W_ITUNES, True), ("rawstyle", G.W_MB_RECORDING, True)]
        self.assertEqual(self.m.resolve_weighted(cands)[0], "Rawstyle")
        # Uptempo contre Hardstyle : familles différentes, le plus de voix gagne
        cands = [("Hardstyle", G.W_FOLDER, True), ("uptempo", G.W_MB_RECORDING, True)]
        self.assertEqual(self.m.resolve_weighted(cands)[0], "Uptempo")

    def test_artist_hint(self):
        folder = [("Hardstyle", G.W_FOLDER, True)]
        t = self.track("Warface & D-Sturb", 150, folder, [("Hardstyle", G.W_DISCOGS, True)])
        resolve_style(t, self.s, self.m)
        self.assertEqual(t.genre, "Rawstyle")
        t = self.track("Dr. Peacock", 200, folder)
        resolve_style(t, self.s, self.m)
        self.assertEqual(t.genre, "Frenchcore")
        t = self.track("Angerfist", 175, folder)
        resolve_style(t, self.s, self.m)
        self.assertEqual(t.genre, "Hardcore")
        # homonyme dans un autre style : rien ne confirme le hardstyle -> pas de Rawstyle
        t = self.track("Malice", 92, (), [("Rap FR", G.W_ITUNES, True)])
        resolve_style(t, self.s, self.m)
        self.assertEqual(t.genre, "Rap FR")
        # sans autre source mais au bon tempo : l'indice suffit
        t = self.track("Rebelion", 155)
        resolve_style(t, self.s, self.m)
        self.assertEqual(t.genre, "Rawstyle")

    def test_tempo_check(self):
        folder = [("Hardstyle", G.W_FOLDER, True)]
        t = self.track("Inconnu Total", 100, folder)               # 200 BPM mesuré à moitié
        resolve_style(t, self.s, self.m)
        fix_bpm_octave(t, self.m)
        self.assertEqual((t.genre, t.bpm), ("Uptempo", 200))
        t = self.track("Inconnu Total", 176, folder)
        resolve_style(t, self.s, self.m)
        self.assertEqual(t.genre, "Hardcore")
        t = self.track("Inconnu Total", 75, folder)                # hardstyle mesuré à moitié
        resolve_style(t, self.s, self.m)
        fix_bpm_octave(t, self.m)
        self.assertEqual((t.genre, t.bpm), ("Hardstyle", 150))
        t = self.track("Inconnu Total", 200, folder, [("frenchcore", G.W_LASTFM_TRACK, True)])
        resolve_style(t, self.s, self.m)
        self.assertEqual(t.genre, "Frenchcore")

    def test_old_user_list_gets_new_styles(self):
        user = self.dir / "cfg" / "MusicSorter" / "styles.json"
        user.parent.mkdir(parents=True, exist_ok=True)
        user.write_text(json.dumps({"styles": {
            "Hardstyle": {"alias": ["hardstyle", "rawstyle", "jumpstyle"]},
            "Hardcore": {"alias": ["hardcore", "uptempo", "frenchcore"]},
            "Mon Style": {"alias": ["truc"]}}}), encoding="utf-8")
        m = GenreMapper()
        self.assertEqual(m.canonical("rawstyle"), "Rawstyle")
        self.assertEqual(m.canonical("frenchcore"), "Frenchcore")
        self.assertEqual(m.canonical("truc"), "Mon Style")
        self.assertEqual(m.family_of("Uptempo"), "Hardcore")

    def test_style_order_migration(self):
        out = insert_new_styles(["Tech House", "Hardstyle", "Rap FR"])
        old = ["Tech House", "Hardstyle", "Rawstyle", "Jumpstyle", "Hardcore", "Uptempo", "Frenchcore", "Rap FR"]
        self.assertEqual([x for x in out if x in old], old)               # (les styles arrivés plus tard s'intercalent)
        self.assertEqual(insert_new_styles([]), [])

    def test_library_folders_are_not_hints(self):
        lib = self.dir / "lib"
        (lib / "Hardstyle").mkdir(parents=True)
        f = lib / "Hardstyle" / "a.mp3"
        f.write_bytes(b"x")
        s = Settings()
        s.source_dir = s.dest_dir = str(lib)
        p = Pipeline(s)
        self.assertEqual(p.local_hints(Track(path=f)), ("", []))
        src = self.dir / "hardstyle"
        src.mkdir()
        g = src / "b.mp3"
        g.write_bytes(b"x")
        s.source_dir = str(src)
        self.assertEqual(Pipeline(s).local_hints(Track(path=g))[0], "Hardstyle")


if __name__ == "__main__":
    unittest.main()


class TestAllStyles(unittest.TestCase):
    def test_big_list_is_consistent(self):
        data = json.loads((Path(__file__).resolve().parent.parent / "styles.json").read_text(encoding="utf-8"))
        styles = data["styles"]
        self.assertGreater(len(styles), 400)
        names = set(styles) | set(data["generiques"])
        seen = {}
        for name, spec in list(styles.items()) + list(data["generiques"].items()):
            for fam_key in ("famille", "parent"):
                if spec.get(fam_key):
                    self.assertIn(spec[fam_key], names, f"{name} -> {spec[fam_key]}")
            for a in [name] + spec.get("alias", []):
                k = G.norm_genre(a)
                self.assertEqual(seen.get(k, name), name, f"« {a} » dans {seen.get(k)} et {name}")
                seen[k] = name
        m = GenreMapper()
        missing = [n for n in styles if n not in m.colors]
        self.assertLessEqual(set(missing), {"Livres audio & Podcasts"})

    def test_real_world_names(self):
        m = GenreMapper()
        cases = {
            "Hip-Hop/Rap": "Rap", "Singer/Songwriter": "Singer-Songwriter", "French Pop": "Pop française",
            "K-Pop": "K-Pop", "Christian & Gospel": "Musique chrétienne", "Holiday": "Noël",
            "Films/Jeux vidéo": "Musique de jeux vidéo", "Synth-pop": "Synthpop", "Italo-Disco": "Italo Disco",
            "Hardcore Hip-Hop": "Rap", "Speed Garage": "Speed Garage", "Goa Trance": "Goa Trance",
            "Roots Reggae": "Roots Reggae", "Bossa Nova": "Bossa Nova", "Thrash": "Thrash Metal",
            "Post Rock": "Post-Rock", "Modern Classical": "Classique contemporain", "Coupé-Décalé": "Coupé-Décalé",
            "Raï": "Raï", "Schlager": "Schlager", "Shtamp": "Shtamp", "Carnival": "Carnaval",
            "Slowed + Reverb": "Slowed & Reverb", "DJ Mix": "Mixes & Sets", "Rap Belge": "Rap belge",
            "UK Drill": "UK Drill", "Drill FR": "Drill FR", "Rawstyle": "Rawstyle", "Euro House": "Eurodance",
            "Comédies musicales": "Comédie musicale", "Latin Music": "Latino",
        }
        for raw, want in cases.items():
            self.assertEqual(m.canonical(raw), want, raw)
        # les titres d'albums courants ne donnent pas de faux style
        for album in ("Renaissance", "Christmas Hits 2024", "Acoustic Sessions", "Folklore", "Standards"):
            self.assertIsNone(m.keyword_style(album), album)
        self.assertEqual(m.keyword_style("Hardstyle Top 100 2024"), "Hardstyle")
