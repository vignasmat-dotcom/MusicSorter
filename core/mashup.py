"""Idées de mashups : deux morceaux qu'on peut jouer EN MÊME TEMPS.

Contrairement à un enchaînement, les deux morceaux se superposent : il faut la même tonalité
(ou une tonalité très proche) et un tempo presque identique. L'aperçu superpose les deux drops,
le second morceau étant mis au tempo du premier sans changer sa tonalité (comme le « Master
Tempo » / key lock des platines), et on ne garde les basses que d'un seul morceau.
"""
from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

import numpy as np

from . import media
from .djtools import camelot_parts, same_file
from .model import Track
from .textutil import norm, norm_keep_version

SR = 44100


# ======================================================================================
# Recherche des paires
# ======================================================================================
def key_match(c1: str, c2: str) -> tuple[float, str]:
    """Tonalités jouables ensemble : identiques, relatives (mêmes notes) ou voisines (±1)."""
    a, b = camelot_parts(c1), camelot_parts(c2)
    if not a or not b:
        return 0.0, ""
    (n1, l1), (n2, l2) = a, b
    d = (n2 - n1) % 12
    if l1 == l2 and d == 0:
        return 1.0, "même tonalité"
    if l1 != l2 and d == 0:
        return 0.9, "relative (mêmes notes)"
    if l1 == l2 and d in (1, 11):
        return 0.65, "voisine (" + ("+1" if d == 1 else "−1") + ")"
    return 0.0, ""



def tempo_gap(b1: float, b2: float) -> tuple[float, float]:
    """(écart en %, facteur) pour mettre b2 au tempo de b1, en acceptant le double / la moitié."""
    best = (math.inf, 1.0)
    for f in (1.0, 2.0, 0.5):
        pct = (b1 - b2 * f) / (b2 * f) * 100
        if abs(pct) < abs(best[0]):
            best = (pct, f)
    return best


def _song(t: Track) -> str:
    return norm(t.title or t.path.stem)


def same_song(a: Track, b: Track) -> bool:
    """Deux versions du même morceau (Extended / Radio Edit…) : pas un mashup."""
    if same_file(a, b):
        return True
    sa, sb = _song(a), _song(b)
    return bool(sa) and sa == sb



def _pool(tracks: list[Track]) -> list[Track]:
    """Morceaux utilisables (BPM + tonalité), un seul exemplaire de chaque morceau."""
    pool: list[Track] = []
    seen: dict = {}
    for t in tracks:
        if not t.bpm or not t.camelot or (t.is_video and not t.path.exists()):
            continue
        k = (norm(t.artist), norm_keep_version(t.title)) if t.title else str(t.path).lower()
        if k in seen:
            i = seen[k]
            if drop_time(pool[i]) is None and drop_time(t) is not None:
                pool[i] = t                               # garde celui dont le drop est connu
            continue
        seen[k] = len(pool)
        pool.append(t)
    return pool


def _key_matrix() -> np.ndarray:
    """Note de compatibilité (0..1) entre les 24 codes Camelot (index = (n-1)*2 + A/B)."""
    m = np.zeros((24, 24), np.float32)
    for i in range(24):
        for j in range(24):
            a = f"{i // 2 + 1}{'AB'[i % 2]}"
            b = f"{j // 2 + 1}{'AB'[j % 2]}"
            m[i, j] = key_match(a, b)[0]
    return m


_KEYS = None


def find_pairs(tracks: list[Track], max_pct: float = 4.0, same_style: bool = False,
               target: Track | None = None, limit: int = 400) -> list[dict]:
    """Meilleures paires, de la plus prometteuse à la moins bonne (calcul vectorisé : quelques
    dixièmes de seconde même pour des milliers de morceaux au même tempo).
    Chaque résultat : {"a", "b", "score", "key", "pct", "factor"} (b est mis au tempo de a)."""
    global _KEYS
    if _KEYS is None:
        _KEYS = _key_matrix()
    pool = _pool(tracks)
    n = len(pool)
    if n < 2:
        return []
    kid = np.empty(n, np.int16)
    for i, t in enumerate(pool):
        c = camelot_parts(t.camelot)
        kid[i] = (c[0] - 1) * 2 + (0 if c[1] == "A" else 1)
    bpm = np.array([float(t.bpm) for t in pool])
    en = np.array([int(t.energy or 0) for t in pool])
    songs: dict = {}
    song = np.array([songs.setdefault(_song(t), len(songs)) for t in pool])
    genres: dict = {}
    genre = np.array([genres.setdefault(t.genre or "", len(genres)) for t in pool])
    facs = np.array([1.0, 2.0, 0.5])
    try:
        rows = [pool.index(target)] if target is not None else range(n)
    except ValueError:
        rows = []
        target_t = target
        if target_t is not None and target_t.bpm and target_t.camelot:      # pas dans la liste
            pool.append(target_t)
            return find_pairs(pool, max_pct, same_style, target_t, limit)
    found_s, found_a, found_b, found_p, found_f = [], [], [], [], []
    for a in rows:
        b = np.arange(a + 1, n) if target is None else np.arange(n)
        if not b.size:
            continue
        ks = _KEYS[kid[a], kid[b]]
        bb = bpm[b][None, :] * facs[:, None]                    # 3 x m
        pct_all = (bpm[a] - bb) / bb * 100
        best = np.argmin(np.abs(pct_all), axis=0)
        pct = pct_all[best, np.arange(b.size)]
        ok = (ks > 0) & (np.abs(pct) <= max_pct) & (song[b] != song[a]) & (b != a)
        if same_style:
            ok &= genre[b] == genre[a]
        if not ok.any():
            continue
        b, ks, pct, best = b[ok], ks[ok], pct[ok], best[ok]
        ts = 1.0 - 0.7 * np.abs(pct) / max(max_pct, 0.1)
        ea, eb = en[a], en[b]
        ec = np.where((ea > 0) & (eb > 0), np.clip(1.0 - np.abs(ea - eb) / 4.0, 0.0, 1.0), 0.6)
        sc = 0.5 * ks + 0.35 * ts + 0.15 * ec
        if sc.size > limit:                                   # on ne garde que le meilleur de chaque ligne
            keep = np.argpartition(-sc, limit)[:limit]
            b, sc, pct, best = b[keep], sc[keep], pct[keep], best[keep]
        found_s.append(sc)
        found_a.append(np.full(b.size, a))
        found_b.append(b)
        found_p.append(pct)
        found_f.append(facs[best])
    if not found_s:
        return []
    S = np.concatenate(found_s)
    A = np.concatenate(found_a)
    B = np.concatenate(found_b)
    P = np.concatenate(found_p)
    F = np.concatenate(found_f)
    order = np.argsort(-S, kind="stable")[:limit]
    out = []
    for i in order:
        a, b = pool[int(A[i])], pool[int(B[i])]
        out.append({"a": a, "b": b, "score": float(S[i]), "key": key_match(a.camelot, b.camelot)[1],
                    "pct": float(P[i]), "factor": float(F[i])})
    return out


def stars(score: float) -> str:
    n = 5 if score >= 0.9 else 4 if score >= 0.8 else 3 if score >= 0.7 else 2 if score >= 0.6 else 1
    return "★" * n + "☆" * (5 - n)


# ======================================================================================
# Aperçu audio
# ======================================================================================
def _main_drop(cues) -> float | None:
    """Le drop qui suit le premier break (le « vrai » drop), sinon le premier drop."""
    from .structure import kind_of
    cs = sorted((c for c in cues or [] if kind_of(c) != "grid"), key=lambda c: c["pos"])
    seen_break = False
    first = None
    for c in cs:
        k = kind_of(c)
        if k in ("break", "build"):
            seen_break = True
        elif k == "drop":
            if seen_break:
                return float(c["pos"])
            if first is None:
                first = float(c["pos"])
    return first


def drop_time(t: Track) -> float | None:
    return _main_drop(t.cues)


def find_drop(t: Track) -> tuple[float, bool]:
    """(position du drop en secondes, position exacte ?). Les repères sont calculés si besoin."""
    d = drop_time(t)
    if d is not None:
        return d, True
    if t.bpm:
        try:
            from .structure import detect_file
            cues = detect_file(t.path, t.bpm)
            if cues and not t.cues:
                t.cues = cues
            d = _main_drop(cues)
            if d is not None:
                return d, True
            cues = [c for c in cues if c.get("kind") != "grid"]
            if cues:                         # pas de drop : le 2e repère tombe sur une phrase
                return float(cues[min(1, len(cues) - 1)]["pos"]), True
        except Exception:
            pass
    return max(0.0, (t.duration or 180) * 0.4), False


def _decode(path: Path, start: float, dur: float, tempo: float = 1.0) -> np.ndarray:
    """Extrait stéréo 44,1 kHz (float32), mis au tempo voulu sans changer la tonalité."""
    ff = media.ffmpeg_exe()
    if ff:
        cmd = [ff, "-v", "error", "-nostdin", "-ss", f"{max(0.0, start):.3f}", "-t", f"{dur:.3f}",
               "-i", str(path)]
        if abs(tempo - 1.0) > 1e-4:
            cmd += ["-af", f"atempo={tempo:.6f}"]
        cmd += ["-vn", "-f", "f32le", "-ac", "2", "-ar", str(SR), "pipe:1"]
        kwargs = {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}
        out = subprocess.run(cmd, capture_output=True, timeout=180, **kwargs).stdout
        data = np.frombuffer(out, dtype="<f4")
        return data[: data.size // 2 * 2].reshape(-1, 2).copy()
    import soundfile as sf                       # sans ffmpeg : le tempo change aussi la hauteur
    with sf.SoundFile(str(path)) as f:
        f.seek(int(max(0.0, start) * f.samplerate))
        y = f.read(int(dur * f.samplerate), dtype="float32", always_2d=True)
        sr = f.samplerate
    if y.shape[1] == 1:
        y = np.repeat(y, 2, axis=1)
    y = y[:, :2]
    n_out = int(len(y) * SR / sr / tempo)
    x_old = np.arange(len(y))
    x_new = np.linspace(0, len(y) - 1, max(1, n_out))
    return np.stack([np.interp(x_new, x_old, y[:, c]) for c in range(2)], axis=1).astype(np.float32)


def _highpass(y: np.ndarray, cutoff: float = 160.0) -> np.ndarray:
    """Coupe les basses (pour qu'une seule grosse caisse / basse reste)."""
    if not len(y):
        return y
    spec = np.fft.rfft(y, axis=0)
    freqs = np.fft.rfftfreq(len(y), 1 / SR)
    gain = np.clip((freqs - cutoff * 0.6) / (cutoff * 0.4), 0.0, 1.0)
    return np.fft.irfft(spec * gain[:, None], n=len(y), axis=0).astype(np.float32)


def render_preview(a: Track, b: Track, factor: float = 1.0, bars_before: int = 8, bars_after: int = 16,
                   bass: str = "a", progress=None) -> tuple[np.ndarray, int, dict]:
    """Superpose les drops de a et b (b au tempo de a). Renvoie (audio int16 stéréo, 44100, infos)."""
    say = progress or (lambda msg: None)
    if not a.bpm or not b.bpm:
        raise ValueError("tempo inconnu : lance l'analyse")
    bpm_b = b.bpm * factor
    ratio = a.bpm / bpm_b                         # vitesse appliquée à b
    say("Recherche des drops…")
    da, ok_a = find_drop(a)
    db, ok_b = find_drop(b)
    bar_a, bar_b = 240.0 / a.bpm, 240.0 / bpm_b
    pre = int(max(0, min(bars_before, da // bar_a, db // bar_b)))
    room_a = ((a.duration or da + bar_a * bars_after) - da) // bar_a
    room_b = ((b.duration or db + bar_b * bars_after) - db) // bar_b
    post = int(max(4, min(bars_after, room_a, room_b)))
    say("Préparation du premier morceau…")
    ya = _decode(a.path, da - pre * bar_a, (pre + post) * bar_a)
    say("Mise au tempo du second morceau…")
    yb = _decode(b.path, db - pre * bar_b, (pre + post) * bar_b, tempo=ratio)
    n = min(len(ya), len(yb))
    if n < SR:
        raise ValueError("extrait trop court ou fichier illisible")
    ya, yb = ya[:n], yb[:n]
    if bass == "a":
        yb = _highpass(yb)
    elif bass == "b":
        ya = _highpass(ya)
    # Volumes équilibrés (même niveau moyen), puis mixage sans saturation
    ra = float(np.sqrt(np.mean(ya ** 2))) or 1e-6
    rb = float(np.sqrt(np.mean(yb ** 2))) or 1e-6
    target = (ra + rb) / 2
    mix = ya * (target / ra) * 0.7 + yb * (target / rb) * 0.7
    fade_in, fade_out = int(0.2 * SR), int(min(2.0 * SR, n // 4))
    env = np.ones(n, np.float32)
    env[:fade_in] = np.linspace(0, 1, fade_in)
    env[n - fade_out:] = np.linspace(1, 0, fade_out)
    mix *= env[:, None]
    peak = float(np.abs(mix).max()) or 1.0
    if peak > 0.97:
        mix *= 0.97 / peak
    out = (mix * 32767).astype(np.int16)
    info = {"drop": pre * bar_a, "bars": pre + post, "ratio": ratio, "approx": not (ok_a and ok_b),
            "tempo_pct": (ratio - 1) * 100}
    return out, SR, info
