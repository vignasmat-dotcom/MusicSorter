"""Tests 6.4 : extraits toujours écoutables, YouTube et Audius, titres des packs, petits fichiers."""
import io
import json
import re
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import soundfile as sf
from PIL import Image

from core import covers, extraits, identity, longues, mixer, pipeline, quality, youtube
from core.config import Settings
from core.genres import GenreMapper
from core.model import Track
from core.online import Enricher
from tests import test_v62, videos_v64 as V

MP3 = b"ID3" + b"\x00" * 9000
SHOP = {101: {"id": 101, "title": "Selected", "artist": {"name": "Charlotte de Witte"}, "duration": 300},
        102: {"id": 102, "title": "Muet", "artist": {"name": "Ana"}, "duration": 200}}


class Net:
    """Deezer dont les extraits périment, iTunes, YouTube (réponses enregistrées), Audius : sans internet."""

    def __init__(self, code=200):
        self.cache, self.code, self.asked, self.mute = None, code, [], {102}

    def get_json(self, url, params=None, use_cache=True, headers=None, now=False):
        self.asked.append((url, use_cache, now))
        m = re.search(r"api\.deezer\.com/track/(\d+)", url)
        if m and int(m[1]) in SHOP:
            sig = "neuf" if not use_cache else "perime"
            return {**SHOP[int(m[1])], "preview": "" if int(m[1]) in self.mute else f"https://cdnt-preview.dzcdn.net/{m[1]}.mp3?s={sig}"}
        if "api.deezer.com/search" in url:
            q = (params or {}).get("q", "").lower()
            return {"data": [{**x, "preview": "https://cdnt-preview.dzcdn.net/x.mp3?s=perime", "album": {"id": 1, "title": "A"}, "link": f"https://www.deezer.com/track/{i}"}
                             for i, x in SHOP.items() if x["title"].lower() in q]}
        return {}

    def get_json_status(self, url, params=None, use_cache=True, headers=None):
        return self.get_json(url, params, use_cache), 200

    def get_bytes(self, url, limit=0, *a, **k):
        self.asked.append((url, None, None))
        if "ytimg" in url:
            f = io.BytesIO()
            Image.new("RGB", (1280, 720), "red").save(f, "JPEG")
            return f.getvalue()
        return MP3 if "perime" not in url and ".mp3" in url else None

    def ask_json(self, url, body=None, once=False, **k):
        self.asked.append((url, None, None))
        if self.code != 200:
            return self.code, None
        return 200, V.page(V.find(body["query"])) if url.split("?")[0].endswith("search") else V.about(body["videoId"])

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


def enricher(net=None, **s) -> Enricher:
    return Enricher(Settings(**s), GenreMapper(), net or Net())


class TestExtraits(unittest.TestCase):
    def test_a_link_never_expires(self):
        net = Net()
        x = extraits.Extraits(lambda: e)
        e = enricher(net)
        found = e.deezer.anything("Selected")
        self.assertTrue(found[0].preview.startswith("/extrait/deezer/101?"))    # jamais l'adresse signée du cache
        data, kind = x.get("deezer", "101", "Charlotte de Witte", "Selected", 300)
        self.assertEqual((data, kind), (MP3, "audio/mpeg"))
        self.assertIn(("https://api.deezer.com/track/101", False, True), net.asked)   # fraîche, et avant l'analyse en cours
        n = len(net.asked)
        x.get("deezer", "101")
        self.assertEqual(len(net.asked), n)                                      # réécouter ne redemande rien

    def test_other_shop_when_deezer_is_silent(self):
        e = enricher()
        x = extraits.Extraits(lambda: e)
        self.assertIsNone(x.get("deezer", "102", "Ana", "Muet", 200))
        with patch.object(e.itunes, "search", return_value=SimpleNamespace(preview="https://audio-ssl.itunes.apple.com/a.mp3")):
            self.assertEqual(x.get("deezer", "102", "Ana", "Muet", 200)[0], MP3)

    def test_only_known_shops(self):
        self.assertTrue(extraits.allowed("https://cdnt-preview.dzcdn.net/a.mp3"))
        for u in ("http://cdnt-preview.dzcdn.net/a.mp3", "https://dzcdn.net.pirate.fr/a.mp3", "https://127.0.0.1/a", "", None):
            self.assertFalse(extraits.allowed(u))
        self.assertEqual(extraits.link("deezer", None), "")

    def test_old_long_versions_are_repaired(self):
        old = {"morceaux": {"k": {"r": {"preview": "https://cdnt-preview.dzcdn.net/x.mp3?s=perime", "link": "https://www.deezer.com/track/77", "artist": "Ana", "title": "Un", "dur": 300}},
                            "n": {"r": None}}}
        import tempfile
        with tempfile.TemporaryDirectory() as d, patch.object(longues, "data_dir", return_value=Path(d)):
            (Path(d) / "versions-longues.json").write_text(json.dumps(old))
            self.assertEqual(longues._load()["morceaux"]["k"]["r"]["preview"], "/extrait/deezer/77?a=Ana&t=Un&d=300")


class TestYouTube(unittest.TestCase):
    def setUp(self):
        self.e = enricher()

    def test_reads_every_layout(self):
        got = youtube.read(V.page([("Pat B - Conjo", "DJ Pat B", "2:14", "texte")]))
        self.assertEqual((got[0]["title"], got[0]["by"], got[0]["dur"], got[0]["text"]), ("Pat B - Conjo", "DJ Pat B", 134, "texte"))
        for junk in (None, [], {}, {"contents": [None, 3, {"videoRenderer": None}, {"videoRenderer": {"videoId": 5}}]}):
            self.assertEqual(youtube.read(junk), [])
        self.assertEqual([youtube.seconds(x) for x in ("3:57", "1:02:03", "", "EN DIRECT")], [237, 3723, 0, 0])

    def test_finds_what_deezer_does_not_have(self):
        for artist, title, dur, want in (("50 Cent", "Disco Inferno (Modnyy Remix)", 237, "Modnyy Remix"),
                                         ("Zatox", "Alles Verbrennt [DJ TMTZ Hardstyle Remix]", 167, "TMTZ"),
                                         ("", "LE TERRORISTE HARDCORE", 207, "TERRORISTE")):
            m = self.e.youtube.search(artist, title, dur)
            self.assertIsNotNone(m, title)
            self.assertIn(want, m.title)
            self.assertFalse(m.approx)
            self.assertEqual(m.preview, "yt:" + m.video)
        self.assertIn("Hardstyle", [s[0] for s in self.e.youtube.search("Zatox", "Alles Verbrennt [DJ TMTZ Hardstyle Remix]", 167).styles])

    def test_refuses_the_wrong_ones(self):
        self.assertIsNone(self.e.youtube.search("Ana", "Titre que personne ne connaît", 200))
        m = self.e.youtube.search("50 Cent", "Disco Inferno (Un Autre Remix)", 500)
        self.assertTrue(m is None or m.approx)

    def test_blocked_is_not_a_crash(self):
        net = Net(429)
        e = enricher(net)
        self.assertIsNone(e.youtube.search("Zatox", "Alles Verbrennt", 167))
        self.assertFalse(e.youtube.available)
        n = len(net.asked)
        self.assertEqual(e.youtube.anything("Zatox"), [])
        self.assertEqual(len(net.asked), n)                                      # on n'insiste pas pendant un quart d'heure

    def test_uploader_never_replaces_your_names(self):
        t = Track(path=Path("/x/a.wav"), artist="Moi", title="Alles Verbrennt [DJ TMTZ Hardstyle Remix]", duration=167)
        m = self.e.youtube.search("Zatox", t.title, 167)
        self.assertTrue(m.soft)
        self.e.apply(t, [m])
        self.assertEqual((t.artist, t.title), ("Moi", "Alles Verbrennt [DJ TMTZ Hardstyle Remix]"))

    def test_choices_come_from_every_shop(self):
        t = Track(path=Path("/x/a.wav"), artist="Pat B", title="Conjo", duration=134)
        self.assertIn("YouTube", {m.source for m in self.e.alternatives(t)})
        self.assertGreater(len(self.e.alternatives(t, q="Pat B - Conjo")), 1)
        off = enricher(use_youtube=False, use_audius=False)
        self.assertNotIn("YouTube", {m.source for m in off.alternatives(t)})

    def test_picture_becomes_a_square(self):
        f = io.BytesIO()
        im = Image.new("RGB", (1280, 720), "black")
        im.paste("white", (280, 0, 1000, 720))
        im.save(f, "JPEG")
        out = Image.open(io.BytesIO(covers.square(f.getvalue())))
        self.assertEqual(out.width, out.height)
        self.assertGreater(min(out.convert("L").resize((8, 8)).getdata()), 200)  # plus de bandes noires


class TestNames(unittest.TestCase):
    def test_packs_are_not_remixers(self):
        for t in ("Disco Inferno (Modnyy Remix) [DropUnited Exclusive]", "Disco Inferno (Modnyy Remix) (HQ)", "Disco Inferno (Modnyy Remix) #house #remix"):
            v, w = identity.version(t), identity.version("Disco Inferno (Modnyy Remix)")
            self.assertEqual((v["base"].strip(), v["credit"]), (w["base"].strip(), w["credit"]), t)

    def test_pool_styles(self):
        m = GenreMapper()
        for text, want in (("Latino House & Guaracha", "Latin House"), ("Guaracha House", "Aleteo & Guaracha"), ("Bass House", "Bass House")):
            self.assertEqual(m.resolve([text])[0], want, text)


class TestSound(unittest.TestCase):
    def test_every_length_is_readable(self):
        rng = np.random.default_rng(1)
        for extra in (0, 1, 5, 4095, 4096, 4097, 5000, 70_001):                  # fin de fichier plus courte qu'un bloc
            p = quality.Probe()
            p.start(44100, 2, 524_288 + extra)
            for n in (262_144, 262_144, extra):
                if n:
                    p.feed(rng.normal(0, .1, (n, 2)).astype("float32"))
            self.assertEqual(p.count, 524_288 + extra)

    def test_bass_filter_by_blocks(self):
        y = np.random.default_rng(2).normal(0, .2, (200_001, 2)).astype("float32")
        f = np.fft.rfftfreq(262_144 * 2, 1 / 44100)
        g = np.clip((np.log(210) - np.log(np.maximum(f, 1.0))) / (np.log(210) - np.log(110)), 0, 1)
        whole = np.fft.irfft(np.fft.rfft(y, 262_144 * 2, axis=0) * (0.5 - 0.5 * np.cos(np.pi * g))[:, None], axis=0)[:len(y)]
        self.assertLess(np.abs(mixer.split_bass(y) - whole).max(), 1e-3)
        for n in (0, 1, 61_440, 61_441, 65_536):
            self.assertEqual(mixer.split_bass(y[:n]).shape, (n, 2))

    def test_nearly_empty_file(self):
        p = quality.Probe()
        p.start(44100, 2, 4000)
        p.feed(np.random.default_rng(1).normal(0, .1, (4000, 2)).astype("float32"))
        r = p.result(None, 22050, 0.1, 1411, True)
        self.assertEqual(r["verdict"], quality.BROKEN)
        self.assertIn("presque vide", r["problemes"][0])


class Base(test_v62.TestStudio):
    pass


for _n in [n for n in dir(Base) if n.startswith("test_")]:
    setattr(Base, _n, None)


class TestStudio(Base):
    def setUp(self):
        super().setUp()
        self.net = Net()
        self.enr = enricher(self.net)
        self.st._enricher = lambda: self.enr
        from unittest.mock import PropertyMock, patch
        p = patch.object(type(self.st), "seeker", new_callable=PropertyMock, return_value=self.enr)
        p.start()
        self.addCleanup(p.stop)

    def test_server_plays_the_excerpt(self):
        from app.server import serve
        srv = serve(self.st, 0)
        self.addCleanup(srv.shutdown)
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def get(p, **h):
            try:
                with op.open(urllib.request.Request(f"http://127.0.0.1:{srv.port}{p}", headers={"X-Token": srv.token, **h}), timeout=10) as r:
                    return r.status, r.read(), dict(r.headers)
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, b"", {}
        link = extraits.link("deezer", 101, "Charlotte de Witte", "Selected", 300)
        code, body, head = get(link)
        self.assertEqual((code, body, head["Content-Type"]), (200, MP3, "audio/mpeg"))
        self.assertEqual(get(link, Range="bytes=0-99")[:2], (206, MP3[:100]))
        for bad in ("/extrait/deezer/102?a=&t=", "/extrait/deezer/abc", "/extrait/ailleurs/1", "/extrait/audius/..%2F1"):
            self.assertEqual(get(bad)[0], 404, bad)

    def test_the_video_is_the_last_resort(self):
        self.assertTrue(self.st.api_video("Pat B", "Conjo", 134)["id"])
        self.assertFalse(self.st.api_video("", "", 0).get("id"))
        self.net.code = 429
        self.assertFalse(self.st.api_video("Zatox", "Alles Verbrennt", 167).get("id"))

    def test_sorted_tracks_can_be_searched_again(self):
        st, d = self.st, Path(self.st.s.dest_dir)
        for name in ("LE TERRORISTE", "Zatox - Alles Verbrennt [DJ TMTZ Hardstyle Remix]"):
            sec = 207 if "TERR" in name else 167
            sf.write(str(self.dir / "in" / f"{name}.wav"), np.random.default_rng(1).normal(0, .1, sec * 8000).astype("float32"), 8000)
        st.s.style_by_ear = st.s.find_voice = False
        st.api_analyze()
        self.wait()
        st.api_confirm([t.uid for t in st.tracks])
        st.api_edit([t.uid for t in st.tracks if "Zatox" in t.artist], {"genre": "Techno"})
        self.wait()
        st.api_apply()
        self.wait()
        self.assertTrue((d / "À vérifier" / "LE TERRORISTE.wav").exists(), [str(t.path) for t in st.lib])
        n = len(st.lib)
        with patch.object(pipeline.Pipeline, "enricher", self.enr, create=True):
            st.pipe = None
            st.s.online_lookup = True
            st.api_deep([t.uid for t in st.lib])
            self.wait()
        self.assertTrue((d / "Hardcore" / "LE TERRORISTE.wav").exists(), [str(t.path) for t in st.lib])   # trouvé : il part à sa place
        zatox = next(t for t in st.lib if "Zatox" in t.artist)
        self.assertEqual((zatox.genre, zatox.title, len(st.lib)), ("Techno", "Alles Verbrennt [DJ TMTZ Hardstyle Remix]", n))   # ton style reste

    def test_quick_changes_do_not_pile_up(self):
        ids, started, go = [t.uid for t in self.st.tracks], threading.Event(), threading.Event()
        real, seen, got = mixer.prepare, [], []

        def slow(t, **k):
            seen.append(t.uid)
            started.set()
            go.wait(10)
            return real(t, **k)
        with patch.object(mixer, "prepare", slow):
            old = threading.Thread(target=lambda: got.append(self.st.api_mix_plan(ids)))
            old.start()
            started.wait(5)
            new = threading.Thread(target=lambda: got.append(self.st.api_mix_plan(ids[:2])))
            new.start()
            time.sleep(.2)
            go.set()
            old.join(20)
            new.join(20)
        self.assertEqual(len(got), 2)
        self.assertEqual(sorted(r.get("old", False) for r in got), [False, True])  # l'ancien réglage est abandonné
        self.assertEqual(len(self.st.mixes), 1)

    def test_free_search(self):
        t = self.st.tracks[0]
        r = self.st.api_matches(t.uid, "Pat B - Conjo", wait=True)
        self.assertEqual((r["q"], r["youtube"]), ("Ana Un", True))
        self.assertIn("Conjo", [x["title"] for x in r["items"]])
        self.assertFalse(any(re.search(r"https?://[^/]*(dzcdn|itunes)", x["preview"]) for x in r["items"] if x["source"] == "Deezer"))


del Base


class TestInterface(unittest.TestCase):
    ui = Path(__file__).resolve().parent.parent / "app" / "ui"

    def test_player_is_the_official_one(self):
        js = (self.ui / "js" / "ailleurs.js").read_text(encoding="utf-8")
        srv = (self.ui.parent / "server.py").read_text(encoding="utf-8")
        self.assertIn("https://www.youtube-nocookie.com", js)
        self.assertIn("frame-src https://www.youtube-nocookie.com", srv)

    def test_nothing_downloads_youtube(self):
        root = self.ui.parent.parent
        for p in [*root.glob("core/*.py"), *root.glob("app/*.py")]:
            s = p.read_text(encoding="utf-8")
            self.assertNotRegex(s, r"googlevideo|streamingData|yt_dlp|youtube_dl|pytube", p.name)


if __name__ == "__main__":
    unittest.main()
