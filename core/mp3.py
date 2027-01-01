"""Où commence vraiment le son d'un MP3. Chaque logiciel compte le temps à sa façon : ici, le silence ajouté par l'encodeur est
enlevé ; rekordbox, Serato et Traktor le gardent, et jouent parfois en plus la première trame, qui ne contient que des infos. Sans
correction, une grille juste chez l'un tombe 25 à 51 millièmes trop tôt chez l'autre, sur le même fichier."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DECODER = 529                                              # retard propre à tout décodeur MP3, en échantillons
_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
_KBPS = {3: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320), 2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)}
_SEEN: dict[tuple, "Start | None"] = {}


@dataclass(frozen=True)
class Start:
    """Le début d'un MP3, en échantillons : ce que notre lecteur enlève, et ce que les autres comptent en plus."""
    rate: int
    frame: int                                             # une trame : 1152 échantillons (576 pour les basses fréquences)
    info: bool                                             # la première trame ne contient que des infos (Xing, Info, VBRI)
    cut: int                                               # silence de l'encodeur, enlevé ici et gardé ailleurs
    map: int                                               # trames comptées par rekordbox avant le premier son (1, 0 ou moins)

    @property
    def rekordbox(self) -> float:
        """À ajouter à un temps d'ici pour l'avoir dans rekordbox (secondes)."""
        return (self.cut + self.map * self.frame) / self.rate

    @property
    def whole(self) -> float:
        """La même chose pour Serato et Traktor, qui jouent le fichier en entier, trame d'infos comprise."""
        return (self.cut + self.info * self.frame) / self.rate


def _frame(b: bytes, i: int):
    """(signature, fréquence, échantillons, longueur, octets avant la zone d'infos) de la trame qui commence en `i`, ou None."""
    if i + 4 > len(b) or b[i] != 0xFF or b[i + 1] & 0xE0 != 0xE0:
        return None
    ver, layer, k, r = b[i + 1] >> 3 & 3, b[i + 1] >> 1 & 3, b[i + 2] >> 4, b[i + 2] >> 2 & 3
    if ver == 1 or layer != 1 or k in (0, 15) or r == 3:
        return None
    one = ver == 3
    rate, n, mode = _RATES[ver][r], 1152 if one else 576, b[i + 3] >> 6
    size = n // 8 * _KBPS[3 if one else 2][k] * 1000 // rate + (b[i + 2] >> 1 & 1)
    side = (17 if mode == 3 else 32) if one else (9 if mode == 3 else 17)
    return (ver, layer, rate, mode), rate, n, size, 4 + side


def read(b: bytes) -> Start | None:
    """`b` : le début du fichier, après les infos ID3."""
    i = 0
    while i < len(b) - 4:                                  # la première trame dont la suivante est bien à sa place
        f = _frame(b, i)
        if f and (i + f[3] + 4 > len(b) or _frame(b, i + f[3])):
            break
        i += 1
    else:
        return None
    frames, j = [], i
    while len(frames) < 6:
        f = _frame(b, j)
        if f is None:
            break
        frames.append(f)
        j += f[3]
    _sig, rate, n, _size, at = frames[0]
    x = i + at
    tag, info, cut = b[x:x + 4], False, 0
    if tag in (b"Xing", b"Info"):
        info, has = True, b[x + 7]
        y = x + 8 + 4 * (has & 1) + 4 * (has >> 1 & 1) + 100 * (has >> 2 & 1) + 4 * (has >> 3 & 1)
        if y + 24 <= len(b) and b[y]:                      # « LAME3.100 », « Lavc60.3 »… : le silence ajouté est noté ici
            cut = (b[y + 21] << 4 | b[y + 22] >> 4) + DECODER
    elif b[i + 36:i + 40] == b"VBRI":
        info = True
    # rekordbox compte toutes les trames, infos comprises ; mais si l'une des toutes premières est d'un autre genre que la
    # précédente (stéréo, puis stéréo jointe), il recommence à zéro à cet endroit
    start, held = 0, 0
    for k, f in enumerate(frames):
        if k and held <= 3 and f[0] != frames[k - 1][0]:
            start, held = k, 0
        held += 1
        if held > 3:
            break
    return Start(rate, n, info, cut, int(info) - start)


def start(path) -> Start | None:
    """Le début de ce fichier (None : ce n'est pas un MP3, rien à corriger)."""
    p = str(path)
    if Path(p).suffix.lower() != ".mp3":
        return None
    try:
        st = os.stat(p)
        k = (p, st.st_size, int(st.st_mtime))
        if k in _SEEN:
            return _SEEN[k]
        with open(p, "rb") as f:
            at = 0
            for _ in range(8):                             # (il y a parfois deux blocs d'infos à la suite)
                h = f.read(10)
                if h[:3] != b"ID3" or len(h) < 10:
                    break
                at += 10 + (h[6] & 127) * 2097152 + (h[7] & 127) * 16384 + (h[8] & 127) * 128 + (h[9] & 127) + (10 if h[5] & 16 else 0)
                f.seek(at)
            f.seek(at)
            out = read(f.read(65536))
    except (OSError, IndexError):
        return None
    if len(_SEEN) > 50000:
        _SEEN.clear()
    _SEEN[k] = out
    return out


def to_rekordbox(path) -> float:
    s = start(path)
    return s.rekordbox if s else 0.0


def to_whole(path) -> float:
    """Serato et Traktor."""
    s = start(path)
    return s.whole if s else 0.0
