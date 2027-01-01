"""Toute ta musique, prête à être reconnue d'un coup : les points de chaque morceau (voir empreinte.py), rangés par hauteur. Un son
capté au micro, une vidéo de soirée ou un passage de mix y est comparé à des milliers de morceaux en une fraction de seconde, même
joué un peu plus vite ou plus lentement. Rien ne sort du PC."""
from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np

from .empreinte import FPS, HIGH, LOW

BLOCK = 300                                                # morceaux comparés ensemble : la mémoire reste petite
LONGEST = int(25 * 60 * FPS)                               # au-delà, c'est un mix, pas un morceau
REACH = 0.09                                               # un DJ change la vitesse de 9 % au plus
KEYED = (1.0, 0.965, 1.035, 0.93, 1.07)                    # vitesses essayées sans connaître le tempo, hauteur gardée (« key lock »)
PITCHED = (0.98, 1.02, 0.96, 1.04, 0.94, 1.06, 0.92, 1.08)   # … et quand la hauteur suit, comme un vinyle : il faut être plus précis
PAD = int(20 * FPS)                                        # un son comparé dure vingt secondes au plus, vitesse comprise
_ROWS = HIGH - LOW + 2


@dataclass
class Found:
    """Un morceau reconnu dans un son."""
    key: object                                            # ce qui le désigne (son numéro dans la bibliothèque)
    votes: float                                           # points retrouvés au bon endroit
    share: float                                           # la même chose, en part des points du son
    z: float                                               # à quel point il dépasse le lot (l'écart type des autres morceaux)
    at: float                                              # où commence le son dans le morceau (s)
    speed: float = 1.0                                     # 1,03 : joué 3 % plus vite que le fichier
    pitched: bool = False                                  # la hauteur a suivi la vitesse

    @property
    def sure(self) -> bool:
        return self.z >= 8 and self.share >= 0.16 or self.share >= 0.3

    @property
    def maybe(self) -> bool:
        return self.z >= 5.8 and self.share >= 0.13 or self.share >= 0.25


class _Block:
    def __init__(self, songs: list[tuple[object, np.ndarray, float]]):
        self.keys = [k for k, _, _ in songs]
        t = np.concatenate([p[:, 0] for _, p, _ in songs]).astype(np.int64)
        f = np.concatenate([p[:, 1] for _, p, _ in songs])
        long = np.array([int(p[-1, 0]) + 1 for _, p, _ in songs], np.int64)
        self.base = np.concatenate([[0], np.cumsum(long + PAD + 3)])       # chaque morceau a sa place dans un grand tableau de voix
        o = np.argsort(f, kind="stable")
        who = np.repeat(np.arange(len(songs)), [len(p) for _, p, _ in songs])
        self.pos = (t + PAD + self.base[who])[o].astype(np.int32)
        self.first = np.searchsorted(f[o], np.arange(_ROWS + 1))
        self.bpm = np.array([b for _, _, b in songs], np.float64)

    def speeds(self, bpm: float) -> np.ndarray:
        """Vitesse de chaque morceau s'il est joué à ce tempo (0 : ce ne peut pas être lui). Un tempo lu au double ou à la moitié compte."""
        with np.errstate(divide="ignore", invalid="ignore"):
            r = np.where(self.bpm > 0, bpm / self.bpm, 0.0)
        for k in (2.0, 0.5):
            r = np.where(np.abs(r - k) < REACH * k, r / k, r)
        return np.where(np.abs(r - 1) <= REACH, r, 0.0)

    def votes(self, t: np.ndarray, f: np.ndarray, speed: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
        """(voix du meilleur décalage, ce décalage) pour chaque morceau, le son étant joué `speed` fois plus vite que les fichiers."""
        t = t if speed == 1 else np.rint(t * speed).astype(np.int64)
        h = np.zeros(int(self.base[-1]), np.int16)
        first, pos = self.first, self.pos
        for x, y in zip(t.tolist(), f.tolist()):
            for g in (y - 1, y, y + 1):
                if 0 <= g < _ROWS:
                    h[pos[first[g]:first[g + 1]] - x] += 1                 # (jamais deux fois la même case dans une même hauteur)
        s = h.copy()
        s[1:] += h[:-1]
        s[:-1] += h[1:]
        best = np.maximum.reduceat(s, self.base[:-1])
        where = np.zeros(len(self.keys))
        for i in np.argsort(-best)[:3]:                    # (le décalage ne sert que pour les premiers)
            where[i] = int(s[self.base[i]:self.base[i + 1]].argmax()) - PAD
        return best.astype(np.float64), where


_hands: ThreadPoolExecutor | None = None
_lock = threading.Lock()


def _pool() -> ThreadPoolExecutor:
    """Les fils qui comparent : les mêmes pour tous les annuaires (celui d'une tracklist en cours reste bon quand ta musique change)."""
    global _hands
    with _lock:
        if _hands is None:
            _hands = ThreadPoolExecutor(max_workers=max(1, min(6, (os.cpu_count() or 2) - 1)), thread_name_prefix="annuaire")
        return _hands


class Annuaire:
    """`songs` : (ce qui désigne le morceau, ses points, son tempo). Rangés par tempo : un son à 150 BPM n'est comparé qu'aux morceaux
    qu'un DJ peut amener à 150."""

    def __init__(self, songs=()):
        rows = [(k, p, float(b or 0)) for k, p, b in songs if p is not None and len(p) >= 60 and int(p[-1, 0]) <= LONGEST]
        rows.sort(key=lambda x: x[2] or 999)
        self.blocks = [_Block(rows[i:i + BLOCK]) for i in range(0, len(rows), BLOCK)]
        self.n = len(rows)

    def _pass(self, t: np.ndarray, f: np.ndarray, speeds, pitched: bool) -> Found | None:
        """Une comparaison avec toute la musique. `speeds(bloc)` : la vitesse de chaque morceau, ou un nombre pour tous."""
        def one(b: _Block):
            sp = speeds(b)
            if np.ndim(sp) == 0:
                v, w = b.votes(t, np.rint((f + LOW) / sp).astype(np.int64) - LOW if pitched else f, float(sp))
                return v, w, np.full(len(v), float(sp)), b, v
            v, w, luck, left = np.zeros(len(sp)), np.zeros(len(sp)), np.zeros(len(sp)), np.sort(sp[sp > 0])
            if not len(left):
                return None
            while len(left):                               # (les morceaux de vitesse voisine ensemble : 0,25 % ne se voit pas sur dix secondes)
                near = (sp >= left[0]) & (sp <= left[0] * 1.0025)
                m = float(sp[near].mean())
                a, c = b.votes(t, np.rint((f + LOW) / m).astype(np.int64) - LOW if pitched else f, m)
                v, w = np.where(near, a, v), np.where(near, c, w)
                luck = np.where(near | (sp <= 0), a, luck)     # (ceux d'un autre tempo ne peuvent pas gagner, mais disent ce que donne le hasard)
                left = left[left > left[0] * 1.0025]
            return v, w, sp, b, luck
        got = [x for x in (_pool().map(one, self.blocks) if len(self.blocks) > 1 else map(one, self.blocks)) if x is not None]
        if not got:
            return None
        every = np.concatenate([x[4] for x in got])
        mid = float(np.median(every))
        wide = max(1.0, 1.4826 * float(np.median(np.abs(every - mid)))) if len(every) >= 25 else max(4.0, mid * 0.5)
        v, w, sp, b, _ = max(got, key=lambda x: x[0].max())
        i = int(v.argmax())
        return Found(b.keys[i], float(v[i]), float(v[i]) / len(t), (float(v[i]) - mid) / wide, float(w[i]) / FPS, float(sp[i]), pitched and sp[i] != 1)

    def ask(self, clip: np.ndarray, bpm: float = 0.0, deep: bool = True, enough: float = 0.0) -> Found | None:
        """Le morceau qu'on entend dans ce son, ou le plus ressemblant. `bpm` : son tempo, s'il est connu. `deep` : essaie aussi les
        vitesses une à une. `enough` : en dessous de cette part, on continue à chercher mieux (un son propre en donne bien plus)."""
        if len(clip) < 30 or not self.blocks:
            return None
        t, f = clip[:, 0].astype(np.int64) - int(clip[:, 0].min()), clip[:, 1].astype(np.int64)
        ok = t < PAD / (1 + REACH) - 2
        t, f, best = t[ok], f[ok], None

        def look(speeds, pitched: bool = False, t=t, f=f) -> bool:
            nonlocal best
            x = self._pass(t, f, speeds, pitched)
            if x is not None and (best is None or (x.sure, x.maybe, x.z + 20 * x.share) > (best.sure, best.maybe, best.z + 20 * best.share)):
                best = x
            return best is not None and best.sure and best.share >= enough
        if bpm and (look(lambda b: b.speeds(bpm)) or look(lambda b: b.speeds(bpm), True)) or look(lambda b: 1.0):
            return best
        if deep:
            short = t < 9 * FPS                            # (une fenêtre courte supporte une vitesse à 2 % près)
            can = (lambda b: (b.speeds(bpm) > 0) | (b.bpm <= 0)) if bpm else (lambda b: np.ones(len(b.keys), bool))
            for pitched, speeds in ((False, KEYED[1:]), (True, PITCHED)):
                for s in speeds:
                    if look(lambda b, s=s: np.where(can(b), s, 0.0), pitched, t[short], f[short]):
                        return best
        return best
