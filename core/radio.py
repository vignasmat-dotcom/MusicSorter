"""La radio sans fin : pars d'un morceau, et ta musique s'enchaîne par ressemblance.

Chaque morceau est choisi pour ressembler à celui du départ ET à celui qui joue (portraits du son, voir voisins.py), pour se mixer avec
lui (tempo, tonalité) et pour ne pas revenir trop vite : ni le même titre, ni le même artiste trois fois de suite. Une pincée de
hasard, pour que la même radio ne joue pas deux fois la même suite. Tout se calcule sur le PC, avec ce que l'analyse sait déjà."""
from __future__ import annotations

import random

import numpy as np

from . import artists as A, oreille, voisins
from .djtools import harmonic, tempo_match

AGAIN = 12                                                 # titres avant qu'un autre remix du même revienne
LUCK = 0.07                                                # part du hasard
FEW = 300                                                  # les plus ressemblants, dont on regarde aussi le tempo, la tonalité et l'artiste


def _who(t) -> str:
    w = A.split(t.artist or "")
    return A.key(w[0]) if w else ""


def _faces(tracks: list) -> tuple[np.ndarray, np.ndarray]:
    """Les portraits, chacun ramené à son écart au portrait moyen, et qui en a un."""
    F = [voisins.face(t.ear) for t in tracks]
    has = np.array([f is not None for f in F])
    M = np.array([f if f is not None else np.zeros(oreille.DIM, np.float32) for f in F], np.float32).reshape(len(F), -1)
    if has.sum() >= 8:
        M[has] -= M[has].mean(0)
    n = np.linalg.norm(M, axis=1, keepdims=True)
    return M / np.where(n > 1e-9, n, 1), has


def following(seed, now, tracks: list, played: list[int], n: int = 12, rnd: random.Random | None = None) -> list[int]:
    """Les `n` prochains. `played` : ceux déjà passés, du plus ancien au plus récent."""
    rnd = rnd or random.Random()
    L = [t for t in tracks if t.uid != now.uid]
    if not L:
        return []
    M, has = _faces([seed, now, *L])
    look, heard = M[2:], has[2:]
    deaf = np.flatnonzero(~heard)

    def near(i: int, t) -> np.ndarray:
        """Ressemblance à un morceau : au son, sinon d'après le style, l'ambiance et l'énergie."""
        s = look @ M[i]
        for j in (deaf if has[i] else range(len(L))):
            x = L[j]
            s[j] = (0.28 if x.genre and x.genre == t.genre else 0.0) + (0.08 if x.mood and x.mood == t.mood else 0.0) - 0.03 * abs((x.energy or 6) - (t.energy or 6))
        return s
    start, cur, at = near(0, seed), now, 1
    few, loose = min(AGAIN, len(L) // 2), 0
    recent = {u for u in played[-max(1, int(len(L) * 0.6)):] if u != now.uid}                    # (petite bibliothèque : les plus anciens peuvent revenir)
    gone = np.array([x.uid in recent for x in L])
    by = {t.uid: t for t in tracks}
    past, out = [by[u] for u in played if u in by] + [now], []
    while len(out) < min(n, len(L)):
        s = 0.5 * start + 0.4 * near(at, cur)
        s[gone] = -9
        late, mine = set() if loose or not few else {voisins.base_of(t.title) for t in past[-few:]}, [_who(t) for t in past[-3:]]
        best, i = -5.0, -1
        for j in np.argsort(-s)[:FEW]:
            x = L[j]
            if s[j] <= -5 or voisins.base_of(x.title) in late:
                continue
            m, w = tempo_match(cur.bpm, x.bpm)[0], _who(x)
            v = float(s[j]) + 0.1 * harmonic(cur.camelot, x.camelot)[0] + (0.12 * m if m else -0.2) + 0.015 * (x.rating or 0) - (0.16 * mine.count(w) if w else 0) + LUCK * rnd.random()
            if v > best:
                best, i = v, int(j)
        if i < 0:                                                            # rien : un autre remix du même titre fera l'affaire…
            loose += 1
            if loose > 2:
                break
            if loose == 2:                                                   # … et si tout est passé, on repart, sauf ce qu'on vient d'entendre
                fresh = {t.uid for t in past[-few:]} if few else set()
                gone = np.array([x.uid in fresh for x in L])
            continue
        gone[i], loose = True, 0
        cur, at = L[i], i + 2
        past.append(cur)
        out.append(cur.uid)
    return out
