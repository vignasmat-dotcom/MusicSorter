"""Version 7.5 : qui joue près de chez toi, et l'interface en trois langues."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
_HOME = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _HOME

import faux_concerts as F  # noqa: E402
from app.desktop import Desktop  # noqa: E402
from app.studio import Studio, UserError  # noqa: E402
from core import concerts as C, sync  # noqa: E402
from core.config import data_dir  # noqa: E402
from core.http import HttpClient  # noqa: E402
from core.library import Library  # noqa: E402
from outils import langues as O  # noqa: E402

NAMUR = ["Namur", "Province de Namur", "BE", "50.4669", "4.8675"]
MINE = [("Tiësto", 12), ("Dimitri Vegas & Like Mike", 6), ("Armin van Buuren", 3), ("Avicii", 9), ("Bassjackers", 2)]


class Concerts(unittest.TestCase):
    def setUp(self):
        self.srv = F.go()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        F.H.seen.clear()
        base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        for k, v in (("EVENTS", base + "/events.json"), ("TOWNS", base + "/v1/search")):
            p = mock.patch.object(C, k, v)
            p.start()
            self.addCleanup(p.stop)
        (data_dir() / "concerts.json").unlink(missing_ok=True)

    def test_villes(self):
        t = C.towns(HttpClient(), "Nam")
        self.assertEqual([x["cc"] for x in t], ["BE", "CA"])
        self.assertEqual((t[0]["region"], t[0]["lat"]), ("Province de Namur", 50.4669))
        self.assertEqual(C.towns(HttpClient(), "x"), [])
        self.assertEqual(C.towns(HttpClient(), "zzz"), [])

    def test_les_dates(self):
        a = C.Agenda(HttpClient())
        L = a.check("bonne-cle", NAMUR, 110, MINE)
        self.assertEqual([x["name"] for x in L], ["Techno Kelder", "Tiësto", "Avicii Tribute Night", "Orchestre royal", "Dimitri Vegas & Like Mike", "Stromae", "Armin van Buuren", "Bassjackers"])
        by = {x["name"]: x for x in L}
        self.assertEqual(by["Tiësto"]["mine"], [{"name": "Tiësto", "n": 12}])                 # une seule ligne : ni parking, ni VIP
        self.assertEqual(by["Avicii Tribute Night"]["mine"], [])                              # un hommage n'est pas l'artiste
        self.assertEqual((by["Tiësto"]["hour"], by["Tiësto"]["km"], by["Tiësto"]["electro"]), ("22:00", 54, True))
        self.assertGreater(by["Armin van Buuren"]["km"], 200)                                 # trop loin, mais c'est un des tiens
        self.assertTrue(by["Bassjackers"]["moved"])
        self.assertFalse(by["Stromae"]["electro"])
        self.assertTrue(by["Tiësto"]["img"].endswith("_640.jpg"))
        first = F.H.seen[0]
        self.assertEqual((first["geoPoint"], first["unit"], first["radius"], first["segmentName"]), (C.geohash(50.4669, 4.8675), "km", "110", "Music"))
        self.assertEqual({q["keyword"] for q in F.H.seen if "keyword" in q}, {n for n, _ in MINE})

    def test_memoire_et_nouveautes(self):
        a = C.Agenda(HttpClient())
        a.check("bonne-cle", NAMUR, 100, MINE)
        b = C.Agenda(HttpClient())                                                            # relancé : tout est là, sans internet
        d = b.cached(NAMUR, 100)
        self.assertTrue(all(x["vu"] for x in d["items"]))                                     # première recherche : rien n'est « nouveau »
        self.assertEqual(b.cached(NAMUR, 30)["items"], [])
        self.assertEqual(b.cached([], 100)["items"], [])
        F.E.append(F.ev(99, "Tiësto, deuxième date", 13, "Forest National", "Bruxelles", 50.81, 4.33, ["Tiësto"]))
        self.addCleanup(F.E.pop)
        b.check("bonne-cle", NAMUR, 100, MINE)
        self.assertEqual([x["id"] for x in b.cached(NAMUR, 100)["items"] if not x["vu"]], ["ev99"])
        b.seen(["ev99"])
        self.assertTrue(all(x["vu"] for x in C.Agenda(None).cached(NAMUR, 100)["items"]))
        b.db["items"][0]["day"] = (date.today() - timedelta(days=1)).isoformat()              # passé : il s'en va tout seul
        self.assertEqual(len(b.cached(NAMUR, 100)["items"]), 7)

    def test_cle_refusee_et_jamais_ecrite(self):
        with self.assertRaises(C.Refused):
            C.Agenda(HttpClient()).check("mauvaise", NAMUR, 60, MINE)
        self.assertIn("ticketmaster_key", sync.LOCAL)
        st = Studio()
        try:
            st.s.ticketmaster_key, st.s.concert_town, st.s.concert_km = "SECRET-TM", NAMUR, 60
            st.s.save()
            self.assertNotIn("SECRET-TM", json.dumps(st.settings_json()))
            self.assertNotIn("SECRET-TM", json.dumps(st.api_concerts()))
            self.assertTrue(st.api_concerts()["key"])
            ev = []
            st._emit = ev.append
            st.api_concerts_check()
            end = time.time() + 15
            while st.jobs and time.time() < end:
                time.sleep(0.03)
            said = json.dumps(ev, ensure_ascii=False, default=str)
            self.assertIn("refuse cette clé", said)
            self.assertNotIn("SECRET-TM", said)
            st.s.concert_town = []
            with self.assertRaises(UserError):
                st.api_concerts_check()
        finally:
            st.close()

    def test_geohash(self):
        self.assertEqual(C.geohash(57.64911, 10.40744, 11), "u4pruydqqvj")                    # (l'exemple de référence)
        self.assertAlmostEqual(C.km(50.85, 4.35, 48.8566, 2.3522), 264, delta=3)              # Bruxelles - Paris


NODE = """
import fs from "fs"; const [, , root, lang, own, ...say] = process.argv;
globalThis.document = { documentElement: { lang, style: { setProperty() {} } }, querySelectorAll: () => [] }; globalThis.window = {};
globalThis.fetch = async () => ({ json: async () => JSON.parse(fs.readFileSync(`${root}/app/ui/langues/${lang}.json`, "utf8")) });
const M = await import(`file://${root}/app/ui/js/langue.js`); const mine = new Set(JSON.parse(own)); M.guard((s) => mine.has(s)); M.hold({ items: [{ title: "Pochette", artist: "Voix" }] });
const D = JSON.parse(fs.readFileSync(`${root}/app/ui/langues/${lang === "fr" ? "en" : lang}.json`, "utf8"));
console.log(JSON.stringify(say[0] === "deux fois" ? [...new Set(Object.values(D))].map((t) => t.replace(/\\{\\d+\\}/g, "12")).filter((t) => M.tr(t) !== t) : say.map((s) => M.tr(s))));
"""


def said(lang: str, *phrases: str, own=()) -> list[str]:
    """Ce que l'interface affiche, sans navigateur."""
    f = Path(_HOME) / "dire.mjs"
    f.write_text(NODE, encoding="utf-8")
    r = subprocess.run(["node", str(f), str(ROOT), lang, json.dumps(list(own)), *phrases], capture_output=True, text=True, encoding="utf-8")
    assert not r.returncode, r.stderr
    return json.loads(r.stdout)


class Langues(unittest.TestCase):
    """Toute l'interface en anglais et en néerlandais."""

    def test_rien_d_oublie(self):
        for lang in O.LANGS:
            left = O.missing(lang)
            self.assertEqual(left, {}, f"À traduire ({lang}) avec outils/langues.py : {list(left)[:8]}")

    def test_les_dictionnaires(self):
        mark = re.compile(r"\{\d+\}")
        french = {"en": r"\b(les|des|une|pour|avec|dans|sur|qui|que|est|morceaux?|ton|tes|ta|jamais|aussi)\b", "nl": r"\b(les|des|une|pour|avec|dans|sur|qui|que|morceaux?|ton|tes|jamais|aussi)\b"}
        for lang in O.LANGS:
            book = O.load(lang)
            self.assertGreater(len(book), 2500)
            for fr, to in book.items():
                self.assertTrue(to.strip(), fr)
                self.assertEqual(fr, O.flat(fr))
                extra = set(mark.findall(to)) - set(mark.findall(fr))
                self.assertFalse(extra, f"{fr} → {to}")
                left = set(mark.findall(fr)) - set(mark.findall(to))                  # seule la marque du pluriel peut manquer
                self.assertFalse([x for x in left if not re.search(r"[a-zà-ÿ]" + re.escape(x), fr)], f"{fr} → {to}")
                self.assertFalse("«" in to or re.search(r" [:;?!%](?: |$)", to), f"écriture française : {to}")
                self.assertIsNone(re.search(french[lang], re.sub(r"“[^”]*”", "", to)), f"encore du français : {to}")

    def test_les_deux_formes(self):
        self.assertEqual(O.forms("{0} copie(s) abîmée(s) : {1} réparée(s)", ["{0} damaged cop[y~ies]: {1} repaired"])[0], ("{0} copie abîmée : {1} réparée", ["{0} damaged copy: {1} repaired"]))
        self.assertEqual({f for f, _ in O.forms("{0} vidéo(s), {1} lue(s)", [])}, {"{0} vidéo, {1} lue", "{0} vidéos, {1} lue", "{0} vidéo, {1} lues", "{0} vidéos, {1} lues"})

    def test_ce_qui_s_affiche(self):
        if not shutil.which("node"):
            self.skipTest("node absent")
        for lang, pairs in (("en", (
                ("Ranger", "Sort"), ("3 fichiers convertis en MP3", "3 files converted to MP3"), ("Rangement de 1 fichier", "Sorted 1 file"),
                ("Une seule source, pas très sûre.", "Only one source, not very sure."),                                          # majuscule et point ajoutés par l'interface
                ("À vérifier : style reconnu au son à 51 %, artiste inconnu, sans pochette", "To check: genre recognised by ear at 51%, unknown artist, without a cover"),
                (" : ce fichier annonce une qualité qu’il n’a pas.", ": this file claims a quality it doesn't have."),
                ("Voisine : descend un peu · même tempo", "Neighbour: eases a little · same tempo"), ("Montée 2 · 4:42 · touche 7", "Build-up 2 · 4:42 · key 7"),
                ("Fa♯ mineur", "F♯ minor"), ("126 à 128 BPM : 3 morceaux", "126 to 128 BPM: 3 tracks"), ("Il manque de la place sur ce disque : il faut 12,4 Go, il reste 3,1 Go.", "Not enough room on this drive: 12.4 GB needed, 3.1 GB left."),
                ("aujourd’hui à 14:05", "today at 14:05"), ("À vérifier/Piste 04.mp3", "À vérifier/Piste 04.mp3"), ("Une phrase inconnue sur le disque de Léa.", "Une phrase inconnue sur le disque de Léa."),
                ("6 will go dans « À vérifier »", "6 will go in “À vérifier”"), ("12 morceaux en Techno · et 1 autre du même artiste", "12 tracks as Techno · and 1 other by the same artist"),
                ("Nuit Blanche en ville", "Nuit Blanche en ville"), ("Avec Mesto", "With Mesto"), ("Comme ce morceau :", "Like this track:"),
                ("Feu", "Feu"), ("Pochette", "Pochette"), ("Voix", "Voix"))),                                                     # un titre à toi, et deux trouvés en ligne : intacts
                ("nl", (("Ranger", "Sorteren"), ("Laisser de côté", "Opzij leggen"), ("Fa♯ mineur", "F♯ mineur"), ("2005 à 2009", "2005 tot 2009"), ("5 morceaux rangés tout seuls ici", "5 morceaux rangés tout seuls ici"), ("Sauvegarde à jour : 1 fichier copié, 120 en tout", "Back-up bijgewerkt: 1 bestand gekopieerd, 120 in totaal")))):
            self.assertEqual(said(lang, *(a for a, _ in pairs), own=["Feu"]), [b for _, b in pairs])
        self.assertEqual(said("fr", "Ranger", "3 morceaux · 42 %"), ["Ranger", "3 morceaux · 42 %"])
        for lang in O.LANGS:                                                                   # une phrase déjà traduite peut repasser : « De … » n'est pas « de … »
            left = [t for t in said(lang, "deux fois") if t not in ("Mixer", "Note", "Style", "Analyse") and "Joyeux" not in t and "Chanté" not in t]
            self.assertEqual(left, [], lang)

    def test_aucun_nom_en_double(self):
        """Studio est fait de plusieurs morceaux : une méthode du même nom dans deux d'entre eux en cacherait une."""
        seen = {}
        for c in Studio.__mro__[:-1]:
            for n, v in vars(c).items():
                if callable(v) and not n.startswith("__"):
                    self.assertNotIn(n, seen, f"{n} : {c.__name__} et {seen.get(n)}")
                    seen[n] = c.__name__

    def test_rien_ne_depend_du_francais(self):
        """Ni le style ni le code ne cherchent un bouton par son nom : il change avec la langue."""
        for p in [*(ROOT / "app" / "ui" / "css").glob("*.css"), *(ROOT / "app" / "ui" / "js").rglob("*.js")]:
            self.assertIsNone(re.search(r"\[(?:aria-label|data-tip|title|placeholder|alt)[*^$~|]?=", p.read_text("utf-8")), p.name)

    def test_boites_de_windows(self):
        """pywebview refuse un filtre dont le nom contient autre chose que des lettres, des chiffres et des espaces : la boîte ne s'ouvrait pas."""
        ok = re.compile(r"^([\w ]+)\((\*(?:\.(?:\w+|\*))*(?:;\*(?:\.(?:\w+|\*))*)*)\)$")
        for kind in [*Desktop.TYPES, "inconnu"]:
            for lang in ("fr", "en", "nl"):
                d = Desktop(SimpleNamespace(s=SimpleNamespace(lang=lang)), None)
                for t in d.types(kind):
                    self.assertRegex(t, ok)
        self.assertEqual(d.types("videos")[1], "Alle bestanden (*.*)")

    def test_page_et_tableau(self):
        from urllib.request import Request, urlopen
        from app.server import serve
        st = Studio()
        srv = serve(st, 0)
        get = lambda path: urlopen(Request(f"http://127.0.0.1:{srv.port}{path}", headers={"X-Token": srv.token}), timeout=10)      # noqa: E731
        try:
            tags = {}
            for lang, seen in (("fr", "fr"), ("nl", "nl"), ("en", "en"), ("xx", "fr")):
                st.s.lang = lang
                r = get("/")
                page = r.read().decode()
                self.assertIn(f'<html lang="{seen}"', page)
                tags.setdefault(seen, r.headers["ETag"])
            self.assertEqual(len(set(tags.values())), 3)                                       # le navigateur ne ressert pas l'ancienne page
            st.s.lang = "nl"
            self.assertIn("<title>Draaitafels - MusicSorter</title>", get("/?vue=platines").read().decode())
            self.assertEqual(json.loads(get("/langues/nl.json").read())["Ranger"], "Sorteren")
        finally:
            srv.shutdown()
            srv.server_close()
            st.close()
        self.assertIn("lang", sync.LOCAL)                                                      # chaque PC garde la sienne
        root = Path(tempfile.mkdtemp())
        lib = Library(root)
        lib.export_csv(root / "t.csv", "en")
        self.assertTrue((root / "t.csv").read_text("utf-8-sig").startswith("File;Title;Artist;"))
        lib.export_csv(root / "t.csv")
        self.assertTrue((root / "t.csv").read_text("utf-8-sig").startswith("Fichier;Titre;Artiste;"))

    def test_nouveautes(self):
        d = json.loads((ROOT / "app" / "nouveautes.json").read_text("utf-8"))
        n = next(iter(d.values()))
        for lang in O.LANGS:
            self.assertTrue(n[lang]["titre"])
            self.assertEqual([len(p) for p in n[lang]["points"]], [2] * len(n["points"]))


if __name__ == "__main__":
    unittest.main()
