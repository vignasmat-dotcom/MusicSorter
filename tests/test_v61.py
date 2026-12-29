"""Tests 6.1 : tes règles, style reconnu au son, pub des packs, versions longues, corrections annulables."""
import io
import json
import sys
import time
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import history, longues, oreille, pubs, regles, tags             # noqa: E402
from core.config import Settings                                          # noqa: E402
from core.genres import GenreMapper                                       # noqa: E402
from core.library import Library                                          # noqa: E402
from core.model import ST_READY, Track                                    # noqa: E402
from core.pipeline import Pipeline                                        # noqa: E402
from test_v6 import Temp, song                                            # noqa: E402


def track(path="x.mp3", **k):
    t = Track(path=Path(path), status=ST_READY)
    for a, b in k.items():
        setattr(t, a, b)
    return t


def rule(then, to="", *conds, **k):
    return regles.tidy({"if": [{"f": f, "op": op, "v": v} for f, op, v in conds], "then": then, "to": to, **k})


class TestRules(Temp):
    def test_first_rule_wins_and_effects_are_undone(self):
        R = [rule("style", "Techno", ("label", "in", ["Drumcode"])), rule("style", "Hard Techno", ("bpm", "between", [140, 200])),
             rule("folder", "Soirées / Mariage", ("path", "has", "mariage")), rule("label", "peak time", ("genre", "in", ["Techno"]))]
        t = track("in/Mariage de Léa/a.mp3", title="A", artist="Adam Beyer", label="Drumcode", bpm=145, genre="Trance", labels=["mienne"])
        regles.apply(t, R)
        self.assertEqual((t.genre, t._ruled["folder"], t.labels), ("Techno", "Soirées/Mariage", ["mienne", "peak time"]))
        regles.apply(t, R)                                                # rejouée : rien ne s'empile
        self.assertEqual((t.genre, t.labels), ("Techno", ["mienne", "peak time"]))
        regles.apply(t, [])                                               # règles supprimées : tout revient
        self.assertEqual((t.genre, t.labels, t._ruled.get("folder")), ("Trance", ["mienne"], None))

    def test_your_own_choice_comes_first(self):
        R = [rule("style", "Techno", ("bpm", "between", [100, 200])), rule("skip", "", ("bpm", "between", [100, 200])), rule("label", "x", ("bpm", "between", [100, 200]))]
        t = track(title="A", artist="B", genre="Trance", bpm=130, _style_locked=True, _excl_user=True, _label_no={"x"})
        regles.apply(t, R)
        self.assertEqual((t.genre, t.excluded, t.labels), ("Trance", False, []))
        t = track(title="A", artist="B", genre="Trance", bpm=130)
        regles.apply(t, R)
        self.assertEqual((t.genre, t.excluded, t.labels), ("Techno", True, ["x"]))

    def test_unfinished_rules_do_nothing(self):
        t = track(title="A", artist="B", genre="Trance", bpm=130)
        for r in (rule("style", "Techno"), rule("style", "", ("bpm", "between", [100, 200])), rule("style", "Techno", ("label", "in", [])), rule("style", "Techno", ("bpm", "between", [None, None]))):
            self.assertFalse(regles.complete(r))
            regles.apply(t, [r])
            self.assertEqual(t.genre, "Trance")

    def test_saved_ordered_shared(self):
        a, b = regles.save(rule("style", "Techno", ("bpm", "between", [120, 140]))), regles.save(rule("folder", "../Promo:s", ("path", "has", "promo")))
        self.assertEqual([r["to"] for r in regles.load_all()], ["Techno", b["to"]])
        self.assertNotIn("..", b["to"])
        self.assertNotIn(":", b["to"])
        regles.reorder([b["id"], a["id"]])
        self.assertEqual([r["id"] for r in regles.load_all()], [b["id"], a["id"]])
        self.assertEqual(regles.merge([{**a, "to": "House", "t": time.time() + 5}]), 1)       # modifiée plus récemment sur l'autre PC
        self.assertEqual(regles.merge([{**a, "to": "Pop", "t": 1}]), 0)
        self.assertIn("House", [r["to"] for r in regles.load_all()])
        regles.delete(b["id"])
        self.assertEqual(len(regles.load_all()), 1)


class TestAds(Temp):
    def test_pack_albums(self):
        for a in ("Trance Top Chart - By Fuvi Clan", "Beatport Top 100 Techno", "www.electronicfresh.com", "DJ Pool March", "EDM Pack 2024", "Promo Only Club"):
            self.assertTrue(pubs.is_ad_album(a), a)
        for a in ("True", "Ministry of Sound: The Annual 2015", "Random Access Memories", "Stand By Me", "Hypnotica", "A State of Trance 2024", "Kontor Top of the Clubs", "Bach To The Future", "Pump Up The Volume"):
            self.assertFalse(pubs.is_ad_album(a), a)
        self.assertEqual(pubs.clean_text("9A | www.site.com"), "9A")
        self.assertEqual(pubs.clean_text("Free Download - more music on t.me/pack"), "")
        self.assertEqual(pubs.clean_text("Mon morceau préféré"), "Mon morceau préféré")

    def test_strip_and_logos(self):
        ts = [track(f"{i}.mp3", title=f"T{i}", artist=f"Artiste {i}", album="Remix Top Chart - By Fuvi Clan" if i < 3 else "Vrai album", albumartist="Fuvi Clan" if i < 3 else "X",
                    has_cover=True, _cover_sig="logo" if i < 3 else f"c{i}") for i in range(5)]
        for t in ts:
            pubs.strip(t)
        self.assertEqual([t.album for t in ts], ["", "", "", "Vrai album", "Vrai album"])
        self.assertEqual(ts[0].albumartist, "")
        self.assertEqual(pubs.mark_logos(ts), 3)
        self.assertEqual([t.has_cover for t in ts], [False, False, False, True, True])
        self.assertEqual(pubs.wipe_of(ts[0]), {"album", "albumartist", "cover"})
        self.assertEqual(pubs.wipe_of(ts[3]), set())

    def test_a_shared_real_cover_is_not_a_logo(self):
        def two(*artists):
            ts = [track(f"{i}.mp3", title=f"T{i}", artist=a, album="Trance Top Chart - By Fuvi Clan", has_cover=True, _cover_sig="x") for i, a in enumerate(artists)]
            for t in ts:
                pubs.strip(t)
            return ts
        self.assertEqual(pubs.find_logos(two("Armin van Buuren, Alok", "Armin van Buuren, Lucky Lou")), {})       # même album, même artiste
        self.assertEqual(list(pubs.find_logos(two("Tiësto", "Mosimann"))), ["x"])
        self.assertEqual(pubs.find_logos(two("Tiësto", "Mosimann"), 3), {})

    def test_real_release_first(self):
        self.assertEqual([pubs.release_rank(a, "Levels (Extended Mix)") for a in ("Levels", "True", "Summer Hits 2012", "")], [0, 1, 2, 2])


class TestUndo(Temp):
    def wav(self, name, sub=".flac"):
        p = self.dir / (name + sub)
        p.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(p), np.zeros((4410, 2), np.float32), 44100)
        return p

    @staticmethod
    def image(c):
        from PIL import Image
        b = io.BytesIO()
        Image.new("RGB", (320, 320), c).save(b, "JPEG")
        return b.getvalue()

    def test_corrections_can_be_undone_with_the_cover(self):
        from app.studio import Studio
        root = self.dir / "Bibliothèque"
        s = Settings.load()
        s.dest_dir, s.source_dir, s.online_lookup, s.audio_analysis = str(root), str(self.dir), False, False
        s.save()
        ts = []
        for i in range(3):
            p = self.wav(f"src/{i}")
            tags.write_track(p, track(title=f"Titre {i}", artist=f"Artiste {i}", album="Techno Pack - By Fuvi Clan", genre="Techno", year="2025"), self.image((200, 0, 0)), True)
            t = tags.read_track(p)
            t.status, t.genre = ST_READY, t.existing["genre"]
            ts.append(t)
        p = Pipeline(s)
        p.apply(ts, p.plan(ts))
        st = Studio()
        st.load_library()
        self.addCleanup(st.close)
        self.assertEqual(len(st.lib), 3)
        old = {t.path: (tags.read_track(t.path).album, tags.get_embedded_cover(t.path), Library(root).row(t.path)["added_at"]) for t in st.lib}
        a, b, c = st.lib
        a._ads, a.album = {"album": a.album, "cover": "pack"}, ""         # pub et logo effacés, rien trouvé
        b._ads, b.album, b.genre = {"album": b.album}, "Vrai album", "Hard Techno"      # change aussi de dossier
        src = Library(root).row(b.path)["source_path"]
        st._rewrite([a, b], label="Pub des packs enlevée : 2 morceau(x)")
        self.assertEqual((tags.read_track(a.path).album, tags.get_embedded_cover(a.path)), ("", None))
        self.assertEqual((tags.read_track(b.path).album, b.path.parent.name), ("Vrai album", "Hard Techno"))
        self.assertEqual(Library(root).row(b.path)["source_path"], src)    # l'origine et la date d'ajout restent
        e = history.entries()[0]
        self.assertEqual((e["kind"], e["count"], history.describe(e)), ("corriger", 2, "Pub des packs enlevée : 2 morceaux"))
        st.api_undo(e["id"])
        for _ in range(200):
            if not st.jobs:
                break
            time.sleep(0.02)
        self.assertEqual({p: (tags.read_track(p).album, tags.get_embedded_cover(p), Library(root).row(p)["added_at"]) for p in old}, old)
        self.assertEqual({t.genre for t in st.lib}, {"Techno"})

    def test_every_format_comes_back(self):
        for sub in (".flac", ".wav", ".ogg", ".aiff"):
            p = self.wav("f", sub)
            t = track(title="Titre", artist="Artiste", album="Pack - By X", genre="Techno", comment="www.site.com", bpm=128, key="Am", rating=4, labels=["a"])
            tags.write_track(p, t, self.image((0, 90, 200)), True)
            first, img, box = vars(tags.read_track(p)), tags.get_embedded_cover(p), {}
            n = track(title="Autre", artist="Autre", album="", genre="House", bpm=140, label="Drumcode", labels=["b"], _ads={"album": "x", "comment": "x", "cover": "x"})
            tags.write_track(p, n, None, False, before=box)
            self.assertEqual(tags.read_track(p).existing["genre"], "House")
            tags.restore(p, box["tags"], box["cover"])
            now = vars(tags.read_track(p))
            self.assertEqual(now["existing"].get("genre"), "Techno", sub)
            for k in ("title", "artist", "album", "comment", "bpm", "key", "rating", "labels", "label"):
                self.assertEqual(now[k], first[k], (sub, k))
            self.assertEqual(tags.get_embedded_cover(p), img, sub)


@unittest.skipUnless(oreille.available(), "modèle absent")
class TestEar(Temp):
    def test_portrait_and_guess(self):
        mapper = GenreMapper()
        y = song(bpm=140, secs=40, seed=3)[:, 0]
        a, b = oreille.portrait(y, 44100, 6), oreille.portrait(y * 0.5, 44100, 6)
        self.assertTrue(a and isinstance(a, str))
        rng, ex = np.random.default_rng(1), []
        self.assertEqual(a, oreille.portrait(y, 44100, 6))                 # toujours le même
        other = oreille.portrait(rng.normal(0, 0.05, 44100 * 40).astype(np.float32), 44100, 6)
        for _ in range(6):
            ex += [(a, "Trance", 140.0), (other, "Bruitages", 0.0)]
        ear = oreille.Ear(mapper, ex)
        self.assertEqual(ear.guess(b, 140.0)[0][0], "Trance")
        self.assertEqual(ear.guess(other, 0.0)[0][0], "Bruitages")
        self.assertAlmostEqual(sum(p for _g, p in ear.guess(a, 140.0)), 1.0, delta=0.6)

    def test_never_said_when_unsure_or_turned_off(self):
        s = Settings()
        t = track(title="A", artist="B", _heard=[("Hardstyle", 0.3), ("Trance", 0.2)], _heard_min=0.42)
        from core.pipeline import resolve_style
        resolve_style(t, s, GenreMapper())
        self.assertEqual(t.genre, s.unknown_genre)
        t._heard = [("Hardstyle", 0.7)]
        resolve_style(t, s, GenreMapper())
        self.assertEqual((t.genre, t._by_ear), ("Hardstyle", True))
        self.assertIn("reconnu au son (70 %)", t.sources)
        s.style_by_ear = False
        resolve_style(t, s, GenreMapper())
        self.assertEqual((t.genre, t._by_ear), (s.unknown_genre, False))


class TestLong(Temp):
    class Fake:
        BASE = "https://api.deezer.com"

        def __init__(self, items):
            self.items, self.http, self.asked = items, self, 0

        def get_json(self, url, params=None, **k):
            self.asked += 1
            return {"data": self.items} if self.items is not None else None

        def _from_item(self, it, score):
            from core.online import Match
            return Match(source="Deezer", title=it["title"], artist=it["artist"], album="", duration=it["dur"], score=score)

    def test_finds_only_real_long_versions(self):
        ts = [track("a.mp3", uid=1, title="Levels (Radio Edit)", artist="Avicii", duration=200), track("b.mp3", uid=2, title="Titanium (Extended Mix)", artist="David Guetta", duration=390)]
        f = longues.Finder(self.Fake([{"title": "Levels (Live at Tomorrowland)", "artist": "Avicii", "dur": 420}, {"title": "Levels (Skrillex Remix)", "artist": "Avicii", "dur": 280},
                                      {"title": "Levels", "artist": "Un autre", "dur": 400}, {"title": "Levels (Extended Mix)", "artist": "Avicii", "dur": 338}]))
        self.assertEqual([t.uid for t in f.wanted(ts)], [1])
        f.check(ts)
        items, left = f.results(ts)
        self.assertEqual(([x["long"]["title"] for x in items], left), (["Levels (Extended Mix)"], 0))
        n = f.deezer.asked
        f.check(ts)                                                       # déjà vérifié : plus aucune requête
        self.assertEqual(f.deezer.asked, n)
        f.hide(items[0]["key"])
        self.assertEqual(f.results(ts), ([], 0))
        self.assertIn(items[0]["key"], json.loads(longues._path().read_text())["non"])
        ts.append(track("c.mp3", uid=3, title="Levels (Extended Mix)", artist="Avicii", duration=338))
        f.hide(items[0]["key"], back=True)
        self.assertEqual(f.wanted(ts), [])                                 # tu l'as déjà

    def test_no_internet(self):
        f = longues.Finder(self.Fake(None))
        with self.assertRaises(ConnectionError):
            f.check([track(f"{i}.mp3", uid=i, title=f"Titre {i}", artist="Avicii", duration=200) for i in range(12)])


if __name__ == "__main__":
    unittest.main()
