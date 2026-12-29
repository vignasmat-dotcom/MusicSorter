"""Tests des nouveautés 5.3 : versions, noms nettoyés, historique, mashups."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import cleaner, history, mashup, media, versions                # noqa: E402
from core.library import Journal, Library, isolate_duplicates             # noqa: E402
from core.model import Track                                              # noqa: E402
from core.organizer import render                                         # noqa: E402


class TempHome(unittest.TestCase):
    """Dossier de données temporaire (l'historique n'est pas écrit dans le vrai)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.old = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = str(self.dir / "cfg")

    def tearDown(self):
        if self.old is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self.old
        shutil.rmtree(self.dir, ignore_errors=True)


# ======================================================================================
class TestVersions(unittest.TestCase):
    def test_detect(self):
        cases = {
            "Dragonborn (Extended Mix)": "Extended", "Feel It (Radio Edit)": "Radio Edit",
            "Bomberman": "Original", "Song (Original Mix)": "Original", "Song (Ransom Edit)": "Remix",
            "Song (Hardstyle Remix) (Extended Mix)": "Remix", "X vs Y (Mashup)": "Mashup",
            "Song (Live at Defqon.1)": "Live", "Live Forever": "Original", "Song (feat. Noah)": "Original",
            "Song (Acapella)": "Acapella", "Song (Extended Edit)": "Extended", "Song (Bootleg)": "Remix",
            "Song - Radio Edit": "Radio Edit", "Song (Club Mix)": "Extended", "Flip The Switch": "Original",
        }
        for title, want in cases.items():
            self.assertEqual(versions.detect(title), want, title)
        self.assertEqual(versions.detect("Song", mix="Extended Mix"), "Extended")

    def test_render_with_versions(self):
        t = Track(path=Path("/x/a.mp3"), artist="Headhunterz", title="Dragonborn (Extended Mix)",
                  genre="Hardstyle")
        tpl = "{style}/[{artist} - ]{title}"
        self.assertEqual(render(tpl, t).as_posix(), "Hardstyle/Headhunterz - Dragonborn (Extended Mix).mp3")
        self.assertEqual(render(tpl, t, version_folders=True).as_posix(),
                         "Hardstyle/Extended/Headhunterz - Dragonborn (Extended Mix).mp3")
        plain = Track(path=Path("/x/b.mp3"), artist="A", title="Song", genre="Hardstyle")
        self.assertEqual(render(tpl, plain, version_folders=True).as_posix(), "Hardstyle/A - Song.mp3")
        self.assertEqual(render(tpl, plain, version_folders=True, version_plain="Original").as_posix(),
                         "Hardstyle/Original/A - Song.mp3")
        # le sous-dossier se place juste après le style, même s'il n'est pas en premier
        deep = "{decade}/{style}/[{artist} - ]{title}"
        t.year = "2016"
        self.assertEqual(render(deep, t, version_folders=True).as_posix(),
                         "Années 2010/Hardstyle/Extended/Headhunterz - Dragonborn (Extended Mix).mp3")
        # champ {version} dans un modèle personnalisé : pas de doublon de dossier
        self.assertEqual(render("{style}/{version}/{title}", t, version_folders=True).as_posix(),
                         "Hardstyle/Extended/Dragonborn (Extended Mix).mp3")


# ======================================================================================
class TestCleaner(TempHome):
    def test_clean_name(self):
        cases = {
            "Ransom & Mad-B - Bomberman (Official Video) [HQ] #hardstyle 🔥 [dQw4w9WgXcQ]":
                "Ransom & Mad-B - Bomberman",
            "Dance_In_Stereo_-_K-Style": "Dance In Stereo - K-Style",
            "Headhunterz - Dragonborn (Extended Mix) [Q-dance Records]": "Headhunterz - Dragonborn (Extended Mix)",
            "PREMIERE: Sub Zero Project - The Project (Official Audio) | Dirty Workz":
                "Sub Zero Project - The Project",
            "D-Block & S-te-Fan - Feel It (Radio Edit) HQ": "D-Block & S-te-Fan - Feel It (Radio Edit)",
            "Wildstylez feat. Noah Jacobs - Year Of Summer (Extended Mix)":
                "Wildstylez feat. Noah Jacobs - Year Of Summer (Extended Mix)",
            "Brennan Heart - Imaginary – Official Videoclip": "Brennan Heart - Imaginary",
            "Machinegeweer - Jebroer, Sjaak": "Machinegeweer - Jebroer, Sjaak",
        }
        for src, want in cases.items():
            self.assertEqual(cleaner.clean_name(src), want, src)

    def test_rename_and_undo(self):
        d = self.dir / "src"
        d.mkdir()
        a = d / "Artist - Song (Official Video) [HQ].mp3"
        b = d / "Artist - Song [abcDEF12345].mp3"           # donnerait le même nom : (2)
        c = d / "Clean - Name.mp3"
        for p in (a, b, c):
            p.write_bytes(b"x")
        tracks = [Track(path=p) for p in (a, b, c)]
        items = cleaner.plan_renames(tracks)
        self.assertEqual(sorted(i["dst"].name for i in items), ["Artist - Song (2).mp3", "Artist - Song.mp3"])
        action = history.begin("renommer")
        done = cleaner.apply_renames(items, action)
        action.finish()
        self.assertEqual(len(done), 2)
        self.assertTrue((d / "Artist - Song.mp3").exists())
        entry = history.entries()[0]
        self.assertEqual(entry["kind"], "renommer")
        self.assertTrue(entry["undoable"])
        self.assertEqual(entry["count"], 2)
        ch = history.undo(entry)
        self.assertEqual(ch["count"], 2)
        self.assertTrue(a.exists() and b.exists() and c.exists())
        self.assertFalse((d / "Artist - Song.mp3").exists())
        self.assertFalse(history.entries()[0]["undoable"])

    def test_tags_mode(self):
        p = self.dir / "trk01.mp3"
        p.write_bytes(b"x")
        t = Track(path=p, artist="Headhunterz", title="Dragonborn: Part 2")
        it = cleaner.plan_renames([t], mode="tags")[0]
        self.assertEqual(it["dst"].name, "Headhunterz - Dragonborn - Part 2.mp3")


# ======================================================================================
class TestHistory(TempHome):
    def _lib(self):
        root = self.dir / "lib"
        root.mkdir(exist_ok=True)
        return root, Library(root)

    def test_journal_registered_and_multi_undo(self):
        root, lib = self._lib()
        src = self.dir / "song.mp3"
        src.write_bytes(b"a")
        # 1) un rangement (copie)
        j = Journal(lib)
        dst = root / "Hardstyle" / "song.mp3"
        dst.parent.mkdir()
        shutil.copy2(src, dst)
        j.record("copy", src, dst)
        # 2) une conversion
        conv = history.begin("convertir")
        mp3 = self.dir / "clip.mp3"
        mp3.write_bytes(b"m")
        conv.record("create", self.dir / "clip.mp4", mp3)
        # 3) une simple note
        history.note("analyse", "Analyse de 2 fichiers", str(self.dir))
        es = history.entries()
        self.assertEqual([e["kind"] for e in es], ["analyse", "convertir", "ranger"])
        self.assertFalse(es[0]["undoable"])
        ranger = es[2]
        self.assertEqual(ranger["count"], 1)
        todo = history.to_undo(ranger, es)
        self.assertEqual([e["kind"] for e in todo], ["convertir", "ranger"])     # le plus récent d'abord
        for e in todo:
            history.undo(e)
        self.assertFalse(mp3.exists())
        self.assertFalse(dst.exists())
        self.assertTrue(src.exists())
        es = history.entries()
        self.assertTrue(all(not e["undoable"] for e in es))
        self.assertTrue(es[2]["undone"])

    def test_duplicates_kind_and_import(self):
        root, lib = self._lib()
        f = root / "Hardstyle" / "a.mp3"
        f.parent.mkdir()
        f.write_bytes(b"x")
        isolate_duplicates(root, ["Hardstyle/a.mp3"], log=lambda m: None)
        es = history.entries()
        self.assertEqual(es[0]["kind"], "doublons")
        # journal d'une ancienne version (pas encore dans l'historique)
        meta = root / ".musicsorter"
        (meta / "journal-20250101-120000.jsonl").write_text(
            json.dumps({"op": "create", "src": None, "dst": str(root / "x.jpg")}) + "\n", encoding="utf-8")
        self.assertEqual(history.import_library(root), 1)
        self.assertEqual(history.import_library(root), 0)                     # pas de doublon
        old = history.entries()[-1]
        self.assertEqual(old["kind"], "ranger")
        self.assertEqual(old["count"], 1)


# ======================================================================================
def TT(title, key, bpm, energy=5, artist="A", genre="Hardstyle", path=None):
    return Track(path=Path(path or f"/x/{artist}-{title}.mp3"), title=title, artist=artist, key=key,
                 bpm=bpm, energy=energy, genre=genre, duration=240)


class TestMashupPairs(unittest.TestCase):
    def test_key_and_tempo(self):
        self.assertEqual(mashup.key_match("8A", "8A")[0], 1.0)
        self.assertTrue(mashup.key_match("8A", "8B")[1].startswith("relative"))
        self.assertGreater(mashup.key_match("12A", "1A")[0], 0)
        self.assertEqual(mashup.key_match("8A", "10A")[0], 0.0)              # trop loin pour un mashup
        pct, f = mashup.tempo_gap(150, 75)
        self.assertEqual(f, 2.0)
        self.assertAlmostEqual(pct, 0.0)

    def test_find_pairs(self):
        a = TT("One", "Am", 150, artist="X")
        b = TT("Two", "Am", 148, artist="Y")
        c = TT("Three", "C", 151, artist="Z")                  # relative de Am
        d = TT("Four", "Am", 128, artist="W")                  # trop lent
        e = TT("One (Extended Mix)", "Am", 150, artist="X")    # même morceau
        f = TT("Five", "Em", 150, artist="V")                  # 9A : voisine de 8A
        g = TT("Six", "Am", 75, artist="U")                    # moitié du tempo
        rows = mashup.find_pairs([a, b, c, d, e, f, g], max_pct=4)
        pairs = {frozenset((r["a"].title, r["b"].title)) for r in rows}
        self.assertIn(frozenset(("One", "Two")), pairs)
        self.assertIn(frozenset(("One", "Three")), pairs)
        self.assertIn(frozenset(("One", "Five")), pairs)
        self.assertIn(frozenset(("One", "Six")), pairs)
        self.assertNotIn(frozenset(("One", "Four")), pairs)
        self.assertNotIn(frozenset(("One", "One (Extended Mix)")), pairs)
        self.assertEqual(len(pairs), len(rows))                                 # pas de paire en double
        best = rows[0]
        self.assertEqual(best["key"], "même tonalité")
        only = mashup.find_pairs([a, b, c, d, e, f, g], max_pct=4, target=d)
        self.assertEqual(only, [])
        with_b = mashup.find_pairs([a, b, c, d, e, f, g], max_pct=4, target=b)
        self.assertTrue(all(r["a"] is b for r in with_b))
        copy_b = TT("Two", "Am", 148, artist="Y", path="/lib/Hardstyle/Y - Two.mp3")   # copie rangée
        rows2 = mashup.find_pairs([a, b, copy_b], max_pct=4)
        self.assertEqual(len(rows2), 1)
        ext = Track(path=Path("/x/Artist - Song (Extended Mix).mp3"), title="Song", artist="Artist")
        self.assertEqual(versions.of_track(ext), "Extended")                   # d'après le nom du fichier
        same = mashup.find_pairs([a, b, TT("Seven", "Am", 150, genre="Pop")], max_pct=4, same_style=True)
        self.assertTrue(all(r["a"].genre == r["b"].genre for r in same))


@unittest.skipUnless(media.available(), "ffmpeg absent")
class TestMashupPreview(TempHome):
    SR = 44100

    def _make(self, path: Path, bpm: float, drop_bar: int, bars: int, kind: str):
        """Morceau synthétique : temps marqués (grosse caisse grave pour A, clic aigu pour B),
        silence avant le drop (sauf un léger souffle) pour qu'on sache où il est."""
        import soundfile as sf
        beat = 60.0 / bpm
        n = int((bars * 4 + 2) * beat * self.SR)
        y = np.random.default_rng(1).normal(0, 0.003, n).astype(np.float32)
        t = np.arange(int(0.05 * self.SR)) / self.SR
        if kind == "kick":
            hit = np.sin(2 * np.pi * 60 * t) * np.exp(-t * 40)
        else:
            hit = np.sin(2 * np.pi * 3000 * t) * np.exp(-t * 60)
        for k in range(drop_bar * 4, bars * 4):
            i = int(k * beat * self.SR)
            y[i:i + len(hit)] += 0.8 * hit[: len(y) - i]
        sf.write(str(path), np.stack([y, y], axis=1), self.SR)
        return Track(path=path, title=path.stem, bpm=bpm, key="Am", duration=n / self.SR,
                     cues=[{"name": "Drop", "pos": drop_bar * 4 * beat}])

    @staticmethod
    def _onsets(sig, sr, start, stop):
        env = np.abs(sig[int(start * sr):int(stop * sr)])
        hop = int(0.002 * sr)
        e = env[: len(env) // hop * hop].reshape(-1, hop).max(axis=1)
        thr = e.max() * 0.3
        on, last = [], -1e9
        for i in range(1, len(e)):
            if e[i] >= thr and e[i - 1] < thr and i * hop - last > 0.15 * sr:
                on.append(start + i * hop / sr)
                last = i * hop
        return np.array(on)

    def test_drops_aligned(self):
        a = self._make(self.dir / "a.wav", 150.0, 12, 40, "kick")
        b = self._make(self.dir / "b.wav", 146.0, 20, 48, "click")
        data, sr, info = mashup.render_preview(a, b, factor=1.0, bars_before=8, bars_after=8, bass="a")
        self.assertEqual(sr, 44100)
        bar = 240 / 150
        self.assertAlmostEqual(info["drop"], 8 * bar, places=3)
        self.assertAlmostEqual(len(data) / sr, 16 * bar, delta=0.1)
        mono = data.astype(np.float32).mean(axis=1) / 32768
        spec = np.fft.rfft(mono)
        fr = np.fft.rfftfreq(len(mono), 1 / sr)
        low = np.fft.irfft(np.where(fr < 200, spec, 0), n=len(mono))
        high = np.fft.irfft(np.where(fr > 1500, spec, 0), n=len(mono))
        d = info["drop"]
        ka = self._onsets(low, sr, d - 0.05, d + 6)
        kb = self._onsets(high, sr, d - 0.05, d + 6)
        self.assertGreater(len(ka), 8)
        self.assertGreater(len(kb), 8)
        # chaque clic de B tombe sur une grosse caisse de A (à quelques ms près)
        gaps = [np.min(np.abs(ka - x)) for x in kb]
        self.assertLess(float(np.median(gaps)), 0.012)
        self.assertLess(abs(kb[0] - d), 0.02)                 # le drop de B est sur celui de A


if __name__ == "__main__":
    unittest.main()
