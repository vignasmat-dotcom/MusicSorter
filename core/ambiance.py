"""L'ambiance d'un morceau : joyeux, sombre, agressif ou planant.

1. L'oreille (oreille.py) dit à quels styles le son ressemble, et chaque style a son ambiance habituelle
   (_HEARD et _OWN : quatre chiffres de 0 à X = 10, dans l'ordre joyeux, sombre, agressif, planant).
2. La tonalité (majeure ou mineure), l'énergie, le tempo et le volume font pencher la balance.
3. Des exemples corrigent le tir : 40 morceaux fournis avec le logiciel, puis les ambiances que TU choisis.
   Un morceau qui sonne comme un exemple penche vers la même ambiance.

C'est une estimation : l'ambiance choisie à la main passe toujours devant."""
from __future__ import annotations

import itertools
import re
from pathlib import Path

import numpy as np

from . import keys, marks, oreille

MOODS = ("Joyeux", "Sombre", "Agressif", "Planant")
FILE = Path(__file__).with_name("ambiance.npz")

_FAMILY = {"Blues": "3513", "Brass & Military": "6120", "Children's": "9001", "Classical": "2406", "Electronic": "4342",
           "Folk, World, & Country": "5204", "Funk / Soul": "8103", "Hip Hop": "3541", "Jazz": "5105", "Latin": "9012",
           "Non-Music": "0000", "Pop": "7203", "Reggae": "7114", "Rock": "3451", "Stage & Screen": "3415"}
_HEARD = """
Electronic: Abstract 1415, Acid 2561, Acid House 4351, Acid Jazz 6104, Ambient 120X, Bassline 5260, Beatdown 2541, Berlin-School 1308, Big Beat 5260,
  Bleep 3432, Breakbeat 4351, Breakcore 05X0, Breaks 3452, Broken Beat 5214, Chillwave 4208, Chiptune 8131, Dance-pop 9111, Dark Ambient 0X15, Darkwave
  0923, Deep House 4305, Deep Techno 1624, Disco X001, Disco Polo X010, Donk 7070, Downtempo 2308, Drone 0607, Drum n Bass 2472, Dub 3306, Dub Techno
  1507, Dubstep 1591, Dungeon Synth 0805, EBM 1860, Electro 3441, Electro House 5260, Electroclash 4440, Euro House 9020, Euro-Disco 9011, Eurobeat
  9030, Eurodance 9130, Experimental 1424, Freestyle 7221, Future Jazz 4205, Gabber 04X0, Garage House 8112, Ghetto 4350, Ghetto House 5240, Glitch
  1424, Goa Trance 2455, Grime 1660, Halftime 1642, Hands Up 9050, Happy Hardcore 9070, Hard House 4270, Hard Techno 0590, Hard Trance 4272, Hardcore
  15X0, Hardstyle 3390, Hi NRG 9030, Hip Hop 3432, Hip-House 8130, House 7221, IDM 1425, Illbient 0714, Industrial 0880, Italo House 9011, Italo-Disco
  8211, Italodance 9030, Jazzdance 7103, Juke 4350, Jumpstyle 5180, Jungle 3472, Latin 9011, Leftfield 2424, Makina 6080, Minimal 2522, Minimal Techno
  1622, Modern Classical 1408, Musique Concrète 0514, Neofolk 1705, New Age 310X, New Beat 2631, New Wave 4522, Noise 0690, Nu-Disco 8112, Power
  Electronics 08X0, Progressive Breaks 3335, Progressive House 5215, Progressive Trance 4227, Psy-Trance 2464, Rhythmic Noise 0790, Schranz 0590, Sound
  Collage 1414, Speed Garage 5250, Speedcore 04X0, Synth-pop 6313, Synthwave 3524, Tech House 5331, Tech Trance 2463, Techno 1651, Trance 4237, Tribal
  3442, Tribal House 5341, Trip Hop 0706, Tropical House 9005, UK Garage 6232, Vaporwave 3308
Hip Hop: Bass Music 2571, Boom Bap 4422, Bounce 6240, Cloud Rap 1607, Conscious 3413, Crunk 3470, Electro 4341, G-Funk 6322, Gangsta 1660, Grime 1660,
  Hardcore Hip-Hop 0680, Horrorcore 0980, Instrumental 3415, Jazzy Hip-Hop 5205, Miami Bass 6140, Pop Rap 8121, Ragga HipHop 6131, RnB/Swing 6203, Screw
  0815, Thug Rap 1660, Trap 1661, Trip Hop 0706
Pop: Ballad 2606, Bollywood 8112, Bubblegum X010, City Pop 8104, Europop 9011, Indie Pop 6304, J-pop 8112, K-pop 8121, Light Music 6105, Novelty 9010,
  Parody 8010, Schlager 9001, Vocal 5304
Rock: AOR 6222, Acoustic 5305, Alternative Rock 3451, Arena Rock 5251, Atmospheric Black Metal 0974, Black Metal 07X0, Brit Pop 6321, Classic Rock
  5241, Coldwave 0922, Crust 06X0, Death Metal 05X0, Deathcore 05X0, Deathrock 0851, Depressive Black Metal 0X73, Doo Wop 8103, Doom Metal 0962, Dream
  Pop 3409, Emo 2651, Ethereal 1609, Funeral Doom Metal 0X53, Folk Rock 5314, Funk Metal 4270, Glam 7140, Goregrind 05X0, Goth Rock 0932, Gothic Metal
  0962, Grindcore 06X0, Grunge 1670, Hard Rock 4270, Hardcore 05X0, Heavy Metal 2490, Indie Rock 5332, Industrial 0790, Lo-Fi 3416, Lounge 6107, Melodic
  Death Metal 05X0, Melodic Hardcore 2480, Metalcore 06X0, New Wave 4522, Noise 0690, Noisecore 06X0, Nu Metal 0690, Pop Punk 7160, Pop Rock 7222,
  Pornogrind 06X0, Post Rock 2528, Post-Hardcore 1581, Post-Metal 0774, Post-Punk 1741, Power Metal 4280, Power Pop 8130, Power Violence 05X0, Punk
  4280, Rock & Roll 8030, Rockabilly 8030, Shoegaze 2538, Ska 9030, Sludge Metal 0690, Soft Rock 6305, Space Rock 2428, Speed Metal 14X0, Surf 8022,
  Technical Death Metal 05X0, Thrash 05X0, Twist 9010, Yé-Yé 9011
Funk / Soul: Contemporary R&B 6304, Disco X001, Neo Soul 5206, Soul 7304, Psychedelic 4225
Reggae: Dancehall 7231, Dub 3307, Soca X020, Ragga 6240
Latin: Bolero 3405, Reggaeton 7330, Tango 2613, Bossanova 6108, MPB 6205
Jazz: Avant-garde Jazz 1433, Free Jazz 1442, Free Improvisation 1433, Bossa Nova 6108, Swing 8002, Big Band 8011, Dixieland 9001, Easy Listening 6107,
  Smooth Jazz 5108, Jazz-Funk 7013
Classical: Opera 2514, Baroque 5204, Impressionist 2209, Romantic 2516
Folk, World, & Country: Polka X010, Flamenco 4423, Fado 1804, Gospel 8103, Volksmusik 9001, Zouk 8103, Raï 7312, Highlife 9002, Soukous X001
Stage & Screen: Musical 7212, Score 1626, Soundtrack 2516, Theme 5223
"""
_OWN = """
Pop 7213, Lo-fi House 4307, Afro House 5324, Afro Tech 3542, 3-Step 4424, Bass House 3470, Organic House 4308, Complextro 5270, Dutch House 5270, Fidget House
5260, Future House 7141, Funky House 9020, Jackin House 7140, Soulful House 8004, Chicago House 6321, French House 8121, Latin House 8130, Piano House
9022, Scouse House 8060, Slap House 5440, Brazilian Bass 4450, Stutter House 6232, Hardgroove 4370, Melodic Techno 1627, Peak Time Techno 1671,
Hypnotic Techno 0734, Detroit Techno 2534, Acid Techno 1580, Industrial Techno 0880, Minimal & Deep Tech 3422, Big Room 4281, Melbourne Bounce 7060,
Progressive Psytrance 2454, Dark Psy 0971, Full On 3363, Uplifting Trance 4139, Vocal Trance 5218, Euro Trance 7143, Rawstyle 05X0, Uptempo 04X0,
Frenchcore 32X0, Hardbass 6180, Shtamp 4280, Early Hardcore 3390, Terrorcore 06X0, Industrial Hardcore 08X0, Crossbreed 07X0, Liquid Drum & Bass 5117,
Neurofunk 0790, Jump Up 4280, Drumstep 2480, Riddim 05X0, Brostep 14X0, Melodic Dubstep 4246, Tearout 06X0, Deep Dubstep 0833, 2-Step 6222, Future
Garage 1508, UK Funky 7130, Nu Skool Breaks 4351, Electro Swing X020, Indie Dance 5322, Dance Punk 6250, Electronica 3316, Witch House 0934, Darksynth
0861, Hardwave 1754, Nightcore 9040, Slowed & Reverb 1608, Future Bass 7135, Trap EDM 2480, Midtempo 0771, Electropop 7221, Moombahton 7140,
Moombahcore 2390, Jersey Club 7140, Baile Funk 7150, Brega Funk 8030, Amapiano 6314, Chill & Lo-fi 4309, Lo-fi Hip Hop 4309, Méditation & Relaxation
200X, Rap 3550, Rap FR 3550, Rap belge 3550, Afro Trap 7140, Slam 1613, Trap FR 1660, Drill 0770, UK Drill 0770, NY Drill 1670, Drill FR 0770, Emo Rap
0824, Rage 2480, Phonk 1770, Drift Phonk 0790, Brazilian Phonk 15X0, Alternative R&B 2506, Afrobeats 8112, Afro Pop 9012, Hyperpop 7160, Dance Pop
9121, Pop française 7312, Metal 0690, Rock 4360, Carnaval X010, Après-ski X030, Enfants X000, Noël 8104
"""
_MUTE = {"Livres audio & Podcasts", "Bruitages", "Humour", "Mixes & Sets"}                         # rien à en dire
_MEAN = np.array([0.44, 0.27, 0.48, 0.22], np.float32)          # ce qui est courant dans la musique de danse
_WIDTH = np.array([0.145, 0.10, 0.145, 0.125], np.float32)
_NEAR, _DOUBT, _DOUBT_YOU = 0.3, 1.0, 0.25                       # jusqu'où porte un exemple, et sa part de flou


def _four(code: str) -> np.ndarray:
    return np.array([10 if c == "X" else int(c) for c in code], np.float32) / 10


def _numbers(text: str) -> dict[str, np.ndarray]:
    return {n.strip(): _four(v) for n, v in re.findall(r"([^,]+?)\s+([0-9X]{4})(?:,|$)", " ".join(text.split()))}


_serial = itertools.count(1)


class Mood:
    """`examples` : [(morceau, ambiance)] choisis par toi."""

    def __init__(self, mapper, examples: list | tuple = ()):
        self.serial = next(_serial)                                      # (pour savoir si une réponse gardée vaut encore)
        rows, name = {}, ""
        for line in _HEARD.strip().replace("\n  ", " ").splitlines():
            name, text = line.split(": ", 1)
            rows.update({f"{name}---{n}": v for n, v in _numbers(text).items()})
        labels = oreille._net().labels if oreille.available() else []
        self._heard = np.array([rows[x] if x in rows else _four(_FAMILY.get(x.split("---")[0], "0000")) for x in labels],
                               np.float32).reshape(-1, 4)
        own: dict[str, list] = {}
        for x, v in zip(labels, self._heard):
            st = mapper.canonical(oreille._READ.get(x) or x.split("---")[1])
            if st:
                own.setdefault(st, []).append(v)
        self._own = {**{k: np.mean(v, 0) for k, v in own.items()}, **_numbers(_OWN)}
        fam: dict[str, list] = {}
        for st, v in self._own.items():
            fam.setdefault(mapper.family_of(st), []).append(v)
        for st in mapper.canonical_names:                            # style sans ambiance connue : celle de sa famille
            if st not in self._own and mapper.family_of(st) in fam:
                self._own[st] = np.mean(fam[mapper.family_of(st)], 0)
        self._ready = None
        if FILE.exists() and len(labels):
            with np.load(FILE) as z:
                self._center = z["mean"].astype(np.float32)
                V, R = [self._place(v) for v in z["v"].astype(np.float32)], [r for r in z["r"].astype(np.float32)]
            flou = [_DOUBT] * len(V)
            for t, mood in examples:
                p = oreille._read(t.ear)
                if p is None or mood not in MOODS:
                    continue
                want = np.eye(4, dtype=np.float32)[MOODS.index(mood)] * 3.6 - 0.9
                V.append(self._place(p[0]))
                R.append(want - self._level(self._first(t, p)))
                flou.append(_DOUBT_YOU)
            V = np.array(V, np.float64)
            K = np.exp((V @ V.T - 1) / _NEAR)
            self._ready = V, np.linalg.solve(K + np.diag(flou), np.array(R, np.float64))
        self.taught = len(examples)

    def _place(self, v: np.ndarray) -> np.ndarray:
        u = v / (float(np.linalg.norm(v)) or 1.0) - self._center
        return u / (float(np.linalg.norm(u)) or 1.0)

    @staticmethod
    def _level(s: np.ndarray) -> np.ndarray:
        return s - s.mean()

    def _first(self, t, p) -> np.ndarray | None:
        """Première idée : ce que disent les styles entendus, puis la tonalité, l'énergie, le tempo, le volume."""
        r = getattr(t, "_ruled", None) or {}
        genre = r["was"][0] if r.get("was") and r.get("style") == t.genre else t.genre      # (avant tes règles)
        if genre in _MUTE:
            return None
        g = self._own.get(genre)
        if p is not None:
            _v, ids, val = p
            b = (val[:, None] * self._heard[ids]).sum(0) / max(1e-6, float(val.sum()))
            b = b if g is None else 0.8 * b + 0.2 * g
        elif g is not None:
            b = g
        else:
            return None
        k = keys.parse(t.key)
        mode = 0 if not k else -1 if k[1] else 1
        push = 0.02 * ((t.energy or 7) - 7) + 0.0015 * (min(175.0, max(90.0, t.bpm or 130.0)) - 130) \
            + 0.02 * (min(4.0, max(-4.0, t.loudness + 9)) if t.loudness else 0)
        return (b + np.array([0.05 * mode, -0.04 * mode, push, -0.7 * push], np.float32) - _MEAN) / _WIDTH * 1.2

    def guess(self, t) -> list[tuple[str, float]]:
        """[(ambiance, probabilité)], de la plus à la moins probable ; [] si on ne sait rien du morceau."""
        p = oreille._read(t.ear) if len(self._heard) else None
        s = self._first(t, p)
        if s is None:
            return []
        s = self._level(s) if p is not None else self._level(s) * 0.5            # (le style seul en dit moins)
        if p is not None and self._ready:
            V, al = self._ready
            s = s + np.exp((V @ self._place(p[0]) - 1) / _NEAR) @ al
        e = np.exp(s - s.max())
        e /= e.sum()
        return [(MOODS[i], round(float(e[i]), 3)) for i in np.argsort(-e)]


_kept: tuple = (None, None)


def model(mapper, tracks: list) -> Mood:
    """Le modèle, avec tes corrections pour exemples (refait seulement quand elles changent)."""
    global _kept
    chosen, mine = marks.get().moods(), {}
    for t in tracks if chosen else ():
        k = marks.key_of(t.artist, t.title)
        if k in chosen and len(t.ear) > 1:
            mine[k] = (t, chosen[k])
    sig = (id(mapper), tuple(sorted((k, m, t.ear[:24]) for k, (t, m) in mine.items())))
    if _kept[0] != sig:
        _kept = (sig, Mood(mapper, list(mine.values())[-400:]))
    return _kept[1]


def fill(tracks: list, mapper, known: list | tuple = (), brain: Mood | None = None) -> list:
    """Remplit t.mood (ton choix, sinon l'estimation). `known` : autres morceaux qui peuvent servir
    d'exemples. Renvoie les morceaux dont l'ambiance a changé."""
    todo = [t for t in tracks if not t.is_video]
    if not todo:
        return []
    brain, chosen, changed = brain or model(mapper, [*known, *todo]), marks.get().moods(), []
    for t in todo:
        mine = chosen.get(marks.key_of(t.artist, t.title), "") if chosen else ""
        r = getattr(t, "_ruled", None) or {}
        sig = (brain.serial, t.ear, t.genre, r.get("style"), t.key, t.energy, t.bpm, t.loudness)
        memo = getattr(t, "_mood_memo", None)
        if memo is None or memo[0] != sig:                               # (rien n'a bougé : même réponse)
            t._mood_memo = memo = (sig, brain.guess(t))                  # type: ignore[attr-defined]
        t._moods = memo[1]                                               # type: ignore[attr-defined]
        t._mood_mine = bool(mine)                                        # type: ignore[attr-defined]
        now = mine or (t._moods[0][0] if t._moods else "")
        if now != t.mood:
            t.mood = now
            changed.append(t)
    return changed
