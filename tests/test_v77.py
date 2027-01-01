"""Version 7.7 : tri éclair, conversion en lot, Serato, Traktor et VirtualDJ, et le début exact des MP3."""
from __future__ import annotations

import json
import os
import shutil
import struct
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_HOME = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _HOME
os.environ["HOME"] = os.environ["USERPROFILE"] = _HOME

from mutagen.id3 import GEOB, ID3  # noqa: E402
from app.studio import Studio, UserError  # noqa: E402
from core import autres, convertir, history, listes, media, memo, mp3, rekordbox, serato, structure, tags  # noqa: E402
from core.config import ARCHIVES_DIR, PLAYLISTS_DIR, Settings  # noqa: E402
from core.library import Library  # noqa: E402
from core.model import Track  # noqa: E402

CUES = [{"kind": "grid", "name": "", "pos": 0.5, "bpm": 150.0, "beat": 3}, {"kind": "intro", "name": "Intro", "pos": 0.5}, {"kind": "drop", "name": "Drop", "pos": 8.5},
        {"kind": "break", "name": "Break", "pos": 14.9}]
OPTS = {"kinds": list(structure.KINDS), "auto": True, "loop_beats": 0, "grid": True}
MARKS = [{"name": "Intro", "pos": 0.05, "end": 0, "slot": 0, "rgb": (40, 226, 20)}, {"name": "Montée", "pos": 61.234, "end": 0, "slot": 1, "rgb": (255, 214, 0)},
         {"name": "Boucle", "pos": 0.05, "end": 12.85, "slot": -1, "rgb": None}]


def frames(modes=(1, 1, 1, 1, 1, 1), info=True, delay=576) -> bytes:
    """Un début de MP3 (MPEG 1, 128 kbps, 44,1 kHz) : une trame d'infos LAME, puis des trames vides. `modes` : 0 stéréo, 1 stéréo jointe."""
    out = []
    for k, m in enumerate(modes):
        b = bytearray(417)
        b[:4] = bytes((0xFF, 0xFB, 0x90, m << 6))
        if info and k == 0:
            b[36:44] = b"Info" + struct.pack(">I", 15)
            y = 44 + 4 + 4 + 100 + 4
            b[y:y + 9] = b"LAME3.100"
            b[y + 21:y + 24] = (delay << 12 | 1000).to_bytes(3, "big")
        out.append(bytes(b))
    return b"".join(out)


def noise(sec, sr=44100, seed=1):
    return (np.random.default_rng(seed).normal(size=(int(sr * sec), 2)) * 0.1).astype(np.float32)


class DebutDesMp3(unittest.TestCase):
    def test_trois_facons_de_compter(self):
        late, tr = 1105 / 44100, 1152 / 44100
        for modes, info, rb, whole in (((1,) * 6, True, late + tr, late + tr), ((0, 1, 1, 1, 1, 1), True, late, late + tr), ((1,) * 6, False, 0, 0)):
            s = mp3.read(frames(modes, info))
            self.assertAlmostEqual(s.rekordbox, rb, 6)
            self.assertAlmostEqual(s.whole, whole, 6)
        self.assertIsNone(mp3.read(b"rien du tout" * 50))

    def test_infos_id3_passees_et_autres_formats(self):
        d = Path(tempfile.mkdtemp())
        p = d / "a.mp3"
        p.write_bytes(b"ID3\x03\0\0" + bytes((0, 0, 2, 0)) + b"\0" * 256 + frames())
        self.assertAlmostEqual(mp3.to_rekordbox(p), (1105 + 1152) / 44100, 6)
        (d / "b.flac").write_bytes(b"fLaC")
        self.assertEqual((mp3.to_rekordbox(d / "b.flac"), mp3.to_whole(d / "absent.mp3")), (0.0, 0.0))

    def test_le_silence_compte_par_rekordbox(self):
        """Un repère posé à 8,5 s ici se trouve 51 ms plus loin dans rekordbox, et revient au même endroit en le relisant."""
        d = Path(tempfile.mkdtemp())
        (d / "a.mp3").write_bytes(frames())
        rows = [{"path": "a.mp3", "title": "T", "artist": "A", "bpm": 150, "duration": 20, "cues": json.dumps(CUES), "genre": "X"}]
        rekordbox.export_xml(rows, d, d / "r.xml", "classic", None, lambda *_: None, cue_opts=OPTS)
        t = ET.parse(d / "r.xml").find(".//TRACK[@Name='T']")
        self.assertEqual([m.get("Start") for m in t.iter("POSITION_MARK") if m.get("Num") == "-1"], ["0.551", "8.551", "14.951"])
        self.assertEqual(t.find("TEMPO").get("Inizio"), "0.551")
        x = Track(path=d / "a.mp3", rb={"marks": [{"Name": "x", "Type": "0", "Start": "8.551", "Num": "2", "Red": "1", "Green": "2", "Blue": "3"}]})
        self.assertAlmostEqual(autres.marks_of(x, OPTS)[0]["pos"], 8.5, 2)


class Serato(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.p = self.d / "a.mp3"
        self.p.write_bytes(frames((1,) * 60))
        t = ID3()
        t.add(GEOB(encoding=0, mime="x", desc="autre", data=b"reste"))
        t.save(self.p)

    def geob(self, n):
        f = ID3(self.p).get(f"GEOB:{n}")
        return f.data if f else b""

    def test_aller_retour(self):
        what, k, old = serato.write(self.p, MARKS, {"pos": 0.25, "bpm": 150.0})
        self.assertEqual((what, old), ("fait", []))
        raw = self.geob(serato.MARKS)
        self.assertEqual((len(raw), raw[:2]), (470, b"\1\1"))                                     # la place que Serato réserve
        self.assertEqual(serato.said(serato.entries(raw)), [("boucle", 0, 50, 12850, "Boucle"), ("repère", 0, 50, 0, "Intro"), ("repère", 1, 61234, 0, "Montée")])
        self.assertEqual(struct.unpack(">BBIff", self.geob(serato.GRID)[:-1]), (1, 0, 1, 0.25, 150.0))
        self.assertEqual([n for n, _ in serato.entries(raw)], ["COLOR", "CUE", "CUE", "LOOP", "BPMLOCK"])
        self.assertEqual(self.geob("autre"), b"reste")
        self.assertEqual(serato.write(self.p, MARKS, {"pos": 0.25, "bpm": 150.0}, k)[0], "pareil")
        self.assertEqual(serato.write(self.p, MARKS[:1], None, k)[0], "fait")                     # nos repères changent, la grille n'est plus demandée
        self.assertEqual(self.geob(serato.GRID), b"")

    def test_un_bloc_plus_long_grandit_par_paliers(self):
        many = [{"name": f"Repère numéro {i} avec un nom long", "pos": i, "end": 0, "slot": i, "rgb": (255, 0, 0)} for i in range(8)]
        serato.write(self.p, many)
        raw = self.geob(serato.MARKS)
        self.assertEqual(len(raw), 470 + 512)
        self.assertEqual(len(serato.said(serato.entries(raw))), 8)
        self.assertTrue(all(len(x) <= 72 for x in raw[2:].rstrip(b"\0").split(b"\n")))

    def test_les_reperes_deja_la_restent(self):
        serato.write(self.p, [{"name": "Cue 1", "pos": 3, "end": 0, "slot": 0, "rgb": None}])      # (Mixed In Key, ou Serato : pas de trace chez nous)
        before = self.geob(serato.MARKS)
        what, _k, _o = serato.write(self.p, MARKS, None, "")
        self.assertEqual((what, self.geob(serato.MARKS)), ("d'avant", before))
        what, k, old = serato.write(self.p, MARKS, None, "", over=True)                           # « Mettre les miens à la place »
        self.assertEqual((what, len(old)), ("fait", 2))
        self.assertEqual(len(serato.said(serato.entries(self.geob(serato.MARKS)))), 3)
        self.assertTrue(serato.clear(self.p, k, old))
        self.assertEqual(self.geob(serato.MARKS), before)                                          # rendus au bit près
        self.assertFalse(serato.clear(self.p, k))                                                  # plus à nous : on n'y touche pas

    def test_ancien_bloc_vide_efface_et_plein_respecte(self):
        empty = b"\2\5" + struct.pack(">I", 14) + (b"\x7f" * 5 + b"\x7f" * 5 + b"\0" + b"\x7f" * 5 + b"\0\0\0\0" + b"\x03\0") * 14 + b"\x07\x7f\x7f\x7f"
        t = ID3(self.p)
        t.add(GEOB(encoding=0, mime="x", desc=serato.OLD, data=empty))
        t.save(self.p)
        self.assertEqual(serato.write(self.p, MARKS)[0], "fait")
        self.assertEqual(self.geob(serato.OLD), b"")
        t = ID3(self.p)
        t.delall(f"GEOB:{serato.MARKS}")
        t.add(GEOB(encoding=0, mime="x", desc=serato.OLD, data=empty[:6] + b"\0\0\0\3T" + empty[11:26] + b"\1" + empty[27:]))
        t.save(self.p)
        self.assertEqual(serato.write(self.p, MARKS)[0], "d'avant")
        t = ID3(self.p)
        t.add(GEOB(encoding=0, mime="x", desc=serato.MARKS, data=b"\7\7bizarre"))                   # une forme inconnue
        t.save(self.p)
        self.assertEqual(serato.write(self.p, MARKS, over=True)[0], "d'avant")

    def test_flac_aiff_et_le_reste(self):
        for ext, want in (("flac", "fait"), ("aiff", "fait"), ("wav", "format"), ("ogg", "format")):
            p = self.d / f"b.{ext}"
            sf.write(p, noise(1), 44100)
            g = {"pos": 0.1, "bpm": 140.0}
            what, k, _ = serato.write(p, MARKS, g)
            self.assertEqual(what, want, ext)
            if want == "fait":
                self.assertEqual(serato.write(p, MARKS, g, k)[0], "pareil", ext)
                self.assertTrue(serato.clear(p, k))
                self.assertFalse([x for x in (tags.open_audio(p).tags or {}) if "serato" in str(x).lower()])

    def test_caisses_et_dossier(self):
        c = serato.crate([Path(os.path.abspath(os.sep)) / "Musique" / "Éric.mp3"])
        self.assertEqual(c[:8], b"vrsn" + struct.pack(">I", 56))
        self.assertEqual(serato.crate_paths(c), ["Musique/Éric.mp3"])
        home = self.d / "Musique"
        self.assertEqual(serato.folder(self.d, [home]), home / "_Serato_")
        self.assertEqual(serato.near((230, 40, 40)), 0xCC0000)
        self.assertEqual(serato.near((90, 90, 90)), 0)
        t = {"groups": [("Styles", [("Hard/style", [NS(path=self.p)]), ("Hard:style", [])]), ("Playlists", []), ("Sets", [])]}
        sub = self.d / "_Serato_" / "Subcrates"
        sub.mkdir(parents=True)
        for n in ("Mes sons", "MusicSorter%%À moi", "MusicSorter%%Styles%%Vieux"):
            (sub / f"{n}.crate").write_bytes(b"x")
        self.assertEqual(autres.to_crates(t["groups"], self.d / "_Serato_"), 2)
        left = {x.stem for x in sub.iterdir()}
        self.assertTrue({"Mes sons", "MusicSorter%%À moi", "MusicSorter", "MusicSorter%%Styles"} <= left and "MusicSorter%%Styles%%Vieux" not in left)
        self.assertEqual(len([x for x in left if x.startswith("MusicSorter%%Styles%%")]), 2)        # deux noms voisins : deux caisses


class TraktorEtVirtualDJ(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        p = self.d / "Trance & Co" / "a.mp3"
        p.parent.mkdir()
        p.write_bytes(frames())
        self.t = Track(path=p, title="Titre\x01 <1>", artist="A & B", genre="Trance", bpm=150, key="F#m", rating=4, duration=200.5, bitrate=320, size=4096, year="2024", cues=CUES)

    def test_cles(self):
        self.assertEqual([autres.traktor_key(k) for k in ("C", "B", "Cm", "F#m", "Gbm", "Bbm", "A#m", "", "H")], [0, 11, 12, 18, 18, 22, 22, -1, -1])

    def test_grille_sur_la_premiere_mesure(self):
        g = autres.grid_of(self.t, OPTS)                                                          # le troisième temps est à 0,5 s : la mesure commence 0,8 s avant
        self.assertAlmostEqual(g["pos"], -0.3)
        _m, g = autres.later([], g, 0.0)
        self.assertAlmostEqual(g["pos"], 1.3)
        self.assertIsNone(autres.grid_of(self.t, {**OPTS, "grid": False}))
        self.t.rb = {"tempo": [{"Inizio": "0.1", "Bpm": "150.00"}, {"Inizio": "60", "Bpm": "151.00"}]}
        self.assertIsNone(autres.grid_of(self.t, OPTS))                                           # un tempo qui bouge : on laisse faire l'autre logiciel
        self.t.rb = {"tempo": [{"Inizio": f"{1 + mp3.to_rekordbox(self.t.path):.6f}", "Bpm": "150.00", "Battito": "1"}]}
        self.assertAlmostEqual(autres.grid_of(self.t, {**OPTS, "grid": False})["pos"], 1.0, 4)      # celle de ton rekordbox suit toujours

    def test_nml(self):
        d, n = autres.to_traktor([("Styles", [("Trance", [self.t])]), ("Sets", [("Samedi", [self.t, self.t])])], [self.t], self.d, OPTS)
        self.assertEqual(n, 2)
        r = ET.parse(d / "MusicSorter.nml").getroot()
        e = r.find("COLLECTION/ENTRY")
        loc = e.find("LOCATION")
        self.assertEqual((r.get("VERSION"), e.get("TITLE"), e.get("ARTIST"), loc.get("FILE")), ("19", "Titre <1>", "A & B", "a.mp3"))
        self.assertTrue(loc.get("DIR").endswith("/:Trance & Co/:"))
        self.assertEqual((e.find("INFO").get("RANKING"), e.find("MUSICAL_KEY").get("VALUE"), e.find("INFO").get("PLAYTIME")), ("204", "18", "200"))
        late = (1105 + 1152) / 44.1
        cues = [(c.get("TYPE"), c.get("HOTCUE"), round(float(c.get("START")) - late, 2)) for c in e.iter("CUE_V2")]
        self.assertEqual(cues, [("4", "-1", 1300.0), ("0", "0", 500.0), ("0", "1", 8500.0), ("0", "2", 14900.0)])
        self.assertEqual(e.find("CUE_V2/GRID").get("BPM"), "150.000000")
        pl = ET.parse(d / "Playlists" / "Sets - Samedi.nml").getroot()
        keys = [k.get("KEY") for k in pl.iter("PRIMARYKEY")]
        self.assertEqual((len(keys), keys[0]), (2, loc.get("VOLUME") + loc.get("DIR") + loc.get("FILE")))
        autres.to_traktor([("Styles", [("Trance", [self.t])])], [self.t], self.d, OPTS)              # le set n'existe plus : son fichier non plus
        self.assertEqual([x.name for x in (d / "Playlists").iterdir()], ["Styles - Trance.nml"])

    def test_listes_de_virtualdj(self):
        home = self.d / "VDJ"
        mine = home / "MyLists" / "MusicSorter.subfolders"
        (mine / "Styles.subfolders").mkdir(parents=True)
        (mine / "À moi.vdjfolder").write_text("x")
        (mine / "Styles.subfolders" / "Vieux.vdjfolder").write_text("x")
        self.assertEqual(autres.to_virtualdj([("Styles", [("Trance", [self.t])]), ("Playlists", []), ("Sets", [])], home), 1)
        s = ET.parse(mine / "Styles.subfolders" / "Trance.vdjfolder").find("song")
        self.assertEqual((s.get("path"), s.get("artist"), s.get("idx"), s.get("size")), (str(self.t.path), "A & B", "0", "4096"))
        self.assertEqual(sorted(x.name for x in mine.rglob("*.vdjfolder")), ["Styles.vdjfolder", "Trance.vdjfolder", "À moi.vdjfolder"])

    def test_reperes_en_double_de_rekordbox(self):
        """rekordbox note un repère en mémoire et sur un pad : un seul ici, avec son pad."""
        m = {"Name": "Drop", "Type": "0", "Start": "10.000"}
        self.t.rb = {"marks": [{**m, "Num": "-1"}, {**m, "Num": "3", "Red": "1", "Green": "2", "Blue": "3"}, {"Name": "b", "Type": "4", "Start": "20", "End": "24", "Num": "-1"}, {"Name": "vide", "Type": "4", "Start": "30", "End": "30", "Num": "-1"}]}
        got = autres.marks_of(self.t, OPTS)
        self.assertEqual([(x["name"], x["slot"], x["rgb"], bool(x["end"])) for x in got], [("Drop", 3, (1, 2, 3), False), ("b", -1, None, True)])
        late = autres.later(got, None, 0.05)[0]
        self.assertEqual([round(a["pos"] - b["pos"], 6) for a, b in zip(late, got)], [0.05, 0.05])
        self.assertEqual((late[0]["end"], round(late[1]["end"] - got[1]["end"], 6)), (0.0, 0.05))


class Petits(unittest.TestCase):
    def test_avis_sur_la_qualite(self):
        v = lambda q, kbps, rate: convertir.verdict({"verdict": q, "kbps": kbps}, rate)["verdict"]                          # noqa: E731
        from core.quality import BROKEN, FAKE, GOOD, LOW, OK_
        self.assertEqual([v(GOOD, 0, 320), v(GOOD, 0, 192), v(FAKE, 192, 320), v(FAKE, 128, 192), v(BROKEN, 0, 320), v(OK_, 224, 320), v(FAKE, 128, 128)], [GOOD, OK_, FAKE, FAKE, BROKEN, OK_, LOW])

    def test_les_sets_suivent(self):
        d = Path(tempfile.mkdtemp())
        (d / PLAYLISTS_DIR).mkdir()
        ts = []
        for g, a, b, s in (("Hardstyle", "A", "Un", 200.2), ("Trance", "B", "Deux (Extended Mix)", 300)):
            p = d / g / f"{a} - {b}.mp3"
            p.parent.mkdir()
            p.write_bytes(b"x")
            ts.append(NS(path=p, artist=a, title=b, duration=s))
        f = d / PLAYLISTS_DIR / "Set - Soir.m3u8"
        f.write_text("\n".join(("#EXTM3U", "#EXTINF:200,A - Un", os.path.join("..", "Hardstyle", "A - Un.flac"), "#EXTINF:300,B - Deux (Extended Mix)", str(d / "Hardstyle" / "B - Deux.mp3"),
                                "#EXTINF:90,Z - Parti", "rien.mp3")) + "\n", encoding="utf-8")
        self.assertEqual((listes.heal(d, ts), listes.heal(d, ts)), (2, 0))
        self.assertEqual([(n, [t.title for t in x]) for n, x in listes.sets_in(d, ts)], [("Soir", ["Un", "Deux (Extended Mix)"])])
        self.assertIn("rien.mp3", f.read_text(encoding="utf-8"))


@unittest.skipUnless(media.available(), "ffmpeg absent")
class Application(unittest.TestCase):
    """Une vraie petite bibliothèque : trois FLAC, un WAV, un AIFF."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "Dl").mkdir()
        for i, ext in enumerate(("flac", "flac", "flac", "wav", "aiff")):
            p = self.d / "Dl" / f"Artiste {i} - Titre {i}.{ext}"
            sf.write(p, noise(21 + i, seed=i), 44100)
            t = tags.read_track(p)
            t.artist, t.title, t.genre, t.year, t.rating, t.bpm = f"Artiste {i}", f"Titre {i}", "Hardstyle" if i < 3 else "Trance", "2024", 4, 150
            tags.write_track(p, t)
        shutil.rmtree(history.hist_dir(), ignore_errors=True)
        for n in (autres.TRACES, autres.BEFORE):
            (Path(_HOME) / "MusicSorter" / n).unlink(missing_ok=True)
        s = Settings.load()
        s.source_dir, s.dest_dir, s.online_lookup, s.fetch_covers, s.find_voice, s.style_by_ear = str(self.d / "Dl"), str(self.d / "Bib"), False, False, False, False
        s.save()
        self.st = Studio()
        self.ev = []
        self.st._emit = self.ev.append
        self.st.api_analyze()
        self.wait()
        self.st.api_apply()
        self.wait()
        self.by = {t.title: t.uid for t in self.st.lib}

    def tearDown(self):
        self.st.close()
        shutil.rmtree(self.d, ignore_errors=True)

    def wait(self, sec=90):
        end = time.time() + sec
        while self.st.jobs and time.time() < end:
            time.sleep(0.02)

    def said(self, ev):
        return [e for e in self.ev if e.get("ev") == ev][-1]

    def track(self, i):
        return self.st.by_uid[self.by[f"Titre {i}"]]

    def test_copie_a_part(self):
        st, out = self.st, self.d / "Clé"
        p = st.api_convert_plan(genre="Trance")
        self.assertEqual((p["n"], dict(p["styles"])), (2, {"Hardstyle": 3, "Trance": 2}))
        for bad in ({"where": "copy"}, {"where": "copy", "out": str(self.d / "Bib" / "x")}, {"where": "replace", "folder": str(self.d / "Dl")}, {"where": "copy", "folder": str(self.d / "absent"), "out": str(out)}):
            with self.assertRaises(UserError):
                st.api_convert(**bad)
        st.api_convert(where="copy", out=str(out))
        self.wait()
        r = self.said("converted")
        self.assertEqual((r["n"], r["bad"], r["skip"]), (5, [], 0))
        made = sorted(x.relative_to(out).as_posix() for x in out.rglob("*") if x.is_file())
        self.assertEqual(made[0], "Hardstyle/Artiste 0 - Titre 0.mp3")
        t = tags.read_track(out / made[0])
        self.assertEqual((t.artist, t.title, t.year, t.rating, t.bitrate), ("Artiste 0", "Titre 0", "2024", 4, 320))
        self.assertAlmostEqual(t.duration, 21, delta=0.2)
        self.assertEqual(len(st.lib), 5)
        self.assertTrue(all(x.lossless for x in st.lib))
        st.api_convert(where="copy", out=str(out))                                                 # relancée : tout est déjà là
        self.wait()
        self.assertEqual((self.said("converted")["n"], self.said("converted")["skip"]), (0, 5))
        st.api_undo()
        self.wait()
        self.assertEqual([x for x in out.rglob("*") if x.is_file()], [])

    def test_a_la_place_puis_annule(self):
        st, root = self.st, self.d / "Bib"
        t = self.track(0)
        Library(root).update(t.path, cues=json.dumps(CUES), rb_extra=json.dumps({"marks": [{"Name": "x", "Type": "0", "Start": "8.000", "Num": "0"}]}))
        st.load_library()
        sf.write(root / "Hardstyle" / "Artiste 1 - Titre 1.mp3", noise(2), 44100, format="WAV")          # un autre fichier porte déjà ce nom
        st.api_set_save([self.by["Titre 0"], self.by["Titre 3"]], "Soir")
        st.api_convert(where="replace", uids=[self.by[f"Titre {i}"] for i in (0, 1, 3)])
        self.wait()
        r = self.said("converted")
        self.assertEqual((r["n"], r["bad"]), (3, []))
        t = self.track(0)
        self.assertEqual((t.path.name, t.lossless, t.bitrate, t.rating, len(t.cues)), ("Artiste 0 - Titre 0.mp3", False, 320, 4, 4))
        self.assertEqual(self.track(1).path.name, "Artiste 1 - Titre 1 (2).mp3")
        self.assertAlmostEqual(float(t.rb["marks"][0]["Start"]) - 8, mp3.to_rekordbox(t.path), 2)
        self.assertGreater(mp3.to_rekordbox(t.path), 0.02)
        self.assertTrue(memo.get(memo.audio_key(t.path)).get("quality"))                           # rien à réécouter
        self.assertTrue((root / ARCHIVES_DIR / "Hardstyle" / "Artiste 0 - Titre 0.flac").exists())
        self.assertEqual([len(x) for _n, x in listes.sets_in(root, st.lib)], [2])                  # le set suit ses morceaux
        self.assertTrue(any(x.path == t.path and not x.lossless for x in st.tracks))                # la liste « Trier » aussi
        e = history.entries()[0]
        self.assertEqual((e["kind"], e["count"], history.describe(e)), ("mp3", 3, "3 fichiers remplacés par un MP3"))
        st.api_undo(e["id"])
        self.wait()
        self.assertEqual(sorted(x.path.suffix for x in st.lib), [".aiff", ".flac", ".flac", ".flac", ".wav"])
        self.assertEqual(self.by, {x.title: x.uid for x in st.lib})
        self.assertEqual([x.name for x in root.rglob("*.mp3")], ["Artiste 1 - Titre 1.mp3"])
        self.assertEqual([len(x) for _n, x in listes.sets_in(root, st.lib)], [2])
        self.assertEqual(list(self.d.rglob(".ms-*")), [])

    def test_arret_et_fichier_ouvert(self):
        st = self.st
        real, seen = convertir.in_place, []

        def busy(t, *a, **k):
            if t.title == "Titre 2" and not seen:
                seen.append(1)
                raise convertir.Busy("le fichier est ouvert ailleurs")
            return real(t, *a, **k)
        with mock.patch.object(convertir, "in_place", busy):
            st.api_convert(where="replace", genre="Hardstyle")
            self.wait()
        self.assertEqual((self.said("converted")["n"], self.said("converted")["bad"]), (3, []))      # refait à la fin
        st.api_convert(where="replace")
        st.jobs["convertir"].stop.set()
        self.wait()
        r = self.said("converted")
        self.assertTrue(r["stopped"])
        self.assertEqual(r["n"], sum(1 for t in st.lib if not t.lossless) - 3)
        self.assertEqual(list(self.d.rglob(".ms-*")) + list(self.d.rglob("*.part.mp3")), [])

    def test_vers_les_autres_logiciels(self):
        st, home = self.st, Path(_HOME)
        shutil.rmtree(home / "Documents", ignore_errors=True)
        lib = Library(self.d / "Bib")
        for t in st.lib:
            lib.update(t.path, cues=json.dumps(CUES))
        st.load_library()
        with self.assertRaises(UserError):
            st.api_others_send("virtualdj")                                                        # pas sur ce PC
        (home / "Documents" / "VirtualDJ").mkdir(parents=True)
        (home / "Documents" / "VirtualDJ" / "settings.xml").write_text("<x/>")
        o = st.api_others()
        self.assertEqual((o["n"], o["cues"], o["deaf"], o["virtualdj"]["found"]), (5, 5, 1, True))
        keys = {t.uid: memo.audio_key(t.path) for t in st.lib}
        for to, n in (("serato", 4), ("virtualdj", 4), ("traktor", 5)):
            st.api_others_send(to)
            self.wait()
            r = self.said("others")
            self.assertEqual((r["to"], r["cues"], r["lists"], r.get("bad", [])), (to, n, dict(o["lists"])["Styles"], []))
        self.assertEqual({t.uid: memo.audio_key(t.path) for t in st.lib}, keys)                    # le son n'a pas changé
        c = [x for f in (home / "Music" / "_Serato_" / "Subcrates").glob("MusicSorter%%Styles%%*.crate") for x in serato.crate_paths(f.read_bytes())]
        self.assertEqual((len(c), len(set(c)), all(Path(os.path.splitdrive(self.d)[0] + os.sep + x).exists() for x in c)), (5, 5, True))       # chaque morceau dans une caisse, et une seule
        self.assertEqual(st.api_others()["written"], 4)
        with mock.patch.object(autres, "running", lambda w: w == "serato dj"), self.assertRaises(UserError):
            st.api_others_send("serato")                                                           # ouvert : il remettrait ses caisses d'avant
        st.api_others_clean()
        self.wait()
        self.assertEqual((self.said("others")["n"], st.api_others()["written"]), (4, 0))
        self.assertFalse([t for t in st.lib if any("serato" in str(k).lower() for k in (tags.open_audio(t.path).tags or {}))])

    def test_tri_eclair(self):
        st = self.st
        u = [self.by[f"Titre {i}"] for i in range(5)]
        st.api_flash_say(u[0], "x")
        st.api_flash_say(u[1], "g")
        st.api_flash_say(u[2], "g", genre="Hardcore")
        st.api_flash_say(u[3], "g", rating=5)
        self.wait()
        seen = {int(k): v for k, v in st.api_flash()["seen"].items()}
        self.assertEqual({k: seen.get(k) for k in u}, {u[0]: "x", u[1]: "g", u[2]: "g", u[3]: "g", u[4]: None})
        self.assertEqual((st.by_uid[u[2]].genre, st.by_uid[u[2]].path.parent.name, st.by_uid[u[3]].rating), ("Hardcore", "Hardcore", 5))
        self.assertEqual(len(st.lib), 5)                                                            # rien n'est archivé avant la fin
        r = st.api_flash_apply([u[0]])
        self.wait()
        self.assertEqual((r["n"], len(st.lib)), (1, 4))
        self.assertTrue(list((self.d / "Bib" / ARCHIVES_DIR).rglob("Artiste 0*")))
        st.api_flash_say(u[1], "")                                                                  # annulé
        self.assertNotIn(str(u[1]), {str(k) for k in st.api_flash()["seen"]})


if __name__ == "__main__":
    unittest.main()
