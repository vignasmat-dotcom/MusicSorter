"""Test club : est-ce que ce morceau sonnera sur un gros système ?

Un club joue les basses en mono et très fort. On mesure donc, sur le fichier d'origine et en stéréo : ce que les basses perdent en mono,
leur part dans le son, le volume ressenti (LUFS, norme BS.1770), les pointes et les crêtes coupées, l'équilibre des deux côtés. Les
passages les plus pleins comptent seuls pour les basses et les aigus : une intro calme n'a pas à en avoir. Les limites viennent de
41 morceaux d'électro du commerce ; quand tu as assez de morceaux du même style, c'est à eux qu'on compare."""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

EDGES = np.array([22, 28, 35.5, 45, 56, 71, 89, 112, 141, 178, 224, 282, 355, 447, 562, 708, 891, 1122, 1413, 1778, 2239, 2818, 3548, 4467, 5623, 7079, 8913, 11220, 14130, 17780], np.float32)
CENTERS = np.sqrt(EDGES[:-1] * EDGES[1:])                   # tiers d'octave : de 25 Hz à 16 kHz
LOW, AIR = CENTERS < 120, CENTERS > 6000
_N, _TINY = 8192, 1e-12
VERDICTS = ("pret", "attention", "non")
# la courbe moyenne de ces 41 morceaux (dB, le tout vaut 0)
USUAL = np.array([-31.9, -24.5, -10.6, -6.9, -7.7, -11.2, -12.6, -12.7, -15.8, -16.7, -17.4, -18.7, -17.5, -18.1, -18.0, -18.0, -18.6, -19.3, -19.7, -20.6, -20.2, -21.0, -21.3, -21.3, -21.1, -21.2,
                  -22.2, -23.8, -29.9], np.float32)


@dataclass
class Mesure:
    """Ce qu'on a mesuré. Les pertes et les écarts sont en dB."""
    lufs: float = -99.0                                     # volume ressenti du morceau entier
    loud: float = -99.0                                     # … et de ses passages les plus forts
    peak: float = -99.0                                     # la plus haute pointe (0 : le maximum d'un fichier)
    clips: float = 0.0                                      # crêtes coupées net, par seconde
    bass: float = 0.0                                       # ce que les basses perdent en mono
    mono: float = 0.0                                       # … et le reste du son
    side: float = 0.0                                       # gauche plus forte (+) ou droite (-)
    bands: np.ndarray = field(default_factory=lambda: USUAL.copy())

    @property
    def low(self) -> float:
        """La part des basses dans le son (dB)."""
        return _sum(self.bands[LOW])

    @property
    def air(self) -> float:
        return _sum(self.bands[AIR])

    def pack(self) -> str:
        b = np.clip(np.round((self.bands + 64) * 4), 0, 255).astype(np.uint8)
        return "1|" + "|".join(f"{v:.1f}" for v in (self.lufs, self.loud, self.peak, self.clips, self.bass, self.mono, self.side)) + "|" + base64.b64encode(b.tobytes()).decode()


def read(s: str) -> Mesure | None:
    """Une mesure écrite, ou None (jamais testé, ou fichier illisible : « - »)."""
    p = (s or "").split("|")
    if len(p) != 9 or p[0] != "1":
        return None
    try:
        b = np.frombuffer(base64.b64decode(p[8]), np.uint8)
        return Mesure(*(float(x) for x in p[1:8]), b.astype(np.float32) / 4 - 64) if len(b) == len(CENTERS) else None
    except ValueError:
        return None


def _sum(db: np.ndarray) -> float:
    return float(10 * np.log10((10 ** (np.asarray(db, np.float64) / 10)).sum() + _TINY))


def _db(x) -> float:
    return float(10 * np.log10(x + _TINY))


def _weight(f: np.ndarray) -> np.ndarray:
    """La courbe « K » de la norme BS.1770 : l'oreille entend moins les graves."""
    z = np.exp(-2j * np.pi * np.minimum(f, 23999) / 48000)
    a = (1.53512485958697 - 2.69169618940638 * z + 1.19839281085285 * z ** 2) / (1 - 1.69065929318241 * z + 0.73248077421585 * z ** 2)
    b = (1 - 2 * z + z ** 2) / (1 - 1.99004745483398 * z + 0.99007225036621 * z ** 2)
    return (np.abs(a * b) ** 2).astype(np.float32)


def blocks(path, seconds: float = 6.0, stop=None):
    """Le fichier d'origine, en stéréo, morceau par morceau : (son, fréquence)."""
    import soundfile as sf
    from . import analysis
    try:
        with sf.SoundFile(str(path)) as f:
            sr, n = f.samplerate, int(f.samplerate * seconds)
            while stop is None or not stop.is_set():
                y = f.read(n, dtype="float32", always_2d=True)
                if len(y):
                    yield (np.repeat(y, 2, axis=1) if y.shape[1] == 1 else y[:, :2]), sr
                if len(y) < n:
                    return
            return
    except (sf.LibsndfileError, RuntimeError):
        pass
    import subprocess
    import sys
    ff, sr = analysis._ffmpeg(), 44100
    if not ff:
        raise analysis.AnalysisError("Ce format a besoin de ffmpeg.")
    kw = {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}
    p = subprocess.Popen([ff, "-v", "error", "-nostdin", "-i", str(path), "-vn", "-f", "f32le", "-ac", "2", "-ar", str(sr), "pipe:1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **kw)
    try:
        n = int(sr * seconds) * 8
        while stop is None or not stop.is_set():
            raw = p.stdout.read(n)
            if len(raw) >= 8:
                yield np.frombuffer(raw[:len(raw) // 8 * 8], np.float32).reshape(-1, 2), sr
            if len(raw) < n:
                return
    finally:
        p.kill()
        p.stdout.close()
        p.wait()


def runs(y: np.ndarray, top: float) -> int:
    """Suites d'au moins trois points collés au plafond : une crête coupée net."""
    n = 0
    for c in range(y.shape[1]):
        h = np.concatenate([[False], np.abs(y[:, c]) >= top, [False]])
        d = np.flatnonzero(h[1:] != h[:-1])
        n += int((d[1::2] - d[::2] >= 3).sum())
    return n


def measure(path, stop=None) -> Mesure | None:
    """Écoute tout le fichier. None : arrêté en route, ou presque rien à entendre."""
    K, S, hits, left, sr, long_ = [], [], [], None, 0, 0
    for y, sr in blocks(path, 6.0, stop):
        long_ += len(y)
        top = float(max(y.max(initial=0), -y.min(initial=0)))
        hits.append((top, runs(y, top * 0.9995) if 0.5 < top < 1.02 else 0))       # (au-dessus de 1 : un MP3 pas encore coupé, il n'y a pas de plafond)
        if left is None:
            f = np.fft.rfftfreq(int(sr * 0.1), 1 / sr)
            w = (_weight(f) * np.where((f > 0) & (f < sr / 2), 2, 1) / int(sr * 0.1) ** 2).astype(np.float32)
            g = np.fft.rfftfreq(_N, 1 / sr)
            B = np.array([(g >= lo) & (g < hi) for lo, hi in zip(EDGES, EDGES[1:])], np.float32).T
            win = np.hanning(_N).astype(np.float32)[None, :, None]
            left = np.zeros((0, 2), np.float32)
        k = int(sr * 0.1)
        m = len(y) // k
        if m:
            X = np.fft.rfft(y[:m * k].reshape(m, k, 2), axis=1)
            K.append(((X.real ** 2 + X.imag ** 2).transpose(0, 2, 1) @ w).sum(1))
        z = np.concatenate([left, y]) if len(left) else y
        m = (len(z) - _N // 2) // (_N // 2) if len(z) >= _N else 0
        if m > 0:
            F = np.fft.rfft(np.lib.stride_tricks.sliding_window_view(z, _N, axis=0)[::_N // 2][:m].transpose(0, 2, 1) * win, axis=1)
            L, R = F[..., 0], F[..., 1]
            S.append(np.stack([(L.real ** 2 + L.imag ** 2) @ B, (R.real ** 2 + R.imag ** 2) @ B, (L.real * R.real + L.imag * R.imag) @ B], 1))
        left = z[m * (_N // 2):]
    P = max((t for t, _ in hits), default=0.0)
    if stop is not None and stop.is_set() or not K or not S or P < 1e-3:
        return None
    e = np.concatenate(K)
    got = Mesure(peak=float(20 * np.log10(P)))
    b = np.convolve(e, np.ones(4) / 4, "valid") if len(e) >= 4 else e
    lv = -0.691 + 10 * np.log10(b + _TINY)
    b = b[lv > -70]
    if not len(b):
        return None
    gate = -0.691 + _db(b.mean()) - 10
    b = b[-0.691 + 10 * np.log10(b + _TINY) > gate]
    got.lufs = -0.691 + _db(b.mean())
    st = np.convolve(e, np.ones(30) / 30, "valid") if len(e) >= 30 else e
    got.loud = -0.691 + _db(float(np.quantile(st, 0.95)))
    Q = np.concatenate(S)
    tot = Q[:, :2].sum((1, 2))
    D = Q[tot >= np.quantile(tot, 0.6)].sum(0)
    both = D[0] + D[1]
    got.bands = (10 * np.log10(both / max(both.sum(), _TINY) + 1e-6)).astype(np.float32)
    mid = (CENTERS > 200) & (CENTERS < 5000)
    for name, at in (("bass", LOW), ("mono", mid)):
        t = float(both[at].sum())
        setattr(got, name, max(0.0, -_db((t + 2 * float(D[2][at].sum())) / (2 * t + _TINY))) if t > 0 else 0.0)
    got.bass, got.mono = min(got.bass, 40.0), min(got.mono, 40.0)
    got.side = float(np.clip(_db(D[0].sum()) - _db(D[1].sum()), -40, 40))
    got.clips = round(float(sum(n for t, n in hits if t >= P * 0.9995) / max(long_ / sr, 1e-3)), 1)      # (le même plafond partout)
    return got


# ======================================================================================
# L'avis
# ======================================================================================
def usual(own: list[Mesure]) -> tuple[np.ndarray, float, int]:
    """À quoi comparer : tes morceaux du même style s'il y en a assez, sinon ceux du commerce. (courbe, volume, combien)"""
    ok = [m for m in own if m.lufs > -16]
    if len(ok) < 12:
        return USUAL, -5.2, 0
    return np.median([m.bands for m in ok], 0).astype(np.float32), float(np.median([m.loud for m in ok])), len(ok)


def judge(m: Mesure, quality: dict | None = None, ref: np.ndarray = USUAL, loud: float = -5.2) -> dict:
    """{verdict, checks: [{k, level, v, gain}]} ; `level` : 0 tout va bien, 1 à surveiller, 2 gênant. Les phrases sont dans l'interface."""
    low, air = m.low, m.air
    want, high = _sum(ref[LOW]), _sum(ref[AIR])
    gap = round(loud - m.loud, 1)

    def above(v: float, a: float, b: float) -> int:
        return 2 if v >= b else 1 if v >= a else 0
    checks = [{"k": "mono", "level": above(m.bass, 0.7, 2.0), "v": round(m.bass, 1)},
              {"k": "basses", "level": above(want - low, 4.2, 7.0) if low < want else above(low, -0.35, 9), "v": round(low - want, 1)},
              {"k": "volume", "level": 1 if gap >= 4 or m.loud > -2.6 else 0, "v": round(m.loud, 1), "gain": gap},
              {"k": "pointes", "level": above(m.peak, 3.5, 99), "v": round(m.peak, 1)},
              {"k": "coupe", "level": above(m.clips, 5, 60), "v": m.clips},
              {"k": "aigus", "level": above(abs(air - high), 6.5, 99), "v": round(air - high, 1)},
              {"k": "reste", "level": above(m.mono, 3.2, 6.0), "v": round(m.mono, 1)},
              {"k": "cote", "level": above(abs(m.side), 1.5, 4.0), "v": round(m.side, 1)}]
    v, kbps = (quality or {}).get("verdict", ""), int((quality or {}).get("kbps") or 0)
    checks.append({"k": "fichier", "level": 2 if v == "abîmée" or v in ("gonflée", "faible") and 0 < kbps <= 112 else 1 if v in ("gonflée", "faible") else 0, "v": v or "", "kbps": kbps})
    worst = max(c["level"] for c in checks)
    return {"verdict": VERDICTS[worst], "checks": checks}
