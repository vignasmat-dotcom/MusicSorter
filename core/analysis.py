"""Analyse audio : tonalité (clé musicale) et tempo (BPM).

Implémentation en numpy pur (pas de librosa/numba) pour une installation simple partout.
- Tonalité : chromagramme (énergie des 12 notes) comparé aux profils de Krumhansl-Kessler
  et de Temperley, avec correction de l'accordage (ex. musique accordée en 432 Hz).
- Tempo : flux spectral (détection des attaques) + autocorrélation, puis affinage sur
  plusieurs mesures pour une précision d'environ ±0,5 BPM.
"""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import keys, tonalite

ANALYSIS_SECONDS = 120      # durée analysée (au milieu du morceau)
TARGET_SR = 22050

# Profils tonaux (Do = indice 0)
_KK_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_KK_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
_TP_MAJOR = np.array([5.0, 2.0, 3.5, 2.0, 4.5, 4.0, 2.0, 4.5, 2.0, 3.5, 1.5, 4.0])
_TP_MINOR = np.array([5.0, 2.0, 3.5, 4.5, 2.0, 4.0, 2.0, 4.5, 3.5, 2.0, 1.5, 4.0])


class AnalysisError(Exception):
    pass


# ======================================================================================
# Décodage
# ======================================================================================
def _ffmpeg() -> str | None:
    from .media import ffmpeg_exe
    return ffmpeg_exe()


def _avg(y: np.ndarray, q: int) -> np.ndarray:
    """Moyenne par paquets de q échantillons (bien plus rapide que reshape().mean())."""
    n = len(y) // q * q
    if q <= 1:
        return y[:n]
    out = y[0:n:q].astype(np.float32, copy=True)
    for i in range(1, q):
        out += y[i:n:q]
    out *= 1.0 / q
    return out


def _decimate(y: np.ndarray, sr: int) -> tuple[np.ndarray, int]:
    """Réduit la fréquence d'échantillonnage vers ~22 kHz (moyenne par blocs + passe-bas)."""
    factor = int(round(sr / TARGET_SR))
    if factor <= 1:
        return y, sr
    return _avg(y, factor), sr // factor


def _half(block: np.ndarray, q: int) -> np.ndarray:
    """Stéréo -> mono, et q fois moins de points. Par petits paquets, qui tiennent dans la mémoire rapide du processeur."""
    if block.shape[1] != 2 or not block.flags.c_contiguous:
        y = _avg(_mono(block), q)
        return y if q > 1 else y.copy()
    n = len(block) // q
    out, w = np.empty(n, np.float32), np.full(2 * q, 0.5 / q, np.float32)
    for a in range(0, n, 16384):
        o = out[a:a + 16384]
        np.matmul(block[a * q:(a + len(o)) * q].reshape(len(o), 2 * q), w, out=o)
    return out


def _mono(block: np.ndarray) -> np.ndarray:
    if block.shape[1] == 1:
        return block[:, 0]
    if block.shape[1] == 2:
        return (block[:, 0] + block[:, 1]) * 0.5
    return block.mean(axis=1)


def resample(y: np.ndarray, sr: int, sr_out: int) -> np.ndarray:
    """Change la fréquence d'échantillonnage (moyenne par paquets, puis interpolation si besoin)."""
    if sr == sr_out:
        return y
    q = sr // sr_out
    if q >= 1 and sr == q * sr_out:
        return _avg(y, q)
    if q >= 2:
        y, sr = _avg(y, q), sr / q
    n = int(len(y) * sr_out / sr)
    return np.interp(np.arange(n) * (sr / sr_out), np.arange(len(y)), y).astype(np.float32)


LOW_SR = 11025              # le morceau à cette fréquence sert à la tonalité, à l'empreinte et au kick
LONG_TRACK = 20 * 60        # au-delà (mix de DJ…) : pas de décodage complet


def decode(path: Path, probe=None, stop: float = 0.0) -> tuple[np.ndarray, int]:
    """Morceau ENTIER en mono ~22 kHz, décodé une seule fois pour toutes les analyses (tonalité,
    BPM, énergie, repères, forme d'onde). `probe` (quality.Probe) reçoit au passage le son
    d'origine, à pleine résolution, pour juger la vraie qualité sans relire le fichier.
    `stop` : ne lire que jusque-là (en secondes)."""
    errors = []
    try:
        import soundfile as sf
        with sf.SoundFile(str(path)) as f:
            sr = f.samplerate
            q = max(1, int(round(sr / TARGET_SR)))
            if probe is not None:
                probe.start(sr, f.channels, f.frames)
            parts = []
            size = q * 131072
            room = np.empty((size, f.channels), np.float32)       # (toujours la même place : la mémoire n'est pas redemandée à chaque fois)
            while True:                          # (f.blocks() répète le dernier bloc d'un fichier coupé)
                b = f.read(out=room)
                if not len(b):
                    break
                if probe is not None:
                    probe.feed(b)
                parts.append(_half(b, q))
                if len(b) < size or stop and len(parts) * size >= stop * sr:
                    break
        if parts:
            return np.concatenate(parts), sr // q
    except Exception as e:
        errors.append(str(e))
    ff = _ffmpeg()
    if ff:
        cmd = [ff, "-v", "error", "-nostdin", "-i", str(path), "-vn", *(["-t", f"{stop:.1f}"] if stop else []), "-f", "f32le", "-ac", "2",
               "-ar", "44100", "pipe:1"]
        kwargs = {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **kwargs)
            if probe is not None:
                probe.start(44100, 2, 0)
            parts, size = [], 262144 * 8
            with proc:
                while True:
                    raw = proc.stdout.read(size)
                    raw = raw[:len(raw) // 16 * 16]
                    if not raw:
                        break
                    b = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
                    if probe is not None:
                        probe.feed(b)
                    parts.append(_half(b, 2))
            if parts:
                y = np.concatenate(parts)
                if y.size > TARGET_SR:
                    return y, TARGET_SR
        except Exception as e:
            errors.append(str(e))
    else:
        errors.append("ffmpeg introuvable")
    raise AnalysisError("Impossible de décoder l'audio (" + " / ".join(errors)[:200] + ")")


def decode_full(path: Path) -> tuple[np.ndarray, int]:
    return decode(path)


def middle_start(n: int, sr: int) -> int:
    total = n / sr
    return int(max(0.0, (total - min(ANALYSIS_SECONDS, total)) * 0.35) * sr)


def middle(y: np.ndarray, sr: int) -> np.ndarray:
    """Les ~2 minutes analysées (au milieu du morceau, comme load_audio)."""
    i = middle_start(len(y), sr)
    return y[i:i + int(min(ANALYSIS_SECONDS, len(y) / sr) * sr)]


def load_audio(path: Path, duration_hint: float = 0.0) -> tuple[np.ndarray, int]:
    """Charge ~2 minutes au milieu du morceau, en mono."""
    total = float(duration_hint or 0)
    span = ANALYSIS_SECONDS if not total else min(ANALYSIS_SECONDS, total)
    offset = max(0.0, (total - span) * 0.35) if total else 0.0

    errors = []
    try:
        import soundfile as sf
        with sf.SoundFile(str(path)) as f:
            sr = f.samplerate
            if f.seekable() and offset:
                f.seek(int(offset * sr))
            data = f.read(int(span * sr), dtype="float32", always_2d=True)
        if data.size:
            return _decimate(_mono(data), sr)
    except Exception as e:     # format non géré par libsndfile (ex. M4A) -> ffmpeg
        errors.append(str(e))

    ff = _ffmpeg()
    if ff:
        cmd = [ff, "-v", "error", "-nostdin", "-ss", f"{offset:.2f}", "-t", f"{span:.2f}",
               "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(TARGET_SR), "pipe:1"]
        kwargs = {}
        if sys.platform.startswith("win"):
            kwargs["creationflags"] = 0x08000000   # CREATE_NO_WINDOW
        try:
            out = subprocess.run(cmd, capture_output=True, timeout=180, **kwargs).stdout
            y = np.frombuffer(out, dtype="<f4").astype(np.float32)
            if y.size > TARGET_SR:
                return y, TARGET_SR
        except Exception as e:
            errors.append(str(e))
    else:
        errors.append("ffmpeg introuvable")
    raise AnalysisError("Impossible de décoder l'audio (" + " / ".join(errors)[:200] + ")")


# ======================================================================================
# Outils spectraux
# ======================================================================================
_WINDOWS: dict[int, np.ndarray] = {}


def _frames_stft(y: np.ndarray, n_fft: int, hop: int, chunk: int = 256):
    """Génère les spectres d'amplitude par paquets (économise la mémoire)."""
    if len(y) < n_fft:
        y = np.pad(y, (0, n_fft - len(y)))
    win = _WINDOWS.get(n_fft)
    if win is None:
        win = _WINDOWS[n_fft] = np.hanning(n_fft).astype(np.float32)
    n_frames = 1 + (len(y) - n_fft) // hop
    for start in range(0, n_frames, chunk):
        idx = np.arange(start, min(start + chunk, n_frames))
        frames = np.lib.stride_tricks.as_strided(
            y[idx[0] * hop:],
            shape=(len(idx), n_fft),
            strides=(y.strides[0] * hop, y.strides[0]),
            writeable=False,
        )
        yield np.abs(np.fft.rfft(frames * win, axis=1)).astype(np.float32)


# ======================================================================================
# Tonalité
# ======================================================================================
_PITCHES = np.arange(24, 109)            # Do1 .. Do8 (numéros MIDI)
_HARMONICS = ((2, 12), (3, 19), (4, 24), (5, 28), (6, 31))   # (rang, écart en demi-tons)
_BASS_LIMIT = 52                         # en dessous de Mi3 : registre de basse
_BASS_WEIGHT = 0.5


def _chroma(y: np.ndarray, sr: int) -> np.ndarray:
    n_fft = 8192 if sr <= 24000 else 16384
    hop = n_fft // 2
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    sel = (freqs >= 50) & (freqs <= 2100)
    f = freqs[sel]
    midi = 69 + 12 * np.log2(f / 440.0)

    spectra = [S[:, sel] for S in _frames_stft(y, n_fft, hop)]
    S = np.concatenate(spectra, axis=0) if spectra else np.zeros((0, sel.sum()), np.float32)
    if not len(S):
        raise AnalysisError("Audio trop court")
    # Compression douce : une compression forte gonfle les harmoniques (erreurs d'une quinte)
    S = np.log1p(S * (10.0 / (S.max() + 1e-9)))

    # Accordage : moyenne circulaire de l'écart au demi-ton des pics (gère le 432 Hz, etc.)
    peaks = (S[:, 1:-1] > S[:, :-2]) & (S[:, 1:-1] > S[:, 2:])
    w = np.where(peaks, S[:, 1:-1], 0).sum(axis=0)
    dev = midi[1:-1] - np.round(midi[1:-1])
    z = np.sum(w * np.exp(2j * np.pi * dev))
    tuning = float(np.angle(z) / (2 * np.pi)) if abs(z) > 0 else 0.0

    # Spectre au demi-ton près (une colonne par note)
    d = (midi - tuning)[None, :] - _PITCHES[:, None]
    W = np.where(np.abs(d) < 0.5, np.cos(np.pi * d) ** 2, 0.0).astype(np.float32)
    X = (S @ W.T).astype(np.float64)                    # (trames, notes)

    # Suppression des harmoniques : l'octave, la quinte (3e harmonique), ... d'une note grave
    # ne doivent pas compter comme des notes jouées
    n_p = X.shape[1]
    for i in range(n_p):
        base = X[:, i]
        if not base.any():
            continue
        for h, st in _HARMONICS:
            j = i + st
            if j < n_p:
                X[:, j] = np.maximum(0.0, X[:, j] - (0.8 ** (h - 1)) * base)

    C = np.zeros((X.shape[0], 12))
    B = np.zeros((X.shape[0], 12))
    for i, p in enumerate(_PITCHES):
        C[:, p % 12] += X[:, i]
        if p < _BASS_LIMIT:
            B[:, p % 12] += X[:, i]

    energy = C.sum(axis=1)
    if not np.any(energy > 0):
        raise AnalysisError("Pas assez de contenu musical")
    keep = energy > 0.1 * np.median(energy[energy > 0])
    C, B = C[keep], B[keep]
    C = C / (np.linalg.norm(C, axis=1, keepdims=True) + 1e-9)
    B = B / (np.linalg.norm(B, axis=1, keepdims=True) + 1e-9)
    # La basse indique souvent la tonique : aide à séparer La mineur / Do majeur
    return C.mean(axis=0) + _BASS_WEIGHT * B.mean(axis=0)


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    a = a - a.mean()
    b = b - b.mean()
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def key_from_chroma(chroma: np.ndarray) -> tuple[int, bool, float]:
    scores = []
    for pc in range(12):
        for minor, kk, tp in ((False, _KK_MAJOR, _TP_MAJOR), (True, _KK_MINOR, _TP_MINOR)):
            s = 0.5 * _corr(chroma, np.roll(kk, pc)) + 0.5 * _corr(chroma, np.roll(tp, pc))
            scores.append((s, pc, minor))
    scores.sort(reverse=True)
    best, second = scores[0], scores[1]
    confidence = max(0.0, min(1.0, best[0])) * max(0.0, min(1.0, (best[0] - second[0]) / 0.1))
    return best[1], best[2], confidence


# ======================================================================================
# Une seule passe de spectres pour tout : tempo, énergie, repères, forme d'onde en couleurs
# ======================================================================================
@dataclass
class Features:
    sr: int
    fps: float                 # trames par seconde (256 échantillons)
    peak: float
    full: np.ndarray           # attaques, toute la bande
    bass: np.ndarray           # attaques dans le grave (< 200 Hz)
    kick: np.ndarray           # attaques de la grosse caisse (35-160 Hz)
    bands: np.ndarray          # énergie : 35-160, 160-600, 600-2500, 2500-5500 Hz
    high: np.ndarray           # énergie au-dessus de 5500 Hz
    total: np.ndarray          # énergie totale
    bright: np.ndarray         # énergie au-dessus de 2000 Hz
    punch: np.ndarray          # énergie 60-200 Hz : le « coup » de la grosse caisse


BANDS = ((35, 160), (160, 600), (600, 2500), (2500, 5500))
_N, _HOP = 1024, 256


def features(y: np.ndarray, sr: int, chunk: int = 512) -> Features:
    """Spectres du morceau entier (22 kHz), lus une fois : tout le reste s'en sert."""
    peak = float(np.max(np.abs(y))) or 1.0
    freqs = np.fft.rfftfreq(_N, 1.0 / sr)
    M = np.zeros((len(freqs), 8), np.float32)
    for k, (lo, hi) in enumerate(BANDS):
        M[(freqs >= lo) & (freqs < hi), k] = 1.0
    M[freqs >= 5500, 4] = 1.0
    M[:, 5] = 1.0
    M[freqs >= 2000, 6] = 1.0
    M[(freqs >= 60) & (freqs < 200), 7] = 1.0
    n_low = int(np.count_nonzero(freqs <= 200))
    kb = np.nonzero(M[:, 0])[0]
    k0, k1 = int(kb[0]), int(kb[-1]) + 1
    full, bass, kick, en = [], [], [], []
    prev = prev_k = None
    scale = np.float32(1.0 / peak)
    for S in _frames_stft(y, _N, _HOP, chunk=chunk):
        S *= scale
        en.append((S * S) @ M)
        lb = np.log1p(S[:, k0:k1] * np.float32(25.0))
        L = np.log1p(S * np.float32(100.0))
        if prev is None:
            prev, prev_k = L[0], lb[0]
        d = np.empty_like(L)
        d[0] = L[0] - prev
        np.subtract(L[1:], L[:-1], out=d[1:])
        np.maximum(d, 0, out=d)
        full.append(d.sum(axis=1))
        bass.append(d[:, :n_low].sum(axis=1))
        dk = np.empty_like(lb)
        dk[0] = lb[0] - prev_k
        np.subtract(lb[1:], lb[:-1], out=dk[1:])
        np.maximum(dk, 0, out=dk)
        kick.append(dk.sum(axis=1))
        prev, prev_k = L[-1].copy(), lb[-1].copy()
    E = np.concatenate(en).astype(np.float64)
    return Features(sr, sr / _HOP, peak, np.concatenate(full).astype(np.float64),
                    np.concatenate(bass).astype(np.float64), np.concatenate(kick).astype(np.float64),
                    E[:, :4], E[:, 4], E[:, 5], E[:, 6], E[:, 7])


# ======================================================================================
# Tempo
# ======================================================================================
def _flux(y: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray, float]:
    """Flux spectral (attaques) sur toute la bande et dans le grave (< 200 Hz, grosse caisse)."""
    n_fft = 1024 if sr <= 24000 else 2048
    hop = n_fft // 4
    low = np.fft.rfftfreq(n_fft, 1.0 / sr) <= 200
    full, bass = [], []
    prev = None
    for S in _frames_stft(y, n_fft, hop):
        L = np.log1p(S * 100.0)
        if prev is not None:
            d = np.maximum(0, np.diff(np.vstack([prev[None, :], L]), axis=0))
        else:
            d = np.vstack([np.zeros((1, L.shape[1]), L.dtype), np.maximum(0, np.diff(L, axis=0))])
        full.append(d.sum(axis=1))
        bass.append(d[:, low].sum(axis=1))
        prev = L[-1]
    return (np.concatenate(full).astype(np.float64), np.concatenate(bass).astype(np.float64),
            sr / hop)


def _detrend(env: np.ndarray, fps: float) -> np.ndarray:
    k = max(1, int(fps * 0.5))                       # retire la tendance lente (~0,5 s)
    return np.maximum(0, env - np.convolve(env, np.ones(k) / k, mode="same"))


def _peak_interp(ac: np.ndarray, i: int) -> float:
    """La place exacte d'un sommet, entre deux trames. Sans vrai sommet (nappe, voix seule), la parabole partirait n'importe où :
    on reste à une trame près."""
    if 0 < i < len(ac) - 1:
        a, b, c = ac[i - 1], ac[i], ac[i + 1]
        denom = a - 2 * b + c
        if denom < 0:
            return i + float(min(1.0, max(-1.0, 0.5 * (a - c) / denom)))
    return float(i)


def _pulse(y: np.ndarray, sr: int, feats: Features | None):
    """Répétition des attaques à chaque décalage (autocorrélation) : (ac, attaques graves, trames/s)."""
    full, bass, fps = (feats.full, feats.bass, feats.fps) if feats is not None else _flux(y, sr)
    full, bass_env = _detrend(full, fps), _detrend(bass, fps)
    env = full / (full.std() + 1e-9) + 2.0 * bass_env / (bass_env.std() + 1e-9)
    if len(env) < fps * 8 or env.std() == 0:
        return None, bass_env, fps
    env = env - env.mean()
    n = len(env)
    spec = np.fft.rfft(env, 2 * n)
    ac = np.fft.irfft(spec * np.conj(spec))[:n]
    ac /= ac[0] + 1e-12
    return ac, bass_env, fps


def wrong_tempo(y: np.ndarray, sr: int, feats: Features | None, known: float, found: float) -> bool:
    """Le BPM écrit dans le fichier est-il faux ? (104 noté pour un morceau à 138). Une moitié ou un
    double n'est pas une erreur ici : le style tranchera."""
    if not known or not found or any(abs(found / known / r - 1) < 0.015 for r in (0.5, 1, 2)):
        return False
    ac, _b, fps = _pulse(y, sr, feats)
    if ac is None:
        return False

    def support(bpm: float) -> float:
        lag = 60 * fps / bpm
        return float(np.mean([_lag_ac(ac, lag * k) for k in (1, 2, 4, 8) if lag * k < len(ac) - 2] or [0]))
    return support(found) > support(known) + 0.08


def tempo(y: np.ndarray, sr: int, feats: Features | None = None) -> float:
    ac, bass_env, fps = _pulse(y, sr, feats)
    if ac is None:
        return 0.0
    n = len(ac)

    lag_min = int(fps * 60 / 220)
    lag_max = min(n - 1, int(fps * 60 / 50))
    lags = np.arange(lag_min, lag_max + 1)
    bpms = 60 * fps / lags
    # A priori : les tempos proches de 120 BPM sont les plus fréquents
    prior = np.exp(-0.5 * (np.log2(bpms / 120.0) / 0.9) ** 2)
    score = ac[lags] * prior
    i = int(lags[int(np.argmax(score))])
    period = _peak_interp(ac, i)

    # Affinage : cherche le pic près de k périodes (meilleure précision relative)
    for k in (8, 4, 2):
        target = period * k
        lo, hi = int(target * 0.97), int(target * 1.03) + 1
        if hi < n - 1 and hi - lo >= 2:
            j = lo + int(np.argmax(ac[lo:hi]))
            refined = _peak_interp(ac, j) / k
            if abs(refined - period) / period < 0.03:
                period = refined
                break
    bpm = 60 * fps / period if period > 0 else 0.0
    if not 1 < bpm < 1e6:
        return 0.0
    while bpm < 70:
        bpm *= 2
    while bpm > 190:
        bpm /= 2
    if bpm < 100 and bpm * 2 <= 200 and _kick_every_half(bass_env, fps, bpm):
        bpm *= 2                      # hardcore à 170 lu à 85 : la grosse caisse tombe aussi entre deux
    return round(float(bpm), 1)


def _lag_ac(ac: np.ndarray, lag: float) -> float:
    """Force de la répétition autour d'un décalage (à une trame près)."""
    i = int(round(lag))
    return float(ac[max(1, i - 1):i + 2].max()) if i + 2 < len(ac) else 0.0


def _kick_every_half(bass_env: np.ndarray, fps: float, bpm: float) -> bool:
    """Vrai si la grosse caisse frappe aussi au milieu de chaque temps trouvé : le vrai tempo
    est alors le double (hardcore, uptempo, drum & bass lus à moitié). Les morceaux lents
    (rap, ballades) ont des grosses caisses irrégulières : ils ne passent pas le test."""
    env = bass_env - bass_env.mean()
    n = len(env)
    if n < fps * 8:
        return False
    spec = np.fft.rfft(env, 2 * n)
    ac = np.fft.irfft(spec * np.conj(spec))[:n]
    ac /= ac[0] + 1e-12
    period = 60 * fps / bpm
    full, half, quarter = _lag_ac(ac, period), _lag_ac(ac, period / 2), _lag_ac(ac, period / 4)
    if not (full >= 0.3 and half >= 0.82 * full and quarter < 0.4 * half):
        return False
    # et les attaques du grave entre deux temps sont aussi fortes que sur les temps
    pos = np.maximum(bass_env, 0)
    idx = np.arange(n)
    k = np.arange(max(1, int((n - 1) / period) - 1))
    phases = np.arange(0, period, 0.5)
    s = np.interp(phases[:, None] + k[None, :] * period, idx, pos).mean(axis=1)
    i = int(np.argmax(s))
    mid = float(np.interp(phases[i] + period / 2 + k * period, idx, pos).mean())
    return s[i] > 0 and mid >= 0.8 * float(s[i])


# ======================================================================================
# Énergie (1..10, approximative)
# ======================================================================================
def energy_level(y_raw: np.ndarray, y: np.ndarray, sr: int, bpm: float,
                 feats: Features | None = None, start: int = 0) -> int:
    """Indice d'énergie inspiré de Mixed In Key : volume perçu, densité d'attaques,
    brillance (aigus) et tempo. Approximatif : sert surtout à colorer/trier."""
    blk = int(sr * 0.5)
    n = len(y_raw) // blk
    if n < 4:
        return 0
    rms = np.sqrt(np.mean(y_raw[:n * blk].reshape(n, blk) ** 2, axis=1))
    db = np.sort(20 * np.log10(rms + 1e-9))
    loud = float(np.mean(db[int(n * 0.4):]))                # partie la plus forte du morceau
    L = np.clip((loud + 30) / 22, 0, 1)                      # -30 dBFS -> 0 ; -8 dBFS -> 1

    if feats is not None:                                   # mêmes trames que le tempo
        i0, i1 = start // _HOP, (start + len(y)) // _HOP
        full, fps = feats.full[i0:i1], feats.fps
    else:
        full, _, fps = _flux(y, sr)
    env = _detrend(full, fps)
    # Seuil absolu : une nappe sans percussion ne produit presque aucune vraie attaque
    thr = max(150.0, 0.3 * float(np.percentile(env, 99))) if env.size else 0
    peaks = (env[1:-1] > env[:-2]) & (env[1:-1] >= env[2:]) & (env[1:-1] > thr)
    rate = peaks.sum() / (len(env) / fps) if len(env) else 0
    D = np.clip(np.log2(max(rate, 0.25) / 0.75) / np.log2(8 / 0.75), 0, 1)   # attaques/s
    rhythmic = rate >= 0.8

    if feats is not None:
        bright = float(feats.bright[i0:i1].sum() / (feats.total[i0:i1].sum() + 1e-12))
    else:
        n_fft = 2048 if sr > 24000 else 1024
        power = np.zeros(n_fft // 2 + 1)
        for S in _frames_stft(y, n_fft, n_fft):
            power += (S.astype(np.float64) ** 2).sum(axis=0)
        freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
        bright = power[freqs >= 2000].sum() / (power.sum() + 1e-12)
    B = np.clip((bright - 0.02) / 0.25, 0, 1)

    # Le tempo ne compte que si le rythme est franc (le BPM d'une nappe n'a pas de sens)
    T = np.clip((bpm - 80) / 60, 0, 1) if (bpm and rhythmic) else 0.0
    raw = 0.45 * L + 0.25 * D + 0.15 * B + 0.15 * T
    return int(np.clip(round(1 + 9 * raw), 1, 10))


def loudness(feats: Features) -> float:
    """Volume ressenti (dB) des passages pleins : sert à enchaîner deux morceaux au même niveau.
    Les graves extrêmes comptent moins, les médiums plus (comme l'oreille)."""
    p = 0.35 * feats.bands[:, 0] + feats.bands[:, 1] + 1.3 * feats.bands[:, 2] + 1.6 * feats.bands[:, 3] + feats.high
    k = max(1, int(feats.fps * 0.4))
    n = len(p) // k
    if n < 5:
        return 0.0
    m = np.sort(p[:n * k].reshape(n, k).mean(axis=1))[int(n * 0.5):]
    ref = (_N * 0.5) ** 2 * 0.5                         # énergie d'une sinusoïde pleine échelle (fenêtre de Hann)
    return round(float(10 * np.log10(m.mean() * feats.peak ** 2 / ref + 1e-12)), 2)


# ======================================================================================
# Point d'entrée
# ======================================================================================
def analyze(path: Path, duration_hint: float = 0.0, want_key: bool = True,
            want_bpm: bool = True, want_energy: bool = False, known_bpm: float = 0.0,
            audio: tuple[np.ndarray, int] | None = None, feats: Features | None = None, low: np.ndarray | None = None) -> dict:
    """`audio` : morceau déjà décodé (decode) ; sinon seul le milieu est lu. `feats` : spectres
    déjà calculés (features). `low` : le même son à 11 025 Hz."""
    whole, start = None, 0
    if audio is not None:
        y, sr = middle(*audio), audio[1]
        whole, start = audio[0], middle_start(len(audio[0]), audio[1])
        if feats is None and (want_bpm or want_energy) and whole.size >= sr * 20:
            feats = features(whole, sr)
    else:
        y, sr = load_audio(path, duration_hint)
    if y.size < sr * 5:
        raise AnalysisError("Audio trop court pour être analysé")
    peak = float(np.max(np.abs(y)))
    if peak < 1e-4:
        raise AnalysisError("Silence")
    y_raw = y
    y = (y / peak).astype(np.float32)
    out: dict = {}
    if want_key:
        if tonalite.available():
            pc, minor, conf = tonalite.listen(low if low is not None else resample(whole if whole is not None else y, sr, tonalite.SR))
            out["kv"] = tonalite.VERSION
        else:
            pc, minor, conf = key_from_chroma(_chroma(y, sr))
        out["key"] = keys.name(pc, minor)
        out["camelot"] = keys.camelot(pc, minor)
        out["key_confidence"] = round(conf, 2)
    if want_bpm:
        # Tout le morceau quand il est décodé : le milieu tombe parfois dans un break sans
        # grosse caisse (BPM à moitié ou aux 2/3)
        out["bpm"] = out["bpm_measured"] = tempo(y, sr, feats)
    elif known_bpm and feats is not None:                # le BPM écrit dans le fichier est vérifié
        out["bpm_measured"] = b = tempo(y, sr, feats)
        if wrong_tempo(y, sr, feats, known_bpm, b):
            out["bpm"], out["bpm_was"] = b, known_bpm
    if want_energy:
        out["energy"] = energy_level(y_raw, y, sr, out.get("bpm") or known_bpm, feats, start)
    return out
