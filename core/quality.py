"""Vraie qualité d'un fichier audio, mesurée sur le son lui-même (pas sur ce que le fichier annonce).

Un MP3 à 128 kbps coupe tout ce qui dépasse ~16 kHz, un 192 vers 19 kHz, un vrai 320 vers 20 kHz.
Reconvertir un 128 en « 320 kbps » ou en WAV ne fait pas revenir les aigus : la coupure nette reste
visible dans le spectre. Repère aussi les fichiers abîmés : coupés avant la fin, longs blancs, canal
muet, saturation. Tout est mesuré pendant le décodage de l'analyse, sans relire le fichier."""
from __future__ import annotations

import numpy as np

from . import bords

N = 4096
PER_BLOCK = 4                      # spectres pris dans chaque bloc de ~6 s

GOOD, OK_, FAKE, LOW, BROKEN = "bonne", "correcte", "gonflée", "faible", "abîmée"
LABELS = {GOOD: "Bonne qualité", OK_: "Qualité correcte", FAKE: "Faux : qualité gonflée",
          LOW: "Basse qualité", BROKEN: "Fichier abîmé"}


class Probe:
    """Reçoit les blocs décodés à pleine résolution (feed) puis donne son avis (result)."""

    def __init__(self):
        self.sr = 44100
        self.start(44100, 2, 0)

    def start(self, sr: int, channels: int, frames: int) -> None:
        self.sr, self.channels, self.announced = int(sr), int(channels), int(frames)
        self.count = 0                       # échantillons décodés (par canal)
        self.power = np.zeros(N // 2 + 1)
        self.n_spec = 0
        self.clip = self.checked = 0
        self.energy = np.zeros(2)
        self.levels: list[np.ndarray] = []
        self.win = np.hanning(N).astype(np.float32)

    def feed(self, b: np.ndarray) -> None:
        n = len(b)
        self.count += n
        if n < N:
            return
        starts = np.linspace(0, n - N, PER_BLOCK).astype(int)            # (jamais au-delà de la fin du bloc)
        ch = b[:, :2] if b.shape[1] > 1 else b
        fr = np.stack([ch[s:s + N] for s in starts])                     # (spectres, N, canaux)
        S = np.fft.rfft(fr * self.win[None, :, None], axis=1)
        self.power += (S.real ** 2 + S.imag ** 2).mean(axis=2).sum(axis=0)
        self.n_spec += PER_BLOCK
        part = ch[:n // 3]                                               # un tiers suffit pour la saturation
        self.clip += int(np.count_nonzero(part >= 0.9995) + np.count_nonzero(part <= -0.9995))
        self.checked += part.size
        for c in range(part.shape[1]):
            self.energy[c] += float(np.dot(part[:, c], part[:, c])) / len(part)

    # ----------------------------------------------------------------------------------
    def cutoff(self) -> tuple[float, float]:
        """(fréquence de coupure en Hz, hauteur de la marche en dB). 0 = pas de coupure nette."""
        if self.n_spec < 8:
            return 0.0, 0.0
        db = 10 * np.log10(self.power / self.n_spec + 1e-12)
        hz = self.sr / N
        k = max(3, int(120 / hz)) | 1
        db = np.convolve(np.pad(db, k // 2, mode="edge"), np.ones(k) / k, mode="valid")
        top = float(db[int(200 / hz):int(8000 / hz)].max())
        db = np.maximum(db, top - 100)                                   # plancher : silence numérique
        c = np.concatenate([[0.0], np.cumsum(db)])
        w, g = int(700 / hz), int(120 / hz)
        lo, hi = int(9500 / hz), min(int(21300 / hz), len(db) - w - g - 1)
        if hi <= lo:
            return 0.0, 0.0
        f = np.arange(lo, hi)
        before = (c[f - g] - c[f - g - w]) / w
        after = (c[f + g + w] - c[f + g]) / w
        drop = before - after
        best = None
        i = 0
        while i < len(f):                                                # marches franches, de la plus basse à la plus haute
            if drop[i] >= 18:
                j = i
                while j + 1 < len(f) and drop[j + 1] >= 18:
                    j += 1
                m = i + int(np.argmax(drop[i:j + 1]))
                rest = after[m]                                          # reste-t-il quelque chose au-dessus ?
                if rest <= top - 62 or drop[m] >= 28:
                    best = (float(f[m] * hz), float(drop[m]))
                    break
                i = j + 1
            else:
                i += 1
        return best or (0.0, 0.0)

    def result(self, mono: np.ndarray | None = None, mono_sr: int = 22050, duration: float = 0.0,
               bitrate: int = 0, lossless: bool = False) -> dict:
        """Avis final : {"verdict", "kbps" (débit réel estimé), "coupure" (Hz), "problemes": […]}."""
        cut, drop = self.cutoff()
        real = real_kbps(cut) if cut else 0
        problems: list[str] = []
        decoded = self.count / self.sr if self.sr else 0
        expected = max(duration or 0, self.announced / self.sr if self.announced else 0)
        if expected > 20 and decoded and decoded < expected * 0.97 - 2:
            problems.append(f"coupé : il manque {fmt(expected - decoded)}")
        elif self.sr and decoded < 3:                 # téléchargement raté : 16 Ko au lieu de 40 Mo
            problems.append("fichier presque vide : " + (fmt(decoded) if decoded >= 1 else "moins d'une seconde") + " de son")
        if mono is not None and len(mono) > mono_sr * 20:
            problems += silences(mono, mono_sr)
        if self.channels > 1 and self.energy.min() < 1e-7 < 1e-4 < self.energy.max():
            problems.append("un seul côté a du son (gauche ou droite muet)")
        ratio = self.clip / self.checked if self.checked else 0.0
        if ratio > 0.01:
            problems.append("sature beaucoup")
        broken = any(p.startswith(("coupé", "blanc", "un seul", "fichier presque vide")) for p in problems)
        if broken:
            verdict = BROKEN
        elif real and real <= 192 and (lossless or bitrate >= 1.45 * real):
            verdict = FAKE
        elif lossless and real and real <= 256:
            verdict = FAKE
        elif real and real <= 128 or (0 < bitrate < 150 and not lossless):
            verdict = LOW
        elif (real and real < 256) or (0 < bitrate < 230 and not lossless):
            verdict = OK_
        else:
            verdict = GOOD
        return {"verdict": verdict, "kbps": int(real), "coupure": int(round(cut / 100.0) * 100),
                "problemes": problems, "sature": round(ratio, 4), **(bords.measure(mono, mono_sr) if mono is not None else {})}


def real_kbps(cut: float) -> int:
    """Débit MP3 correspondant à une coupure (réglages habituels des encodeurs)."""
    for limit, kbps in ((11500, 64), (15700, 96), (17300, 128), (18300, 160), (19350, 192), (19950, 256)):
        if cut < limit:
            return kbps
    return 320


def fmt(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60} min {sec % 60:02d}" if sec >= 60 else f"{sec} s"


def silences(y: np.ndarray, sr: int) -> list[str]:
    """Longs blancs au milieu (fichier mal téléchargé) ou à la fin."""
    k = sr // 10
    n = len(y) // k
    lev = np.sqrt((y[:n * k].reshape(n, k) ** 2).mean(axis=1))
    quiet = lev < 10 ** (-66 / 20)
    out = []
    if not quiet.any():
        return out
    d = np.diff(np.concatenate([[0], quiet.astype(int), [0]]))
    for a, b in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]):
        length = (b - a) / 10
        if b >= n - 1:
            if length >= 12:
                out.append(f"{fmt(length)} de blanc à la fin")
        elif a > 0 and length >= 3.0:
            out.append(f"blanc de {fmt(length)} à {int(a / 600)}:{int(a / 10 % 60):02d}")
    return out[:3]


def score(q: dict | None, announced: float) -> float:
    """Pour choisir entre deux doublons : la vraie qualité passe avant celle qu'annonce le fichier."""
    v = (q or {}).get("verdict")
    if v == BROKEN:
        return 1.0
    if v in (FAKE, LOW, OK_) and q.get("kbps"):
        return min(float(q["kbps"]), announced or 1e9)
    return float(announced or 0)


def label(q: dict | None) -> str:
    if not q:
        return ""
    v = q.get("verdict", "")
    if v == FAKE:
        return f"Gonflé : vaut un {q['kbps']} kbps"
    if v == BROKEN:
        why = (q.get("problemes") or ["fichier abîmé"])[0]
        return f"Abîmé{',' if ' : ' in why else ' :'} {why}"
    return LABELS.get(v, "")
