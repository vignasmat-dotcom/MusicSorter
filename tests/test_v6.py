"""Tests 6.0 : rangement par artiste, réorganisation, étoiles et étiquettes, playlists intelligentes,
vraie qualité, même son, mixeur calé sur les temps, synchro entre PC, serveur de l'interface."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import analysis, artists, djtools, history, marks, memo, mixer, quality, reorg, samesound, smart, sync, waves   # noqa: E402
from core.cleaner import clean_name                                      # noqa: E402
from core.config import Settings, build_template                         # noqa: E402
from core.library import Library, duplicate_groups, isolate_duplicates    # noqa: E402
from core.model import ST_DUPLICATE, ST_READY, Track                     # noqa: E402
from core.organizer import plan                                          # noqa: E402
from core.pipeline import Pipeline                                       # noqa: E402
from core.textutil import accord                                         # noqa: E402


def song(bpm=128.0, secs=70.0, sr=44100, key=57, seed=1, start=0.35, intro=8, lead=1.0):
    """Petit morceau électro : grosse caisse, basse, accords, charleston ; intro puis « drop »."""
    rng, n, beat = np.random.default_rng(seed), int(secs * sr), 60.0 / bpm
    y, t = np.zeros(n, np.float32), np.arange(n) / sr
    k = np.arange(int(0.18 * sr)) / sr
    kick = (np.sin(2 * np.pi * (48 * k + 9 * (1 - np.exp(-k * 38)))) * np.exp(-k * 17)).astype(np.float32)
    kick[:int(0.004 * sr)] += rng.normal(0, 0.35, int(0.004 * sr)).astype(np.float32)
    hat = (rng.normal(0, 1, int(0.03 * sr)) * np.exp(-np.arange(int(0.03 * sr)) / sr * 160)).astype(np.float32)
    b = 0
    while start + b * beat < secs - 0.4:
        i = int((start + b * beat) * sr)
        y[i:i + len(kick)] += kick * 0.9
        j = int((start + (b + 0.5) * beat) * sr)
        if j + len(hat) < n:
            y[j:j + len(hat)] += hat * 0.12
        b += 1
    drop = start + intro * 4 * beat
    on = (t >= drop).astype(np.float32)
    for m, a in ((key, 0.10), (key + 3, 0.08), (key + 7, 0.08)):
        y += (a * lead * np.sin(2 * np.pi * 440 * 2 ** ((m - 69) / 12) * t) * (0.35 + 0.65 * on)).astype(np.float32)
    y += (0.22 * np.sin(2 * np.pi * 440 * 2 ** ((key - 24 - 69) / 12) * t) * on * np.maximum(0, -np.sin(2 * np.pi * (t - start) / beat))).astype(np.float32)   # basse à contretemps
    y[t < start * 0.9] = 0
    return np.stack([y, y], 1) * 0.6


class Temp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.old = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = str(self.dir / "cfg")
        for mod in (marks, smart):
            for a in ("_store", "_STORE", "_cache"):
                if hasattr(mod, a):
                    setattr(mod, a, None)

    def tearDown(self):
        if self.old is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self.old
        shutil.rmtree(self.dir, ignore_errors=True)

    def file(self, name, data=None):
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if data is None:
            sf.write(str(p), np.zeros((2205, 1), np.float32) + len(name) / 5000, 22050)
        else:
            sf.write(str(p), data, 44100)
        return p

    def track(self, name, **kw):
        t = Track(path=self.file(name), duration=kw.pop("duration", 200.0), status=ST_READY)
        for k, v in kw.items():
            setattr(t, k, v)
        return t


# ======================================================================================
class TestSwapped(Temp):
    def pairs(self, *names):
        return [Track(path=Path(f"/x/{a} - {b}.mp3"), artist=a, title=b) for a, b in names]

    def test_only_what_is_really_swapped(self):
        from core import identity
        good = self.pairs(("Avicii", "Levels"), ("Inconnu Total", "Une chanson"), ("Fisher", "Losing It"), ("DJ Machin", "Move Your Body"),
                          ("Quelqu'un", "Levels (Avicii Remix)"), ("Cascada", "Everytime We Touch (Hardwell & Maurice West Remix)"))
        self.assertEqual(identity.inverted(good), [])
        bad = self.pairs(("Radioactive", "Imagine Dragons (Vaskan Remix)"), ("Narcotic", "Dimitri Vegas vs Ummet Ozcan Remix"),
                         ("LyricsZone", "Avicii - Wake Me Up (Radio Edit)"), ("Say My Name", "Florence + The Machine (Morgan Seatree Remix)"))
        self.assertEqual([(a, b) for _t, a, b in identity.inverted(good + bad)],
                         [("Imagine Dragons", "Radioactive (Vaskan Remix)"), ("Dimitri Vegas vs Ummet Ozcan", "Narcotic (Dimitri Vegas vs Ummet Ozcan Remix)"),
                          ("Avicii", "Wake Me Up (Radio Edit)"), ("Florence + The Machine", "Say My Name (Morgan Seatree Remix)")])


# ======================================================================================
class TestSorting(Temp):
    def test_by_artist_one_folder_each(self):
        ts = [self.track("a.wav", artist="Tiesto", title="A", genre="Trance"),
              self.track("b.wav", artist="Tiësto & KSHMR", title="B", genre="Big Room"),
              self.track("c.wav", artist="TIËSTO feat. X", title="C", genre="Trance"),
              self.track("d.wav", artist="W&W, Blasterjaxx", title="D", genre="Big Room"),
              self.track("e.wav", artist="Dimitri Vegas, MOGUAI & Like Mike", title="E", genre="Big Room")]
        plan(ts, self.dir / "lib", build_template("artist", "", "artist_title"))
        top = [t.dest.relative_to(self.dir / "lib").parts[0] for t in ts]
        self.assertEqual(top[:3], ["Tiësto"] * 3)
        self.assertEqual(top[3:], ["W&W", "Dimitri Vegas & Like Mike"])

    def test_by_style_then_artist(self):
        t = self.track("a.wav", artist="Fisher", title="Losing It", genre="Tech House")
        plan([t], self.dir / "lib", build_template("style", "artist", "title"))
        self.assertEqual(t.dest.relative_to(self.dir / "lib").as_posix(), "Tech House/Fisher/Losing It.wav")

    def test_small_artists_together(self):
        ts = [self.track(f"{i}.wav", artist="Avicii" if i < 3 else f"Zorvak {i}", title=str(i), genre="House") for i in range(5)]
        plan(ts, self.dir / "lib", build_template("artist", "", "title"), artist_min=2)
        self.assertEqual([t.dest.parent.name for t in ts], ["Avicii"] * 3 + ["Autres artistes"] * 2)

    def test_reorganise_and_undo(self):
        s = Settings()
        s.dest_dir, s.source_dir, s.online_lookup, s.audio_analysis = str(self.dir / "lib"), str(self.dir / "src"), False, False
        s.make_playlists = s.rb_export = False
        p = Pipeline(s, log=lambda m: None)
        ts = [self.track(f"src/{a} - {x}.wav", artist=a, title=x, genre=g) for a, x, g in
              (("Avicii", "Levels", "Progressive House"), ("Fisher", "Losing It", "Tech House"), ("Avicii", "Silhouettes", "House"))]
        p.apply(ts, p.plan(ts))
        self.assertTrue((self.dir / "lib/Tech House/Fisher - Losing It.wav").exists())
        s.sort_by = "artist"
        moves = reorg.preview(self.dir / "lib", s)
        self.assertEqual(len(moves), 3)
        self.assertEqual(reorg.apply(self.dir / "lib", s, moves, log=lambda m: None), 3)
        self.assertEqual(len(list((self.dir / "lib/Avicii").glob("*.wav"))), 2)
        self.assertFalse((self.dir / "lib/Tech House").exists())                      # dossier vidé : retiré
        self.assertEqual(reorg.preview(self.dir / "lib", s), [])
        last = next(e for e in history.entries() if e["kind"] == "reorganiser")
        history.undo(last, log=lambda m: None)
        self.assertTrue((self.dir / "lib/Tech House/Fisher - Losing It.wav").exists())
        self.assertEqual(len(Library(self.dir / "lib").all()), 3)

    def test_old_settings_keep_their_sorting(self):
        for old, want in (("{style}/[{artist} - ]{title}", ("style", "")), ("{style}/{camelot}[ - {key}]/[{artist} - ]{title}", ("style", "camelot")),
                          ("{artist}/{title}", ("artist", "")), ("{year}/{title}", ("custom", ""))):
            f = Settings.path()
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"template": old, "settings_version": 7}), encoding="utf-8")
            s = Settings.load()
            self.assertEqual((s.sort_by, s.sort_then if s.sort_by != "custom" else ""), want, old)


# ======================================================================================
class TestNames(unittest.TestCase):
    def test_clean_names(self):
        for raw, want in (("01 - Avicii - Levels (Official Video) [HD]", "Avicii - Levels"), ("avicii_levels_FREE_DOWNLOAD", "avicii levels"),
                          ("Avicii - Levels (320)", "Avicii - Levels"), ("50 Cent - In Da Club", "50 Cent - In Da Club"),
                          ("2 Unlimited - No Limit", "2 Unlimited - No Limit"), ("Hardwell - Spaceman (Original Mix) [320kbps]", "Hardwell - Spaceman (Original Mix)"),
                          ("Artist - Track (174)", "Artist - Track (174)"), ("Darude - Sandstorm FLAC", "Darude - Sandstorm")):
            self.assertEqual(clean_name(raw), want)

    def test_artist_without_dash(self):
        self.assertEqual(artists.inside("avicii levels"), ("Avicii", "levels"))
        self.assertEqual(artists.inside("turn it up armin van buuren"), ("Armin van Buuren", "turn it up"))
        self.assertIsNone(artists.inside("party dont stop"))
        self.assertIsNone(artists.inside("avicii"))

    def test_duo_credited_once(self):
        self.assertEqual(artists.tidy("Dimitri Vegas & Like Mike, MOGUAI & Like Mike"), "Dimitri Vegas & Like Mike & MOGUAI")
        self.assertEqual(artists.tidy("Calvin Harris, Clementine Douglas"), "Calvin Harris, Clementine Douglas")
        self.assertEqual(artists.primary("Dimitri Vegas & Like Mike, MOGUAI & Like Mike", "Dimitri Vegas & Like Mike, MOGUAI & Like Mike"), "Dimitri Vegas & Like Mike")

    def test_plural(self):
        self.assertEqual(accord("1 morceau(x) déplacé(s)"), "1 morceau déplacé")
        self.assertEqual(accord("40 morceau(x) vérifié(s) : 1 fichier(s) douteux"), "40 morceaux vérifiés : 1 fichier douteux")


# ======================================================================================
class TestMarks(Temp):
    def test_marks_follow_the_song(self):
        st = marks.Store() if hasattr(marks, "Store") else marks.get()
        st.set("Avicii", "Levels", rating=4, labels=["peak time"])
        r, labels = st.get("AVICII", "levels")
        self.assertEqual((r, list(labels)), (4, ["peak time"]))

    def test_smart_playlists(self):
        rows = [{"uid": i, "path": f"{i}.mp3", "title": f"T{i}", "artist": "A", "main_artist": "A", "genre": "Trance" if i % 2 else "Tech House", "bpm": 120 + i,
                 "energy": i, "camelot": f"{i}A", "rating": i % 6, "labels": ["warm-up"] if i < 4 else [], "year": "2020", "added_at": "2026-01-01", "duration": 300,
                 "verdict": "bonne", "label": "", "comment": "", "mix": "", "version": "Original", "album": ""} for i in range(1, 11)]
        ids = lambda p: [r["uid"] for r in smart.select(p, rows)]                         # noqa: E731
        self.assertEqual(ids({"rules": [{"f": "genre", "op": "in", "v": ["Trance"]}, {"f": "bpm", "op": "between", "v": [123, 128]}], "match": "all", "sort": "bpm"}), [3, 5, 7])
        self.assertEqual(sorted(ids({"rules": [{"f": "camelot", "op": "mix", "v": "8A"}], "match": "all", "sort": "bpm"})), [7, 8, 9])
        self.assertEqual(sorted(ids({"rules": [{"f": "labels", "op": "in", "v": ["warm-up"]}, {"f": "energy", "op": "between", "v": [9, 10]}], "match": "any", "sort": "bpm"})), [1, 2, 3, 9, 10])


# ======================================================================================
class TestSound(Temp):
    def test_fake_quality(self):
        """Un vrai fichier plein de sons aigus, et le même coupé à 16 kHz puis annoncé en 320 kbps."""
        rng = np.random.default_rng(4)
        y = rng.normal(0, 0.12, (44100 * 25, 1)).astype(np.float32)
        spec = np.fft.rfft(y[:, 0])
        f = np.fft.rfftfreq(len(y), 1 / 44100)
        spec[f > 15900] = 0
        cut = np.fft.irfft(spec, len(y)).astype(np.float32)[:, None]

        def verdict(a, kbps):
            p = quality.Probe()
            p.start(44100, 1, len(a))
            for i in range(0, len(a), 65536):
                p.feed(a[i:i + 65536])
            return p.result(None, 22050, 25.0, kbps, False)["verdict"]
        self.assertEqual(verdict(y, 320), quality.GOOD if hasattr(quality, "GOOD") else "bonne")
        self.assertEqual(verdict(cut, 320), quality.FAKE)
        self.assertNotEqual(verdict(cut, 128), quality.FAKE)                             # 128 annoncé, 128 réel : honnête

    def test_same_sound(self):
        a, b = song(seed=1), song(bpm=128, key=50, seed=9, intro=12, lead=0.5)
        late = np.concatenate([np.zeros((44100 * 2, 2), np.float32), a * 0.5])             # plus faible, avec 2 s de silence
        sig = [samesound.sign(waves.from_audio(*self._mono(x))) for x in (a, late, b)]
        self.assertGreater(samesound.likeness(sig[0], sig[1]), samesound.SAME)
        self.assertLess(samesound.likeness(sig[0], sig[2]), 0.9)

    @staticmethod
    def _mono(y):
        return analysis.resample(y.mean(1), 44100, analysis.TARGET_SR), analysis.TARGET_SR

    def test_copy_with_another_name_is_a_duplicate(self):
        s = samesound.sign(waves.from_audio(*self._mono(song())))
        good = self.track("track07.wav", title="track07", bitrate=900, lossless=True, sound=s)
        named = self.track("x.wav", artist="Avicii", title="Levels", bitrate=128, sound=s, genre="House")
        plan([good, named], self.dir / "lib", build_template("style", "", "artist_title"))
        self.assertEqual((good.artist, good.title, good.genre), ("Avicii", "Levels", "House"))   # le bon fichier reprend le nom
        self.assertEqual(named.status, ST_DUPLICATE)
        self.assertIn("même son", named.duplicate_of)

    def test_library_duplicates_by_sound(self):
        (self.dir / "lib").mkdir(parents=True, exist_ok=True)
        lib = Library(self.dir / "lib")
        s = samesound.sign(waves.from_audio(*self._mono(song())))
        for n, (a, x) in enumerate((("Avicii", "Levels"), ("Inconnu", "piste 3"), ("Fisher", "Losing It"))):
            t = self.track(f"lib/{n}.wav", artist=a, title=x, sound=s if n < 2 else "", bitrate=320 - n)
            lib.upsert(t, t.path)
        g = duplicate_groups(lib)
        self.assertEqual([[r["path"] for r in x] for x in g], [["0.wav", "1.wav"]])
        self.assertEqual(isolate_duplicates(self.dir / "lib", ["1.wav"], log=lambda m: None), 1)
        self.assertEqual(duplicate_groups(lib), [])

    def test_known_sound_is_not_heard_twice(self):
        f = self.file("src/a.wav", song(secs=45))
        s = Settings()
        s.online_lookup, s.source_dir, s.dest_dir = False, str(self.dir / "src"), str(self.dir / "lib")
        t = Pipeline(s, log=lambda m: None).analyze([f])[0]
        self.assertAlmostEqual(t.bpm, 128, delta=0.4)
        self.assertTrue(t.sound and memo.get(memo.audio_key(f)).get("sound"))
        g = self.dir / "src/autre nom.wav"
        shutil.copy(f, g)
        t0 = time.time()
        u = Pipeline(s, log=lambda m: None).analyze([g])[0]
        self.assertLess(time.time() - t0, 1.5)
        self.assertEqual((u.bpm, u.key, u.energy, u.sound), (t.bpm, t.key, t.energy, t.sound))


# ======================================================================================
def late(y, beats, sr=44100):
    """Retard (ms) du claquement de grosse caisse sur chaque temps attendu (secondes)."""
    hi = y.mean(1) - mixer.split_bass(y, 1500, 2500).mean(1)
    e = np.convolve(np.abs(hi), np.ones(24) / 24, "same")
    out = []
    for b in beats:
        i = int(b * sr)
        w = e[max(0, i - 1500):i + 1500]
        out.append((int(np.argmax(w > 0.5 * w.max())) + max(0, i - 1500) - i) / sr * 1000)
    return np.array(out)


class TestMixer(Temp):
    def deck(self, name, bpm, **kw):
        f = self.file(name, song(bpm=bpm, secs=90, **kw))
        t = Track(path=f, artist=name, title=name, bpm=round(bpm), duration=90.0, status=ST_READY)
        return mixer.prepare(t)

    def test_grid_is_exact(self):
        d = self.deck("a.wav", 127.96, start=0.41)
        self.assertAlmostEqual(d.bpm, 127.96, delta=0.03)
        beats = d.beat(np.arange(0, 160))
        true = 0.41 + np.arange(400) * 60 / 127.96
        err = np.abs(beats[:, None] - true[None]).min(1)
        self.assertLess(float(np.median(err)), 0.006)

    def _check(self, a, b, **kw):
        m = mixer.Mix([a, b], bars=8, **kw)
        t = m.trans[0]
        self.assertNotEqual(t.kind, "echo")
        x0 = t.start - mixer.SR * 2
        y = m.read(x0, m.span(0)[1] + mixer.SR * 4)
        self.assertLessEqual(float(np.abs(y).max()), 1.0)
        # avant l'échange des basses on suit A, ensuite B : chaque coup doit tomber sur son temps
        swap, c = t.start + t.length * t.swap, m.clips[1]
        ga = a.beat(np.arange(400)) * mixer.SR
        gb = np.array([c.out_pos + c.out_of_src(b.beat(c.in_bar * 4 + k) * mixer.SR) for k in range(200)])
        beats = (np.concatenate([ga[(ga > x0 + 9000) & (ga < swap)], gb[(gb >= swap) & (gb < x0 + len(y) - 9000)]]) - x0) / mixer.SR
        d = late(y, beats)
        self.assertGreater(len(d), 40)
        self.assertLess(abs(float(np.median(d))), 3.0)
        self.assertLess(float(np.percentile(np.abs(d), 90)), 5.0)
        return m

    def test_transition_on_the_beat(self):
        self._check(self.deck("a.wav", 128.0, start=0.2), self.deck("b.wav", 126.0, start=0.63, seed=3))

    def test_drop_cut_on_the_beat(self):
        m = self._check(self.deck("a.wav", 128.0, start=0.2), self.deck("b.wav", 130.0, start=0.5, seed=3), kind="drop")
        self.assertIn(m.trans[0].kind, ("drop", "fondu"))

    def test_tempos_too_far(self):
        m = mixer.Mix([self.deck("a.wav", 128.0), self.deck("b.wav", 150.0, seed=3)], bars=8)
        self.assertEqual(m.trans[0].kind, "echo")
        self.assertIn("tempo", m.trans[0].note)

    def test_same_tempo_is_an_exact_copy(self):
        a, b = self.deck("a.wav", 128.0), self.deck("b.wav", 128.0, seed=3)
        m = mixer.Mix([a, b], bars=8, level=False)
        d = m.describe()
        self.assertEqual(len(d["clips"]), 2)
        self.assertAlmostEqual(d["transitions"][0]["ratio"], 0, delta=0.06)
        end = m.span(0)[1] + mixer.SR
        solo, _ = sf.read(str(b.path), dtype="float32", always_2d=True)
        pos = int(round(float(m.clips[1].src_at(end - m.clips[1].out_pos))))
        got, want = m.read(end, end + 20000), solo[pos:pos + 20000]
        self.assertLess(float(np.abs(got - want).max()), 0.02)

    def test_export(self):
        m = mixer.Mix([self.deck("a.wav", 128.0), self.deck("b.wav", 128.0, seed=3)], bars=8)
        f = m.export(self.dir / "mix.wav")
        self.assertAlmostEqual(sf.info(str(f)).duration, m.length / mixer.SR, delta=0.05)
        self.assertIn("b.wav", f.with_suffix(".txt").read_text(encoding="utf-8"))

    def test_set_length(self):
        """« 30 minutes » avec des morceaux joués 2 minutes : assez de morceaux dans le set."""
        pool = [Track(path=Path(f"/x/{i}.mp3"), title=str(i), artist=str(i), bpm=126 + i % 5, key=("Am", "Em", "Dm", "C")[i % 4], energy=i % 9 + 1,
                      duration=300, genre="House") for i in range(60)]
        self.assertGreaterEqual(len(djtools.build_set(pool, 30, "montée", play_bars=64)), 12)
        self.assertLessEqual(len(djtools.build_set(pool, 30, "montée")), 10)


# ======================================================================================
class TestSync(Temp):
    def test_two_computers(self):
        shared = self.dir / "OneDrive"
        shared.mkdir()

        def pc(name):
            os.environ["XDG_CONFIG_HOME"] = str(self.dir / name)
            for a in ("_store", "_STORE", "_cache"):
                if hasattr(marks, a):
                    setattr(marks, a, None)
            s = Settings.load()
            s.sync_dir, s.pc_name = str(shared), name
            s.save()
            return s
        a = pc("un")
        a.lastfm_key, a.accent = "secret-123", "#28d991"
        a.save()
        marks.get().set("Avicii", "Levels", rating=5, labels=["classique"])
        marks.get().save()
        sync.run(a)
        self.assertNotIn("secret-123", "".join(f.read_text(encoding="utf-8") for f in shared.rglob("*.json")))
        b = pc("deux")
        r = sync.run(b)
        self.assertEqual([x["nom"] for x in r["autres"]], ["un"])
        self.assertEqual(marks.get().get("Avicii", "Levels")[0], 5)
        self.assertEqual(Settings.load().lastfm_key, "")


# ======================================================================================
class TestServer(Temp):
    def setUp(self):
        super().setUp()
        from app.server import serve
        from app.studio import Studio
        src = self.dir / "src"
        for i, (a, x) in enumerate((("Avicii", "Levels"), ("Fisher", "Losing It"))):
            self.file(f"src/{a} - {x}.wav", song(bpm=126 + i * 2, secs=40, seed=i))
        s = Settings.load()
        s.source_dir, s.dest_dir, s.online_lookup, s.lastfm_key = str(src), str(self.dir / "lib"), False, "secret-456"
        s.save()
        self.st = Studio()
        self.srv = serve(self.st, 0)
        self.base = f"http://127.0.0.1:{self.srv.port}"
        self.op = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def tearDown(self):
        self.st.close()
        self.srv.shutdown()
        super().tearDown()

    def get(self, path, **headers):
        r = urllib.request.Request(self.base + path, headers={"X-Token": self.srv.token, **headers})
        with self.op.open(r, timeout=20) as x:
            return x.status, x.headers, x.read()

    def api(self, name, token=True, **args):
        h = {"Content-Type": "application/json"}
        if token:
            h["X-Token"] = self.srv.token
        r = urllib.request.Request(f"{self.base}/api/{name}", data=json.dumps(args).encode(), headers=h)
        with self.op.open(r, timeout=30) as x:
            d = json.loads(x.read())
        if not d["ok"]:
            raise RuntimeError(d["error"])
        return d["data"]

    def wait(self):
        for _ in range(400):
            if not self.st.jobs:
                return
            time.sleep(0.05)
        self.fail("tâche trop longue")

    def test_swapped_names_of_an_old_library(self):
        """Une 5.x a rangé « Levels - Avicii » avec « Levels » comme artiste : proposé, corrigé, jamais redemandé."""
        self.api("analyze", paths=[str(self.dir / "src")])
        self.wait()
        self.api("apply")
        self.wait()
        lib = self.api("state")["library"]
        self.assertEqual(self.api("inverted")["items"], [])
        for t in lib:
            self.api("edit", uids=[t["uid"]], fields={"artist": t["title"], "title": t["artist"] + " (Remix)"})
        items = {x["was"][0]: x for x in self.api("inverted")["items"]}
        self.assertEqual({(x["artist"], x["title"]) for x in items.values()}, {("Avicii", "Levels (Remix)"), ("Fisher", "Losing It (Remix)")})
        x = items["Levels"]
        self.assertEqual(self.api("inverted.fix", items=[{k: x[k] for k in ("uid", "artist", "title")}], ok=[items["Losing It"]["uid"]])["n"], 1)
        self.assertEqual(self.api("inverted")["items"], [])                              # l'autre a été laissé exprès
        self.assertEqual(sorted((t["artist"], t["title"]) for t in self.api("state")["library"]), [("Avicii", "Levels (Remix)"), ("Losing It", "Fisher (Remix)")])
        self.assertTrue(list((self.dir / "lib").rglob("Avicii - Levels (Remix).wav")))

    def test_page_memory_survives_a_restart(self):
        """La page change d'adresse à chaque lancement : c'est le moteur qui retient le volume, les vues, le mix."""
        from app.studio import Studio
        self.assertTrue(self.api("state")["upgraded"])                                   # réglages d'une version 5
        self.api("remember", values={"neuf6": True, "vol": 0.4, "mix": {"paths": ["é.wav"], "name": "Soirée"}, "x" * 80: 1})
        again = Studio()
        try:
            d = again.api_state()
            self.assertFalse(d["upgraded"])
            self.assertEqual(d["ui"], {"neuf6": True, "vol": 0.4, "mix": {"paths": ["é.wav"], "name": "Soirée"}})
        finally:
            again.close()

    def test_everything(self):
        with self.assertRaises(urllib.error.HTTPError):                                   # sans le jeton : refusé
            self.api("state", token=False)
        with self.assertRaises(urllib.error.HTTPError):
            self.get("/js/../../../core/config.py")
        self.assertNotIn("secret-456", json.dumps(self.api("state")))
        self.api("analyze")
        self.wait()
        ts = self.api("state")["tracks"]
        self.assertEqual({t["st"] for t in ts}, {"ready"})
        u = next(t["uid"] for t in ts if t["artist"] == "Avicii")
        self.api("mark", uids=[u], rating=5, add=["peak time"])
        self.api("edit", uids=[u], fields={"genre": "Progressive House"})
        code, head, body = self.get(f"/audio/{u}.wav", Range="bytes=100-299")             # écoute à partir de n'importe où
        self.assertEqual((code, len(body)), (206, 200))
        self.assertIn("/", head["Content-Range"])
        self.assertEqual(self.get(f"/wave/{u}")[2][:4], b"MSW1")
        self.api("apply")
        self.wait()
        self.assertTrue((self.dir / "lib/Progressive House/Avicii - Levels.wav").exists())
        lib = self.api("state")["library"]
        self.assertEqual(sorted((t["artist"], t["rating"], tuple(t["labels"])) for t in lib), [("Avicii", 5, ("peak time",)), ("Fisher", 0, ())])
        p = self.api("playlist.save", playlist={"name": "Top", "rules": [{"f": "rating", "op": "between", "v": [4, 5]}], "match": "all", "sort": "artist"})
        self.assertEqual(len(next(x for x in self.api("state")["playlists"] if x["id"] == p["id"])["uids"]), 1)
        self.api("settings.set", changes={"sort_by": "artist"})
        self.assertEqual(self.api("reorg.preview")["n"], 2)
        self.api("reorg.apply")
        self.wait()
        self.assertTrue((self.dir / "lib/Avicii/Avicii - Levels.wav").exists())
        m = self.api("mix.plan", uids=[t["uid"] for t in self.api("state")["library"]], options={"bars": 4})
        self.assertEqual(len(m["clips"]), 2)
        self.assertEqual(self.get(f"/mix/{m['id']}.wav", Range="bytes=0-43")[2][:4], b"RIFF")
        n = self.api("history")["items"]
        first = next(e for e in reversed(n) if e["undoable"])
        self.api("undo", id=first["id"])                                                  # tout revient comme au départ
        self.wait()
        self.assertEqual([p for p in (self.dir / "lib").rglob("*.wav")], [])
        self.assertEqual(len(list((self.dir / "src").glob("*.wav"))), 2)


if __name__ == "__main__":
    unittest.main()
