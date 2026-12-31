"""Version 7.2 : écoutes, année, ampoules, remixes, playlists importées, archives, sauvegarde."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_HOME = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _HOME

from app.studio import Studio, UserError  # noqa: E402
from core import ampoules as A, annee, ecoutes, history, listes, remixes, sauvegarde as V  # noqa: E402
from core.config import ARCHIVES_DIR, META_DIR, Settings, data_dir  # noqa: E402
from core.library import Library, archive  # noqa: E402
from core.model import Track  # noqa: E402
from core.online import Match  # noqa: E402

CUES = [{"kind": "grid", "name": "", "pos": 0.5, "bpm": 150.0, "beat": 1}, {"kind": "intro", "pos": 0.5}, {"kind": "build", "pos": 6.9}, {"kind": "drop", "pos": 10.1}, {"kind": "break", "pos": 16.5}]


class Lampe(threading.Thread):
    """Une fausse ampoule, sur une adresse à elle."""

    def __init__(self, ip: str, mac: str, module: str = "ESP01_SHRGB1C_31", key: str = ""):
        super().__init__(daemon=True)
        self.mac, self.module, self.key = mac, module, bytes.fromhex(key)
        self.state = {"mac": mac, "rssi": -50, "state": True, "sceneId": 0, "temp": 2700, "dimming": 62}
        self.got: list = []
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind((ip, A.PORT))
        self.start()

    def run(self) -> None:
        while True:
            try:
                raw, who = self.s.recvfrom(4096)
            except OSError:
                return
            m = json.loads(raw)
            meth, p = m["method"], m.get("params") or {}
            r = {"method": meth, "env": "pro", "result": {"success": True}}
            if meth == "getPilot":
                r["result"] = dict(self.state)
            elif meth == "getSystemConfig":
                r["result"] = {"mac": self.mac, "moduleName": self.module}
            elif meth == "setPilot":
                if self.key and m.get("hmac") != A.sign({"method": meth, "params": {k: v for k, v in p.items() if k != "sigTs"}}, self.key, p.get("sigTs", 0))["hmac"]:
                    r = {"method": meth, "error": {"code": -32602, "message": "Invalid params"}}
                else:
                    self.got.append((time.monotonic(), p))
                    if "temp" in p or "r" in p:
                        self.state = {k: v for k, v in self.state.items() if k not in ("r", "g", "b", "temp")}
                    self.state.update(p)
            self.s.sendto(json.dumps(r).encode(), who)


class Ampoules(unittest.TestCase):
    def setUp(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        self.p = mock.patch.object(A, "PORT", s.getsockname()[1])
        s.close()
        self.p.start()
        self.lamps = []

    def tearDown(self):
        for x in self.lamps:
            x.s.close()
        self.p.stop()

    def add(self, *a, **k):
        x = Lampe(*a, **k)
        self.lamps.append(x)
        return x

    def test_trouve_sans_les_prises(self):
        self.add("127.0.0.11", "aa01")
        self.add("127.0.0.12", "aa02", "ESP01_SHTW1C_31")
        self.add("127.0.0.13", "aa03", "ESP10_SOCKET_06")
        got = A.find(wait=0.9, known=["127.0.0.11", "127.0.0.12", "127.0.0.13"])
        self.assertEqual([(x.mac, x.color, x.white) for x in got], [("aa01", True, True), ("aa02", False, True)])

    def test_temps_et_passages(self):
        s = A.Score.of_track(30, CUES)
        p = s.at(12)
        self.assertAlmostEqual(p.beat(0.5), 0)
        self.assertAlmostEqual(p.time_of(24), 0.5 + 24 * 0.4)
        self.assertEqual([s.passage(p, x)[0] for x in (0.2, 3, 7, 10.1, 15, 17)], ["intro", "intro", "build", "drop", "drop", "break"])
        s2 = A.Score.of_track(30, [{**CUES[0], "beat": 3}])                # la grille commence sur le troisième temps
        self.assertAlmostEqual(s2.at(1).beat(0.5), 2)
        self.assertEqual(A.Score.of_track(30, []).at(3).period, 0)

    def test_mix_change_de_morceau_au_milieu(self):
        plan = {"clips": [{"start": 0, "end": 40, "t0": 0.0, "barLen": 2.0, "map": [[0, 10], [40, 50]], "cues": [{"pos": 5, "kind": "drop"}]},
                          {"start": 30, "end": 80, "t0": 1.0, "barLen": 1.6, "map": [[30, 1], [40, 9], [80, 49]], "cues": [{"pos": 45, "kind": "break"}]}],
                "transitions": [{"swap": 35}]}
        s = A.Score.of_mix(plan)
        self.assertAlmostEqual(s.at(10).beat(10), 40)
        self.assertAlmostEqual(s.at(36).beat(36), (5.8 - 1) / 0.4)
        self.assertAlmostEqual(s.at(36).time_of(12), 36.0)

    def test_jamais_plus_de_trois_changements_par_seconde(self):
        x = self.add("127.0.0.14", "aa04")
        L = A.Lamp("aa04", "127.0.0.14")
        for bpm in (128, 175, 230):
            x.got.clear()
            show = A.Show([L], mode="fort").start()
            show.follow(A.Score.of_track(60, [{**CUES[0], "bpm": float(bpm), "pos": 0}, {"kind": "drop", "pos": 0.0}]), 2.0, True, ["#ff2e7a"])
            time.sleep(2.2)
            show.stop()
            ts = [t for t, p in x.got if "r" in p]
            self.assertGreater(len(ts), 3, bpm)
            self.assertGreater(min(b - a for a, b in zip(ts, ts[1:])), 0.25, bpm)
            self.assertLessEqual(len(ts), 8, bpm)

    def test_sur_les_temps_puis_comme_avant(self):
        x = self.add("127.0.0.15", "aa05")
        show = A.Show([A.Lamp("aa05", "127.0.0.15")]).start()
        t0 = time.monotonic()
        show.follow(A.Score.of_track(60, CUES), 10.0, True, ["#1f93ff"])
        time.sleep(2.0)
        show.stop()
        time.sleep(0.2)
        beats = [(10.0 + t - t0 - 0.5) / 0.4 for t, p in x.got if "r" in p][1:]
        self.assertTrue(beats and all(abs(b - round(b)) < 0.1 for b in beats), beats)
        self.assertEqual({k: x.state.get(k) for k in ("temp", "dimming", "state")}, {"temp": 2700, "dimming": 62, "state": True})
        self.assertNotIn("r", x.state)

    def test_cle_locale(self):
        key = "00112233445566778899aabbccddeeff"
        self.add("127.0.0.16", "aa06", key=key)
        L = A.Lamp("aa06", "127.0.0.16")
        self.assertFalse(A.blink(L))
        self.assertTrue(L.locked)
        self.assertTrue(A.blink(L, key))
        self.assertFalse(L.locked)
        f = Path(tempfile.mkdtemp()) / "home.json"
        f.write_text(json.dumps({"homes": [{"name": "Maison", "integration": {"udp_signing_key": key.upper()}}]}))
        self.assertEqual(A.read_key(f), key)
        f.write_text('{"rien": 1}')
        self.assertEqual(A.read_key(f), "")

    def test_remettre_l_etat(self):
        self.assertEqual(A.back({"state": False, "r": 3}), {"state": False})
        self.assertEqual(A.back({"state": True, "sceneId": 12, "speed": 90, "dimming": 40}), {"sceneId": 12, "speed": 90, "dimming": 40})
        self.assertEqual(A.back({"state": True, "r": 0, "g": 9, "b": 255, "dimming": 5}), {"r": 0, "g": 9, "b": 255, "dimming": 10})

    def test_couleurs(self):
        self.assertEqual(A.rgb(0), (255, 0, 0))
        self.assertEqual(len(A.palette("style", ["#808080"])), 4)
        self.assertEqual([round(h) for h in A.palette("pochette", ["#ff0000", "#0000ff", "#777777"])], [0, 240])
        dims = [A.scene("build", k, k / 32, 0, [0, 90], "rythme")[1] for k in range(33)]
        self.assertEqual(dims, sorted(dims))
        self.assertLess(A.scene("break", 4, 0.5, 0, [0], "fort")[1], 0.5)
        self.assertEqual(A.command(A.Lamp("a", "b", color=False, white=False), (255, 0, 0), 0.01, 1), {"dimming": 10})


class Ecoutes(unittest.TestCase):
    def test_compte_et_retient(self):
        p = ecoutes.Plays(Path(tempfile.mkdtemp()) / "e.json")
        jan = datetime(2026, 1, 5, 20).timestamp()
        p.note("Showtek", "FTS (Original Mix)", 31, True, jan)
        p.note("Showtek", "FTS (Original Mix)", 200)
        p.note("Showtek", "FTS (Extended Mix)", 5)
        self.assertEqual(p.of("showtek", "FTS (original mix)")[0], 1)
        self.assertEqual(p.of("Showtek", "FTS (Extended Mix)")[0], 0)
        self.assertEqual(sum(p.in_year(2026).values()), 1)
        self.assertEqual(p.in_year(2025), {})
        p.save()
        q = ecoutes.Plays(p.path)
        self.assertEqual(q.of("Showtek", "FTS (Original Mix)"), (1, round(jan)))
        self.assertEqual(q.days["2026-01-05"], 31)
        q.seen("X", "Y")
        self.assertEqual(q.of("X", "Y")[0], 0)
        self.assertGreater(q.of("X", "Y")[1], jan)


def tr(uid, artist, title, genre="Hardstyle", bpm=150.0, **k):
    t = Track(path=Path(f"/m/{uid}.mp3"), artist=artist, title=title, genre=genre, bpm=bpm, duration=k.pop("duration", 240.0))
    for a, b in k.items():
        setattr(t, a, b)
    t.uid = uid
    return t


class Annee(unittest.TestCase):
    def test_bilan(self):
        ts = [tr(i, "Showtek" if i < 6 else f"DJ {i}", f"Titre {i}", "Hardstyle" if i < 9 else "Techno", 150 if i < 9 else 130, energy=7, mood="Agressif", key="Am", year="2004" if i == 3 else "2026") for i in range(1, 13)]
        arr = {t.uid: datetime(2026 if t.uid > 2 else 2025, 5, 3) for t in ts}
        p = ecoutes.Plays(Path(tempfile.mkdtemp()) / "e.json")
        for _ in range(3):
            p.note("DJ 7", "Titre 7", 60, True, datetime(2026, 6, 1, 12).timestamp())
        r = annee.recap(ts, 2026, arr, p)
        self.assertEqual((r["n"], r["whole"], r["months"][4]), (10, False, 10))
        self.assertEqual(r["styles"][0]["name"], "Hardstyle")
        self.assertEqual((r["artists"][0]["name"], r["artists"][0]["n"]), ("Showtek", 3))
        self.assertEqual((r["fav"], r["favPlays"], r["old"], r["bpm"]), (7, 3, 3, 150))
        self.assertEqual(r["newArtists"], 7)
        self.assertTrue(r["persona"]["name"])
        self.assertTrue(annee.recap(ts, 2025, arr, p)["whole"])                # deux morceaux : le portrait de toute la bibliothèque
        self.assertEqual(annee.recap([], 2026, {}, p)["n"], 0)

    def test_date_d_arrivee(self):
        t = tr(1, "A", "B")
        t._added, t._rel = "2026-12-28 10:00", "a.mp3"
        got = annee.arrivals([t], [{"path": "a.mp3", "source_path": "C:/dl/a.mp3"}], {"C:/dl/a.mp3": datetime(2026, 3, 2).timestamp()})
        self.assertEqual(got[1].month, 3)
        self.assertEqual(annee.arrivals([t], [{"path": "a.mp3", "source_path": "C:/dl/a.mp3"}], {"C:/dl/a.mp3": 0})[1].month, 12)


class FakeDeezer:
    BASE = "https://api.deezer.com"

    def __init__(self, items):
        self.items = items
        self.http = NS(get_json=lambda url, params=None, **k: {"data": self.items} if self.items is not None else None, offline=False)

    def _from_item(self, it, sc):
        return Match("Deezer", title=it["t"], artist=it["a"], duration=it.get("d", 300), preview="x", thumb="y", link="z")


class Remixes(unittest.TestCase):
    def test_versions_d_un_titre(self):
        items = [{"a": "Benny Benassi", "t": x} for x in ("Satisfaction", "Satisfaction (Isak Extended Mix)", "Satisfaction (RL Grime Remix)", "Satisfaction (RL Grime Remix)", "Satisfaction (Karaoke Version)")]
        items += [{"a": "Hardwell", "t": "Satisfaction (Hardwell & Maddix Remix)"}, {"a": "Hardwell", "t": "Satisfaction (Benny Benassi) (Hardwell Bootleg)"}, {"a": "The Rolling Stones", "t": "Satisfaction"}, {"a": "Benny Benassi", "t": "Hit My Heart"}]
        t = tr(1, "Benny Benassi", "Satisfaction (RL Grime Remix)", duration=300)
        r = remixes.search(t, FakeDeezer(items), None, [t])
        got = {x["title"] for x in r}
        self.assertEqual(got, {"Satisfaction", "Satisfaction (Isak Extended Mix)", "Satisfaction (RL Grime Remix)", "Satisfaction (Benny Benassi) (Hardwell Bootleg)"})
        self.assertEqual([x["uid"] for x in r if x["title"] == "Satisfaction (RL Grime Remix)"], [1])
        self.assertEqual([x["uid"] for x in r if x["title"] == "Satisfaction"], [0])
        with self.assertRaises(ConnectionError):
            remixes.search(t, FakeDeezer(None), None, [])

    def test_meme_version_autre_longueur(self):
        t = tr(1, "Showtek", "FTS (Radio Edit)", duration=180)
        self.assertEqual(remixes.mine_of("FTS", 330, [t]), (0, 1))
        self.assertEqual(remixes.mine_of("FTS", 184, [t]), (1, 0))


class Listes(unittest.TestCase):
    def test_lire(self):
        L, name = listes.read_text("Set Defqon\n1. Showtek - FTS (Original Mix) [Q-dance]\n[12:30] Zatox – No Way Back 4:12\nID - ID\nw/ D-Block & S-te-Fan - Angels & Demons\n\n")
        self.assertEqual(name, "Set Defqon")
        self.assertEqual([(x["a"], x["t"], x["d"]) for x in L], [("Showtek", "FTS (Original Mix)", 0), ("Zatox", "No Way Back", 252), ("D-Block & S-te-Fan", "Angels & Demons", 0)])
        L, _ = listes.read_text('Track Name,Artist Name(s),Duration (ms)\n"Levels, Pt. 2","Avicii;Etta James",203000\n')
        self.assertEqual(L, [{"a": "Avicii, Etta James", "t": "Levels, Pt. 2", "d": 203}])
        f = Path(tempfile.mkdtemp()) / "ma liste.txt"
        f.write_bytes("#\tTrack Title\tArtist\tTime\r\n1\tFTS\tShowtek\t05:32\r\n".encode("utf-16"))
        self.assertEqual(listes.read_file(f), ([{"a": "Showtek", "t": "FTS", "d": 332}], "ma liste"))
        f.write_text("rien du tout", encoding="utf-8")
        with self.assertRaises(listes.CannotRead):
            listes.read_file(f)

    def test_liens(self):
        self.assertEqual(listes.deezer_id("https://www.deezer.com/fr/playlist/1234?utm=x"), ("playlist", "1234"))
        self.assertEqual(listes.deezer_id("https://deezer.com/album/99"), ("album", "99"))
        self.assertIsNone(listes.deezer_id("https://open.spotify.com/playlist/abc"))
        self.assertIn("Spotify", listes.why_not("https://open.spotify.com/playlist/abc"))

    def test_comparer(self):
        mine = [tr(1, "Showtek", "FTS (Extended Mix)"), tr(2, "Headhunterz", "Dragonborn (Atmozfears Remix)"), tr(3, "Dimitri Vegas, MOGUAI & Like Mike", "Mammoth (Original Mix)")]
        L = [{"a": "Showtek", "t": "FTS"}, {"a": "Headhunterz", "t": "Dragonborn"}, {"a": "Dimitri Vegas & Like Mike", "t": "Mammoth"}, {"a": "Moguai", "t": "Mammoth - Original Mix"}, {"a": "Darude", "t": "Sandstorm"}, {"a": "Showtek", "t": "FTS (Live at Defqon)"}]
        self.assertEqual([x["st"] for x in listes.compare(L, mine)], ["ok", "autre", "ok", "ok", "non", "autre"])

    def test_deezer_page_par_page(self):
        class D(FakeDeezer):
            def __init__(self):
                self.http = NS(get_json_status=lambda url, **k: (200, {"title": "Ma liste", "nb_tracks": 130}), get_json=self.page)

            def page(self, url, params=None, use_cache=True):
                i = params["index"]
                return {"data": [{"a": f"A{k}", "t": f"T{k}"} for k in range(i, min(130, i + 100))], "next": "x" if i + 100 < 130 else None}
        L, name = listes.from_deezer("playlist", "1", D())
        self.assertEqual((len(L), name, L[129]["t"]), (130, "Ma liste", "T129"))

    def test_memoire(self):
        a = listes.put({"name": "Un", "items": [{"a": "x", "t": "y", "d": 0}]})
        listes.put({**a, "name": "Deux"})
        self.assertEqual([x["name"] for x in listes.load_all()], ["Deux"])
        listes.delete(a["id"])
        self.assertEqual(listes.load_all(), [])


class Sauvegarde(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.root, self.disk = self.d / "Ma musique", self.d / "Disque"
        self.root.mkdir()
        self.disk.mkdir()
        for i in range(6):
            self.put(f"Hardstyle/Artiste {i} - Titre {i}.mp3", bytes([i]) * (4000 + i))
        self.base = V.home(self.disk)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def put(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def copies(self):
        return {p.relative_to(self.base / V.MUSIC).as_posix(): p.read_bytes() for p in (self.base / V.MUSIC).rglob("*") if p.is_file()}

    def mine(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file() and META_DIR not in p.parts}

    def test_seulement_ce_qui_change(self):
        r = V.run(self.root, self.base)
        self.assertEqual((r["copied"], r["n"]), (6, 6))
        self.assertEqual(self.copies(), self.mine())
        self.assertEqual(V.run(self.root, self.base)["copied"], 0)
        p = self.put("Hardstyle/Artiste 1 - Titre 1.mp3", b"nouvelles infos" * 300)
        os.utime(p, (time.time() + 60, time.time() + 60))
        (self.root / "Trance").mkdir()
        os.rename(self.root / "Hardstyle/Artiste 2 - Titre 2.mp3", self.root / "Trance/Artiste 2 - Titre 2.mp3")
        os.remove(self.root / "Hardstyle/Artiste 3 - Titre 3.mp3")
        r = V.run(self.root, self.base)
        self.assertEqual((r["copied"], r["moved"], r["aside"]), (1, 1, 1))
        self.assertEqual(self.copies(), self.mine())
        old = [p for p in (self.base / V.OLD).rglob("*.mp3")]
        self.assertEqual(sorted(p.name for p in old), ["Artiste 1 - Titre 1.mp3", "Artiste 3 - Titre 3.mp3"])      # l'ancienne version et l'effacé restent 30 jours

    def test_disparition_en_masse_pas_suivie(self):
        for i in range(60):
            self.put(f"T/{i}.mp3", os.urandom(50))
        V.run(self.root, self.base)
        for i in range(50):
            os.remove(self.root / f"T/{i}.mp3")
        r = V.run(self.root, self.base)
        self.assertEqual((r["held"], r["aside"]), (50, 0))
        self.assertEqual(len(self.copies()), 66)
        self.assertEqual(len(V.missing(self.root, self.base)), 50)
        self.assertEqual(V.restore(self.root, self.base)["n"], 50)
        self.assertEqual(self.copies(), self.mine())

    def test_copie_abimee_reparee(self):
        V.run(self.root, self.base)
        p = self.base / V.MUSIC / "Hardstyle/Artiste 4 - Titre 4.mp3"
        st = p.stat()
        p.write_bytes(b"x" * st.st_size)
        r = V.check(self.root, self.base)
        self.assertEqual((r["n"], r["bad"], r["fixed"]), (6, 1, 1))
        self.assertEqual(self.copies(), self.mine())

    def test_restaurer_ne_remplace_rien(self):
        V.run(self.root, self.base)
        self.put("Hardstyle/Artiste 0 - Titre 0.mp3", b"ma version")
        os.remove(self.root / "Hardstyle/Artiste 5 - Titre 5.mp3")
        self.assertEqual(V.restore(self.root, self.base)["n"], 1)
        self.assertEqual((self.root / "Hardstyle/Artiste 0 - Titre 0.mp3").read_bytes(), b"ma version")

    def test_disque_plein_et_copie_fausse(self):
        with mock.patch.object(V.files, "free", return_value=1000), self.assertRaises(V.CannotSave):
            V.run(self.root, self.base)
        real = V.digest
        with mock.patch.object(V, "digest", side_effect=lambda p, *a: "faux" if "Titre 2" in str(p) or ".ms-" in str(p) and Path(p).stat().st_size == 4002 else real(p, *a)):
            r = V.run(self.root, self.base)
        self.assertEqual((r["copied"], len(r["wrong"])), (5, 1))
        self.assertFalse([p for p in (self.base / V.MUSIC).rglob(".ms-*")])                    # pas de morceau de fichier oublié
        self.assertEqual(V.run(self.root, self.base)["copied"], 1)

    def test_arret_puis_reprise(self):
        n = [0]

        def stop():
            n[0] += 1
            return n[0] > 12
        with self.assertRaises(V.Stopped):
            V.run(self.root, self.base, stop=stop)
        r = V.run(self.root, self.base)
        self.assertGreater(r["copied"], 0)
        self.assertEqual(self.copies(), self.mine())

    def test_anciennes_versions_effacees_apres_trente_jours(self):
        V.run(self.root, self.base)
        for d in ("2020-01-02", time.strftime("%Y-%m-%d")):
            (self.base / V.OLD / d).mkdir(parents=True)
        (self.base / V.OLD / "Photos").mkdir()
        V.purge(self.base)
        self.assertEqual(sorted(os.listdir(self.base / V.OLD)), sorted([time.strftime("%Y-%m-%d"), "Photos"]))

    def test_dedans_refuse_et_pas_de_cles(self):
        with self.assertRaises(V.CannotSave):
            V.run(self.root, V.home(self.root))
        s = Settings.load()
        s.lastfm_key, s.spotify_secret, s.wiz_key = "SECRET1", "SECRET2", "SECRET3"
        s.save()
        V.run(self.root, self.base)
        txt = (self.base / V.PREFS / "settings.json").read_text(encoding="utf-8")
        self.assertNotIn("SECRET", txt)
        self.assertIn('"accent"', txt)

    def test_disque_qui_change_de_lettre(self):
        V.run(self.root, self.base)
        mid = V.read_mark(self.base)["id"]
        self.assertEqual(V.locate(str(self.disk), mid), self.base)
        self.assertIsNone(V.locate(str(self.d / "absent"), mid))
        with mock.patch.object(V.files, "reach", side_effect=lambda p, *a: str(p) == "F:/Copie"), mock.patch.object(V.files, "drives", return_value={"C", "E", "F"}), \
                mock.patch.object(V.os.path, "splitdrive", return_value=("E:", "/Copie")), mock.patch.object(V, "read_mark", return_value={"id": mid}):
            self.assertEqual(V.locate("E:/Copie", mid), V.home("F:/Copie"))


class Application(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Path(tempfile.mkdtemp())
        (cls.d / "Dl").mkdir()
        r = np.random.default_rng(1)
        for i in range(5):
            sf.write(cls.d / "Dl" / f"Artiste {i} - Titre {i}.flac", (r.normal(size=44100 * 6) * 0.1).astype(np.float32), 44100)
        s = Settings.load()
        s.source_dir, s.dest_dir, s.online_lookup, s.fetch_covers, s.find_voice, s.style_by_ear = str(cls.d / "Dl"), str(cls.d / "Bib"), False, False, False, False
        s.save()
        cls.st = Studio()
        cls.ev = []
        cls.st._emit = cls.ev.append
        cls.st.api_analyze()
        cls.wait()
        cls.st.api_apply()
        cls.wait()

    @classmethod
    def tearDownClass(cls):
        cls.st.close()
        shutil.rmtree(cls.d, ignore_errors=True)

    @classmethod
    def wait(cls, sec=60):
        end = time.time() + sec
        while cls.st.jobs and time.time() < end:
            time.sleep(0.03)

    def test_1_ecoutes_et_annee(self):
        st = self.st
        t = st.lib[0]
        st.api_play_note([[t.uid, 45, True], [999999, 3, True]])
        self.assertEqual(st.tj(t)["pl"], 1)
        self.assertGreater(st.tj(t)["lp"], time.time() - 60)
        st.api_play_seen([st.lib[1].uid])
        self.assertNotIn("pl", st.tj(st.lib[1]))
        self.assertIn("lp", st.tj(st.lib[1]))
        t.rb = {"PlayCount": "4", "LastPlayed": "2025-02-03"}
        self.assertEqual(st.plays_of(t)[0], 4)
        t.rb = {}
        y = st.api_year()
        self.assertEqual(y["n"], 5)
        self.assertEqual(y["fav"], t.uid)

    def test_2_archives(self):
        st = self.st
        u = st.lib[2]
        name = u.path.name
        self.assertEqual(st.api_archive([u.uid])["n"], 1)
        self.assertEqual(len(st.lib), 4)
        self.assertTrue(list((self.d / "Bib" / ARCHIVES_DIR).rglob(name)))
        self.assertEqual(len(Library(self.d / "Bib").existing_for_duplicates()), 4)
        e = next(x for x in st.api_history()["items"] if x["kind"] == "archiver")
        self.assertTrue(e["undoable"])
        st.api_undo(e["id"])
        self.wait()
        self.assertEqual(len(st.lib), 5)

    def test_3_playlist(self):
        st = self.st
        r = st.api_list_import(text="Ma liste\nArtiste 1 - Titre 1\nArtiste 9 - Titre 9")
        self.assertEqual((r["name"], [x["st"] for x in r["items"]]), ("Ma liste", ["ok", "non"]))
        self.assertEqual((st.api_lists()["items"][0]["have"], st.api_lists()["items"][0]["n"]), (1, 2))
        for bad in ("", "https://open.spotify.com/playlist/x", "bonjour"):
            with self.assertRaises(UserError):
                st.api_list_import(text=bad)
        st.api_list_edit(r["id"], "Autre nom")
        self.assertEqual(st.api_list(r["id"])["name"], "Autre nom")
        st.api_list_delete(r["id"])
        with self.assertRaises(UserError):
            st.api_list(r["id"])

    def test_4_sauvegarde(self):
        st, disk = self.st, self.d / "Cle"
        disk.mkdir()
        with self.assertRaises(UserError):
            st.api_backup_run()
        with self.assertRaises(UserError):
            st.api_backup_choose(str(self.d / "Bib"))
        r = st.api_backup_choose(str(disk))
        self.assertTrue(r["here"] and r["same"] and not r["last"])
        st.api_backup_run()
        self.wait()
        b = st.api_backup()
        self.assertGreaterEqual(b["n"], 5)
        self.assertGreater(b["last"], time.time() - 60)
        self.assertTrue(st.s.backup_id)
        self.assertFalse(st._backup_due())                                 # déjà faite aujourd'hui
        gone = st.lib[0].path
        os.remove(gone)
        self.assertEqual(st.api_backup_missing()["n"], 1)
        Library(self.d / "Bib").prune()
        st.load_library()
        self.assertEqual(len(st.lib), 4)
        st.api_backup_restore()
        self.wait()
        self.assertTrue(gone.exists())
        self.assertEqual(len(st.lib), 5)
        os.rename(disk, self.d / "Partie")
        b = st.api_backup()
        self.assertFalse(b["here"])
        self.assertGreaterEqual(b["n"], 5)                                 # on se souvient de la dernière
        with self.assertRaises(UserError):
            st.api_backup_run()

    def test_5_sauvegarde_laisse_la_place(self):
        st, seen = self.st, []

        def slow(job):
            while not job.stop.is_set():
                time.sleep(0.01)
            seen.append("arrêtée")
        st.start("sauvegarde", "Sauvegarde", slow)
        st.start("ranger", "Rangement", lambda job: seen.append("rangement"))
        self.wait()
        self.assertEqual(seen, ["arrêtée", "rangement"])
        self.assertTrue(st._backup_again)

    def test_6_images(self):
        box = data_dir() / "depot"
        box.mkdir(exist_ok=True)
        (box / "1-a.png").write_bytes(b"png")
        with mock.patch("app.soiree.pictures", return_value=self.d):
            r = self.st.api_images_keep([str(box / "1-a.png"), "/etc/hostname"], "MusicSorter 2026", ["01 - Couverture.png", "x.png"])
        self.assertEqual([Path(f).name for f in r["files"]], ["01 - Couverture.png"])
        self.assertFalse((box / "1-a.png").exists())

    def test_7_ampoules(self):
        st = self.st
        self.assertEqual(st.api_lamps_follow(uid=st.lib[0].uid, pos=1, playing=True), {"live": False})
        with self.assertRaises(UserError):
            st.api_lamps_live(True)
        st._lamps["lamps"] = [A.Lamp("aa", "127.0.0.99", name="Salon")]
        with mock.patch.object(A, "before", return_value=None), self.assertRaises(UserError):
            st.api_lamps_live(True)
        r = st.api_lamps_set({"mode": "fort", "pal": "feu", "power": 0.4, "delay": 9, "mac": "aa", "name": "Bureau"})
        self.assertEqual((r["mode"], r["pal"], r["power"], r["delay"], r["lamps"][0]["name"]), ("fort", "feu", 0.4, 1.0, "Bureau"))
        self.assertEqual(A.load()["lamps"][0].name, "Bureau")
        self.assertNotIn("wiz", json.dumps(st.settings_json()["wiz_key"]))
        st.api_lamps_set({"forget": "aa"})
        self.assertEqual(st.lamps_json()["lamps"], [])

    def test_8_historique_note_la_sauvegarde(self):
        self.assertTrue(any(e["kind"] == "sauvegarder" for e in history.entries()))


class Rangement(unittest.TestCase):
    def test_archive_deux_fois_le_meme_nom(self):
        d = Path(tempfile.mkdtemp())
        lib = Library(d)
        for k in range(2):
            p = d / "T" / "a.mp3"
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(hashlib.sha1(bytes([k])).digest())
            lib.upsert(Track(path=p, title="a", artist="b"), p)
            self.assertEqual(archive(d, ["T/a.mp3"], lambda *_: None), 1)
        self.assertEqual(sorted(x.name for x in (d / ARCHIVES_DIR / "T").iterdir()), ["a (2).mp3", "a.mp3"])


if __name__ == "__main__":
    unittest.main()
