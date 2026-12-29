"""Tests 6.5 : recherche Spotify (avec ta clé), lecteur des extraits."""
import base64
import io
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import PropertyMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import soundfile as sf

from core import sync
from core.config import Settings
from core.genres import GenreMapper
from core.model import Track
from core.online import Enricher
from core.spotify import Spotify, _track
from tests import test_v62, test_v64

ID, SECRET = "0123456789abcdef" * 2, "fedcba9876543210" * 2


def item(n=1, title="Conjo", artist="Pat B", isrc="QM6MZ2306045", ms=134_000):
    return {"id": f"{n:022d}", "name": title, "artists": [{"name": artist}], "duration_ms": ms, "external_ids": {"isrc": isrc},
            "album": {"name": "USB 3.0", "release_date": "2023-06-02", "images": [{"url": "https://i.scdn.co/grand", "width": 640}, {"url": "https://i.scdn.co/moyen", "width": 300},
                                                                                  {"url": "https://i.scdn.co/petit", "width": 64}]}}


class Net(test_v64.Net):
    """Le faux internet de la 6.4, avec Spotify en plus."""

    def __init__(self, items=(), token=200, codes=()):
        super().__init__()
        self.items, self.token_code, self.codes, self.calls, self.cache = list(items), token, list(codes), [], Cache()

    def _request(self, method, url, params=None, data=None, headers=None, **k):
        self.calls.append((method, url, params, data, headers))
        if "accounts.spotify.com" in url:
            ok = self.token_code == 200
            return answer(self.token_code, {"access_token": f"jeton{len(self.calls)}", "expires_in": 3600} if ok else {"error": "invalid_client"})
        code = self.codes.pop(0) if self.codes else 200
        return answer(code, {"tracks": {"items": [*self.items, None, {"id": "pas bon"}]}} if code == 200 else {})

    def get_json(self, url, params=None, use_cache=True, headers=None, now=False):
        if "/track/isrc:QM6MZ2306045" in url:
            return {"id": 9, "title": "Conjo", "duration": 134, "artist": {"name": "Pat B"}, "album": {"id": 1, "title": "USB 3.0 (Deezer)"}, "link": "https://www.deezer.com/track/9"}
        return super().get_json(url, params, use_cache, headers, now)


class Cache:
    def __init__(self):
        self.d = {}

    def get(self, k):
        return self.d.get(k)

    def put(self, k, v):
        self.d[k] = v


def answer(code, js):
    return SimpleNamespace(status_code=code, json=lambda: js, headers={"Retry-After": "40"})


class TestSpotify(unittest.TestCase):
    def test_token_then_search(self):
        net = Net([item()])
        s = Spotify(net, ID, SECRET)
        got = s.tracks("Pat B Conjo")
        self.assertEqual((got[0]["title"], got[0]["artist"], got[0]["year"], got[0]["dur"], got[0]["thumb"], len(got)), ("Conjo", "Pat B", "2023", 134.0, "https://i.scdn.co/moyen", 1))
        method, url, _p, data, head = net.calls[0]
        self.assertEqual((method, data, base64.b64decode(head["Authorization"].split()[1]).decode()), ("POST", {"grant_type": "client_credentials"}, f"{ID}:{SECRET}"))
        self.assertEqual((net.calls[1][2]["type"], net.calls[1][2]["limit"], net.calls[1][4]), ("track", 10, {"Authorization": "Bearer jeton1"}))
        s.tracks("Autre chose")
        self.assertEqual(sum("accounts" in c[1] for c in net.calls), 1)            # un jeton sert une heure
        n = len(net.calls)
        s.tracks("pat b conjo")
        self.assertEqual(len(net.calls), n)                                        # la même recherche n'est pas refaite
        self.assertEqual(net.cache.d, {})                                          # et rien n'est écrit sur le disque

    def test_an_old_token_is_renewed(self):
        net = Net([item()], codes=[401])
        self.assertEqual(len(Spotify(net, ID, SECRET).tracks("Conjo")), 1)
        self.assertEqual(sum("accounts" in c[1] for c in net.calls), 2)

    def test_refusals_are_explained(self):
        self.assertIn("refuse cette clé", Spotify(Net(token=400), ID, SECRET).check())
        self.assertIn("Premium", Spotify(Net(codes=[403]), ID, SECRET).check())
        net = Net(codes=[429])
        s = Spotify(net, ID, SECRET)
        self.assertEqual((s.tracks("Conjo"), s.available), ([], False))
        n = len(net.calls)
        s.tracks("Encore")
        self.assertEqual(len(net.calls), n)                                        # on attend, comme Spotify le demande
        self.assertEqual(Spotify(Net([item()]), ID, SECRET).check(), "")

    def test_without_a_key_nothing_leaves(self):
        net = Net([item()])
        s = Spotify(net)
        self.assertEqual((s.ready, s.available, s.tracks("Conjo"), net.calls), (False, False, [], []))

    def test_strange_answers(self):
        for x in (None, 5, {}, {"id": "x"}, {"id": "a" * 22, "album": 3, "artists": None, "external_ids": []}):
            self.assertIn(type(_track(x)), (type(None), dict))

    def test_results_stay_apart(self):
        e = Enricher(Settings(spotify_id=ID, spotify_secret=SECRET), GenreMapper(), Net([item(), item(2, "Autre", "Personne")]))
        got = e.alternatives(Track(path=Path("/x/a.wav"), artist="Pat B", title="Conjo", duration=134))
        src = [m.source for m in got]
        self.assertEqual(src[-1], "Spotify")
        self.assertEqual(src.index("Spotify"), len(src) - src.count("Spotify"))    # à part, après les autres
        m = got[-1]
        self.assertEqual((m.preview, m.link, m.cover_urls), (f"sp:{1:022d}", f"https://open.spotify.com/track/{1:022d}", []))
        off = Enricher(Settings(spotify_id=ID, spotify_secret=SECRET, use_spotify=False), GenreMapper(), Net([item()]))
        self.assertNotIn("Spotify", [m.source for m in off.alternatives(Track(path=Path("/x/a.wav"), artist="Pat B", title="Conjo", duration=134))])

    def test_keys_stay_on_this_pc(self):
        self.assertTrue({"spotify_id", "spotify_secret"} <= sync.LOCAL)


class TestLibrary(test_v62.Temp):
    def test_slow_sorting_does_not_lock_the_library(self):
        import sqlite3
        import time

        from core.library import Library
        (self.dir / "Musique").mkdir(parents=True, exist_ok=True)
        lib = Library(self.dir / "Musique")
        ts = [self.track(f"Musique/T/{i}.wav", title=str(i), artist="A", genre="Techno") for i in range(3)]
        with lib.batch():
            for t in ts:
                time.sleep(.45)                                                    # un gros fichier qui se copie
                lib.upsert(t, t.path)
            other = sqlite3.connect(str(lib.db_path), timeout=.2)                  # pendant ce temps, tu changes une ambiance
            self.addCleanup(other.close)
            other.execute("UPDATE tracks SET mood='Joyeux' WHERE title='0'")
            other.commit()
        self.assertEqual(len(lib.all()), 3)


class TestWhole(unittest.TestCase):
    """Le morceau entier à écouter (vraies réponses de YouTube, 29/12/2026)."""
    seen = {"Takata": [("Takata", "Tali Muss - Topic", 285), ("Takata (Extended Mix)", "Tali Muss - Topic", 434), ("Takata Extended Mix", "Tali Muss", 434)],
            "Veneno": [("GAINZ - Veneno (Extended Mix) ", "Dj Renato Ortiz", 271), ("Veneno - Gainz", "TRAKTR Records", 154), ("VENENO", "De-King - Topic", 141)],
            "Insomnia": [("Nobody Expected THIS INSOMNIA Mashup | Toby DEE Live", "Toby DEE", 214), ("Faithless - Insomnia (Techno Remix)", "World of Techno", 189)]}

    def setUp(self):
        from core.youtube import YouTube
        self.y = YouTube(None, GenreMapper())
        self.asked = []

        def videos(q, now=False):
            self.asked.append(now)
            rows = next((v for k, v in self.seen.items() if all(w in q for w in k.split())), [])
            return [{"id": f"v{i}", "title": t, "by": b, "dur": d, "text": ""} for i, (t, b, d) in enumerate(rows)]
        self.y.videos = videos

    def test_the_exact_version_comes_first(self):
        self.assertEqual([v["dur"] for v in self.y.whole("Tali Muss", "Takata (Extended Mix)", 434)], [434, 434])
        self.assertEqual([v["dur"] for v in self.y.whole("Tali Muss", "Takata", 285)], [285])
        self.assertEqual([v["id"] for v in self.y.whole("GAINZ", "Veneno", 153)], ["v1"])
        self.assertTrue(all(self.asked))                                           # un clic passe devant l'analyse

    def test_better_nothing_than_another_track(self):
        self.assertEqual(self.y.whole("Toby DEE", "Insomnia", 136), [])

    def test_videos_already_in_the_results(self):
        from core.online import Match
        def tube(i, title, dur):
            return Match("YouTube", title=title, artist="Tali Muss", duration=dur, video=i)
        d = Match("Deezer", title="Takata (Extended Mix)", artist="Tali Muss", duration=434)
        self.assertEqual(self.y.among(d, [tube("a", "Takata", 285), tube("b", "Takata (Extended Mix)", 434)]), ["b"])


class Base(test_v62.TestStudio):
    pass


for _n in [n for n in dir(Base) if n.startswith("test_")]:
    setattr(Base, _n, None)


class TestStudio(Base):
    def setUp(self):
        super().setUp()
        self.net = Net([item(), item(2, "Que Spotify", "Personne", isrc="")])
        self.enr = Enricher(Settings(spotify_id=ID, spotify_secret=SECRET), GenreMapper(), self.net)
        self.st._enricher = lambda: self.enr
        p = patch.object(type(self.st), "seeker", new_callable=PropertyMock, return_value=self.enr)
        p.start()
        self.addCleanup(p.stop)

    def test_choosing_a_spotify_result(self):
        from app.studio import UserError
        t = self.st.tracks[0]
        r = self.st.api_matches(t.uid, "Pat B Conjo", wait=True)
        self.assertTrue(r["spotify"]["ready"])
        x = {x["title"]: x["id"] for x in r["items"] if x["source"] == "Spotify"}
        done = self.st.api_use(t.uid, x["Conjo"], ["album"])
        self.assertEqual((done["from"], t.album), ("Deezer", "USB 3.0 (Deezer)"))  # les infos viennent de Deezer, pas de Spotify
        was = (t.album, t.title, t.cover_file)
        r = self.st.api_matches(t.uid, "Que Spotify", wait=True)
        with self.assertRaises(UserError) as e:
            self.st.api_use(t.uid, next(m["id"] for m in r["items"] if m["title"] == "Que Spotify"), ["album", "cover", "identity"])
        self.assertIn("interdit de copier", str(e.exception))
        self.assertEqual((t.album, t.title, t.cover_file), was)

    def test_results_say_where_the_whole_track_is(self):
        t = self.st.tracks[0]
        r = self.st.api_matches(t.uid, "Pat B - Conjo", wait=True)
        tube = next(x for x in r["items"] if x["source"] == "YouTube")
        self.assertEqual(tube["whole"], [])
        v = self.st.api_video("Pat B", "Conjo", 134, whole=True)
        self.assertEqual((v["id"], v["title"]), (tube["preview"][3:], "Pat B - Conjo"))
        self.assertEqual(self.st.api_video("Pat B", "Conjo", 900, whole=True), {})
        self.st.s.use_youtube = False
        self.assertEqual(self.st.api_video("Pat B", "Conjo", 134, whole=True), {})

    def test_connecting(self):
        from app.studio import UserError
        with self.assertRaises(UserError):
            self.st.api_spotify_connect("court", SECRET)
        with patch.object(self.st, "http", lambda: Net(token=400)):
            self.assertFalse(self.st.api_spotify_connect(ID, SECRET)["ok"])
        self.assertFalse(self.st.s.spotify_id)                                     # une clé refusée n'est pas gardée
        with patch.object(self.st, "http", lambda: Net([item()])):
            self.assertTrue(self.st.api_spotify_connect(f" {ID} ", SECRET)["ok"])
        js = self.st.settings_json()
        self.assertEqual((js["spotify_id"], js["spotify_secret"], js["has_spotify_secret"]), ("", "", True))   # ne repasse jamais par l'écran
        self.assertEqual(Settings.load().spotify_secret, SECRET)

    def test_wave_of_an_excerpt(self):
        from app.server import serve
        f = io.BytesIO()
        sf.write(f, np.random.default_rng(1).normal(0, .2, (22050 * 6, 2)).astype("float32"), 22050, format="MP3")
        srv = serve(self.st, 0)
        self.addCleanup(srv.shutdown)
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def get(p):
            try:
                with op.open(urllib.request.Request(f"http://127.0.0.1:{srv.port}{p}", headers={"X-Token": srv.token}), timeout=10) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, b""
        with patch.object(self.net, "get_bytes", lambda *a, **k: f.getvalue()):
            code, raw = get("/onde/deezer/101?a=Charlotte&t=Selected&d=300")
            self.assertEqual(code, 200)
            self.assertGreater(len(raw), 3 * 400)
            self.assertEqual(get("/onde/apple/x?u=https%3A%2F%2Faudio-ssl.itunes.apple.com%2Fa.mp3")[0], 200)
            for bad in ("/onde/apple/x?u=https%3A%2F%2F127.0.0.1%2Fa", "/onde/apple/x?u=file%3A%2F%2F%2Fetc%2Fpasswd", "/onde/ailleurs/1", "/onde/deezer/abc"):
                self.assertEqual(get(bad)[0], 404, bad)


del Base


class TestInterface(unittest.TestCase):
    ui = Path(__file__).resolve().parent.parent / "app" / "ui"

    def test_official_players_only(self):
        js = (self.ui / "js" / "ailleurs.js").read_text(encoding="utf-8")
        srv = (self.ui.parent / "server.py").read_text(encoding="utf-8")
        self.assertIn("frame-src https://www.youtube-nocookie.com https://open.spotify.com;", srv)
        self.assertIn("e.origin !==", js)                                          # on n'écoute que ces deux-là
        for p in self.ui.rglob("*.js"):
            self.assertNotRegex(p.read_text(encoding="utf-8"), r"iframe_api|iframe-api/v1", p.name)       # aucun script étranger


if __name__ == "__main__":
    unittest.main()
