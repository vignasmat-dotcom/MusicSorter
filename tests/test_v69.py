"""Version 6.9 : Retro House et les autres styles qui manquaient."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("XDG_CONFIG_HOME", tempfile.mkdtemp())

from app.studio import Studio  # noqa: E402
from core import learn  # noqa: E402
from core.config import APP_DIR, insert_new_styles  # noqa: E402
from core.genres import GenreMapper  # noqa: E402
from core.model import ST_READY, Track  # noqa: E402
from core.pipeline import artist_hint, fresh_style, resolve_style  # noqa: E402

M = GenreMapper(APP_DIR / "styles.json")


def tr(**k) -> Track:
    extra = {a: k.pop(a) for a in list(k) if a.startswith("_")}
    t = Track(path=Path(k.pop("path", "/x/y.mp3")), **k)
    for a, b in extra.items():
        setattr(t, a, b)
    return t


class TestNames(unittest.TestCase):
    def test_retro_house(self):
        for x in ("Retro House", "RETRO", "rétro house", "House/Retro House", "Real Retro House Classix"):
            self.assertEqual(M.canonical(x), "Retro House", x)
        for x, y in {"Retro Soul": "Soul & Funk", "Retrowave": "Synthwave", "House": "House", "Trance Classics": "Trance"}.items():
            self.assertEqual(M.canonical(x), y)                           # « retro » tout seul seulement

    def test_the_others(self):
        for x, y in {"New Beat": "New Beat", "Hard Tek": "Hardtek", "Hip-House": "Hip House", "Italo Dance": "Italodance", "Italo Disco": "Italo Disco", "Makina": "Makina",
                     "Dream Trance": "Dream House", "Freestyle": "Latin Freestyle", "Freestyle Rap": "Rap", "Future Rave": "Future Rave", "Melbourne Bounce": "Melbourne Bounce",
                     "Tribal House": "Tribal House", "Techno": "Techno", "Hard Techno": "Hard Techno"}.items():
            self.assertEqual(M.canonical(x), y, x)
        for st in M.fresh:
            self.assertIn(st, M.canonical_names)
            self.assertIn(st, M.colors, st)

    def test_order_of_the_user(self):
        o = insert_new_styles(["Techno", "House", "Trance"])
        self.assertEqual(o, ["Techno", "Rave", "House", "Retro House", "Trance", "Dream House", "Acid Trance"])
        self.assertEqual(insert_new_styles(o), o)


class TestVotes(unittest.TestCase):
    def test_sites_do_not_know_it(self):
        self.assertEqual(M.resolve_detail([("Retro House", 1.5, True), ("Trance", 3, True), ("Trance", 2.5, True), ("House", 1.5, True)])[0], "Retro House")
        self.assertEqual(M.resolve_detail([("Trance", 3, True), ("House", 1.5, True)])[0], "Trance")
        self.assertEqual(M.resolve_detail([("Retro House", 1.2, True), ("Rawstyle", 3, True)])[0], "Rawstyle")

    def test_known_artists(self):
        t = tr(title="The House of House", artist="Cherrymoon Trax", bpm=138.0)
        self.assertEqual(artist_hint(t, M, [("Trance", 3.0, True)])[0], "Retro House")
        self.assertNotEqual(artist_hint(tr(title="Universal Nation", artist="Push", bpm=139.0), M, [("Trance", 3.0, True)])[0], "Retro House")


class TestAlreadySorted(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tempfile.mkdtemp(), "APPDATA": tempfile.mkdtemp()})
        p.start()
        self.addCleanup(p.stop)

    def test_which_ones(self):
        self.assertEqual(fresh_style(tr(title="A", artist="B", genre="House", genre_raw="Retro House"), M)[0], "Retro House")
        self.assertEqual(fresh_style(tr(title="A", artist="B", genre="Trance", genre_raw="Trance", album="Real Retro House Classix 5"), M)[0], "Retro House")
        self.assertEqual(fresh_style(tr(title="A", artist="B", genre="House", genre_raw="House"), M), ("", ""))
        self.assertEqual(fresh_style(tr(title="A", artist="B", genre="Rap", genre_raw="Rap", album="Retro House 5"), M), ("", ""))
        with mock.patch.object(learn, "get", return_value=mock.Mock(track_style=lambda a, b: "House")):
            self.assertEqual(fresh_style(tr(title="A", artist="B", genre="House", genre_raw="Retro House"), M), ("", ""))

    def test_saved_list(self):
        st = Studio(lambda e: None)
        self.addCleanup(setattr, st, "closing", True)
        a = tr(title="A", artist="B", genre="House", genre_raw="Retro House", status=ST_READY, uid=1)
        b = tr(title="C", artist="D", genre="House", genre_raw="Retro House", status=ST_READY, uid=2, edited=True)
        st.tracks = [a, b]
        st._fresh_styles()
        self.assertEqual((a.genre, b.genre), ("Retro House", "House"))
        resolve_style(a, st.s, st.mapper)

    def test_left_alone(self):
        st = Studio(lambda e: None)
        self.addCleanup(setattr, st, "closing", True)
        t = tr(title="A", artist="B", genre="House", genre_raw="Retro House", uid=-1, _from_library=True)
        st.lib, st.by_uid = [t], {-1: t}
        self.assertEqual([x["to"] for x in st.api_restyle()["items"]], ["Retro House"])
        with mock.patch.object(st, "_need_disk"):
            st.api_restyle_fix([], [-1])
            self.assertEqual(st.api_restyle()["items"], [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
