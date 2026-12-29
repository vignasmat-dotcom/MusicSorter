"""Moteur de mix : essayer une transition entre deux morceaux, et AutoMix (un set entier, joué avec de
vraies transitions).

Chaque morceau a sa grille de temps précise (à ~2 ms près) et ses sections (intro, drops, outro).
Le morceau qui entre est étiré au tempo de celui qui sort sans changer sa hauteur (comme « Master
Tempo »), calé sur les mesures et les phrases, les basses sont échangées au milieu, puis il revient
doucement à son propre tempo. Le résultat est un fichier audio « virtuel » : ses morceaux sont
calculés au moment où on les écoute."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import analysis, calme, memo, structure, voix

SR = 44100
GRID_VERSION = 5
STRETCH_MAX = 0.085                # au-delà de ±8,5 %, on n'étire pas : transition en écho
RAMP_BARS = 16                     # retour au tempo d'origine après la transition
KINDS = ("auto", "fondu", "drop", "echo")
KIND_LABELS = {"auto": "Automatique", "fondu": "Fondu avec échange des basses", "drop": "Coupe sur le drop",
               "echo": "Écho et départ"}


class Outdated(Exception):
    """Un calcul devenu inutile."""


class MixError(Exception):
    pass


# ======================================================================================
# Grille de temps précise
# ======================================================================================
@dataclass
class Deck:
    """Un morceau prêt à être mixé."""
    path: Path
    uid: int = 0
    artist: str = ""
    title: str = ""
    genre: str = ""
    camelot: str = ""
    energy: int = 0
    duration: float = 0.0
    loudness: float = 0.0
    period: float = 0.5             # durée d'un temps (s)
    t0: float = 0.0                 # premier temps d'une mesure (s)
    drift: list = field(default_factory=list)      # [(n° de temps, écart en s)] si le tempo bouge
    cues: list = field(default_factory=list)       # [(sorte, mesure)]
    first: int = 0                  # première et dernière mesures sonores
    last: int = 0
    pulse: bool = True              # False : pas de tempo franc (on ne cale pas sur les temps)
    voice: list | None = None       # passages chantés [[début, fin]…] (None : pas encore écouté)

    @property
    def bpm(self) -> float:
        return 60.0 / self.period

    def beat(self, n):
        """Position (s) du temps n° n (n peut être un tableau)."""
        t = self.t0 + np.asarray(n, float) * self.period
        if self.drift:
            xs, ys = zip(*self.drift)
            t = t + np.interp(np.asarray(n, float), xs, ys)
        return t

    def bar(self, b) -> float:
        return float(self.beat(4.0 * b))

    def bar_at(self, t: float) -> float:
        return (t - self.t0) / (4 * self.period)

    def cue_bars(self, *kinds) -> list[int]:
        return [b for k, b in self.cues if k in kinds]


def _attack(y: np.ndarray, sr: int, times: np.ndarray) -> tuple[float, float] | None:
    """(décalage en s entre `times` et la vraie attaque de la grosse caisse, netteté). De nombreux
    temps sont superposés ; l'attaque est la montée la plus franche en décibels (la basse qui suit la
    grosse caisse est souvent plus forte qu'elle, mais monte beaucoup moins d'un coup)."""
    a, b = int(0.055 * sr), int(0.075 * sr)
    i = np.round(times * sr).astype(np.int64)
    i = i[(i > a) & (i < len(y) - b)]
    if len(i) < 8:
        return None
    seg = y[i[:, None] + np.arange(-a, b)[None, :]] ** 2
    k = max(2, int(0.002 * sr))
    env = np.convolve(seg.mean(axis=0), np.ones(k) / k, mode="valid")
    x0 = k / 2 - a
    top = float(env.max())
    if top <= 0:
        return None
    L = 10 * np.log10(env / top + 1e-4)
    d = max(2, int(0.004 * sr))
    rise = L[2 * d:] - L[:-2 * d]                              # montée sur 8 ms
    late = np.sqrt(env[2 * d:] / top)
    score = rise * late
    j = int(np.argmax(score))
    if rise[j] < 3.0:
        return None                                            # pas d'attaque nette ici
    lo, hi = L[j], L[j + 2 * d]
    seg2 = L[j:j + 2 * d + 1]
    m = int(np.argmax(seg2 >= lo + 0.5 * (hi - lo)))
    return (x0 + j + m) / sr, float(score[j])


def _cluster(o: np.ndarray, w: np.ndarray, tol: float = 0.0035) -> tuple[float, float]:
    """(poids du plus gros paquet de décalages identiques, sa position). Parmi les paquets presque
    aussi gros, le plus tôt : c'est lui le début de la grosse caisse."""
    near = np.abs(o[:, None] - o[None, :]) <= tol
    tot = near @ w
    best = float(tot.max())
    i = int(np.argmin(np.where(tot >= 0.5 * best, o, 9e9)))
    m = near[i]
    c = float((o[m] * w[m]).sum() / w[m].sum())
    m = np.abs(o - c) <= tol
    return best, float((o[m] * w[m]).sum() / w[m].sum()) if m.any() else c


def fine_grid(y: np.ndarray, sr: int, t0: float, period: float) -> tuple[float, float, list, bool]:
    """Précise la grille sur tout le morceau. Renvoie (t0, durée d'un temps, dérive, netteté)."""
    for _ in range(4):                                    # la fenêtre d'écoute suit la grille corrigée
        t1, period, drift, ok = _fine_pass(y, sr, t0, period)
        moved, t0 = abs(t1 - t0), t1
        if moved < 0.003 or drift:
            break
    return t0, period, drift, ok


def _fine_pass(y: np.ndarray, sr: int, t0: float, period: float) -> tuple[float, float, list, bool]:
    """Un morceau électro a presque toujours un tempo rond et constant : on le vérifie sur les attaques."""
    bpm = 60.0 / period
    base = 60.0 / round(bpm) if abs(bpm - round(bpm)) < 0.12 else period
    n = int((len(y) / sr - t0) / base)
    step = 16
    pts = []
    for a in range(0, n - step // 2, step):
        k = np.arange(a, min(a + step, n))
        r = _attack(y, sr, t0 + k * base)
        if r is not None:                                 # l'intro et l'outro comptent plus : c'est là qu'on mixe
            pts.append((k.mean(), r[0], r[1] * (1.5 if a < 0.2 * n or a > 0.8 * n else 1.0)))
    if len(pts) < 4:
        return t0, period, [], bool(pts)
    x, o, w = (np.array(c) for c in zip(*pts))
    b0 = 60.0 / base
    best = None
    for b in np.arange(b0 - 0.32, b0 + 0.3201, 0.005):
        p = 60.0 / b
        weight, pos = _cluster(o - x * (p - base), w)
        if best is None or weight > best[0]:
            best = (weight, p, pos)
    for b in 60.0 / best[1] + np.arange(-0.005, 0.0051, 0.001):
        p = 60.0 / b
        weight, pos = _cluster(o - x * (p - base), w)
        if weight > best[0]:
            best = (weight, p, pos)
    for q in (1, 2):                                      # tempo rond (128 ou 127,5) : préféré s'il colle aussi bien
        v = round(60.0 / best[1] * q) / q
        if abs(v - 60.0 / best[1]) < 0.06:
            weight, pos = _cluster(o - x * (60.0 / v - base), w)
            if weight >= 0.7 * best[0]:
                best = (weight, 60.0 / v, pos)
                break
    weight, p, pos = best
    drift = []
    if weight < 0.3 * w.sum() and len(x) >= 6:            # tempo qui bouge (vrai batteur) : on suit les écarts
        r = o - x * (p - base) - pos
        smooth = np.abs(np.diff(r)) < 0.007
        if smooth.mean() > 0.6 and np.ptp(r) > 0.015:
            r = np.convolve(np.pad(r, 1, mode="edge"), [0.25, 0.5, 0.25], mode="valid")
            drift = [(float(i), float(v)) for i, v in zip(x, r)]
    return t0 + pos, p, drift, True


def prepare(t, audio=None, feats=None, wanted=lambda: True) -> Deck:
    """Morceau -> Deck. La grille est gardée en mémoire (calculée une seule fois par morceau).
    `wanted()` devient faux si ce calage ne sert plus à rien (on a changé d'avis entre-temps)."""
    path = Path(t.path)
    akey = memo.audio_key(path)
    m = memo.get(akey).get("mix") or {}
    if m.get("v") != GRID_VERSION:
        with _LISTEN:
            m = memo.get(akey).get("mix") or {}            # calé par une autre demande pendant l'attente ?
            if m.get("v") != GRID_VERSION:
                if not wanted():
                    raise Outdated
                m = _grid(t, path, akey, audio, feats)
    return Deck(path=path, uid=getattr(t, "uid", 0), artist=getattr(t, "artist", ""), title=getattr(t, "title", "") or path.stem,
                genre=getattr(t, "genre", ""), camelot=getattr(t, "camelot", "") or "", energy=getattr(t, "energy", 0) or 0,
                duration=float(m["dur"]), loudness=float(m.get("loud") or 0), period=float(m["period"]), t0=float(m["t0"]),
                drift=[tuple(x) for x in m.get("drift") or []], cues=[tuple(c) for c in m.get("cues") or []],
                first=int(m["first"]), last=int(m["last"]), pulse=bool(m.get("pulse")), voice=voix.unpack(getattr(t, "voice", "")))


def _grid(t, path: Path, akey: str, audio, feats) -> dict:
    if audio is None:
        audio = analysis.decode(path)
    y, sr = audio
    if feats is None:
        feats = analysis.features(y, sr)
    bpm = float(getattr(t, "bpm", 0) or 0) or analysis.tempo(y, sr, feats)
    cues = structure.detect_audio(y, sr, bpm, feats) if bpm else []
    g = structure.grid_of(cues)
    if not g and bpm:                                  # BPM du fichier faux ? on mesure
        b2 = analysis.tempo(y, sr, feats)
        if b2 and abs(b2 - bpm) > 0.5:
            cues = structure.detect_audio(y, sr, b2, feats)
            g, bpm = structure.grid_of(cues), b2
    m = {"v": GRID_VERSION, "dur": round(len(y) / sr, 2), "loud": analysis.loudness(feats), "pulse": bool(g)}
    if g:
        period = 60.0 / float(g["bpm"])
        t0 = float(g["pos"]) + ((1 - int(g.get("beat") or 1)) % 4) * period
        t0, period, drift, _ok = fine_grid(y, sr, t0, period)
        while t0 - 4 * period > -0.05:
            t0 -= 4 * period
        while t0 < -0.05:
            t0 += 4 * period
        # mesures sonores
        k = int(sr * period * 4)
        nb = max(1, int((len(y) / sr - t0) / (4 * period)))
        lev = []
        for b in range(nb):
            i = max(0, int((t0 + 4 * b * period) * sr))
            seg = y[i:i + k]
            lev.append(float(np.sqrt((seg ** 2).mean())) if len(seg) else 0.0)
        lev = np.array(lev)
        loud = np.nonzero(lev > 10 ** (-32 / 20) * max(1e-9, np.percentile(lev, 90)))[0]
        m.update(t0=round(t0, 5), period=round(period, 8), drift=[(round(a, 1), round(b, 5)) for a, b in drift],
                 first=int(loud[0]) if len(loud) else 0, last=int(loud[-1]) if len(loud) else nb - 1,
                 cues=[(structure.kind_of(c), int(round((float(c["pos"]) - t0) / (4 * period))))
                       for c in cues if structure.kind_of(c) in structure.KINDS])
    else:
        m.update(t0=0.0, period=60.0 / (bpm or 120.0), first=0, last=int(len(y) / sr / (240.0 / (bpm or 120.0))) - 1, cues=[])
    memo.put(akey, mix=m)
    return m


# ======================================================================================
# Lecture des fichiers à 44,1 kHz stéréo
# ======================================================================================
_tmp_dir: str | None = None
_tmp_lock = threading.Lock()


def _workdir() -> Path:
    global _tmp_dir
    with _tmp_lock:
        if _tmp_dir is None or not os.path.isdir(_tmp_dir):
            _tmp_dir = tempfile.mkdtemp(prefix="musicsorter-mix-")
        return Path(_tmp_dir)


def cleanup() -> None:
    """Efface les fichiers provisoires des mix (à la fermeture)."""
    global _tmp_dir
    import shutil
    with _tmp_lock:
        if _tmp_dir:
            shutil.rmtree(_tmp_dir, ignore_errors=True)
        _tmp_dir = None


_wav_cache: dict[str, str] = {}
_wav_lock = threading.Lock()


locate = None                       # (uid) -> où est ce morceau maintenant : il a pu être rangé pendant qu'on le mixe


def where(deck: "Deck") -> Path:
    """Fichier d'un morceau du mix, retrouvé s'il a changé de dossier entre-temps."""
    if locate and not os.path.exists(deck.path):
        new = locate(deck.uid)
        if new and os.path.exists(new):
            deck.path = Path(new)
    return deck.path


def playable(path: Path) -> str:
    """Fichier lisible directement à 44,1 kHz (sinon une copie WAV provisoire faite par ffmpeg)."""
    import soundfile as sf
    path = str(path)
    try:
        with sf.SoundFile(path) as f:
            if f.samplerate == SR:
                return path
    except Exception:
        pass
    with _wav_lock:
        out = _wav_cache.get(path)
        if out and os.path.exists(out):
            return out
        ff = analysis._ffmpeg()
        if not ff:
            raise MixError("Ce format a besoin de ffmpeg pour être mixé.")
        out = str(_workdir() / f"source-{abs(hash(path)) % 10 ** 12}.wav")
        kw = {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}
        r = subprocess.run([ff, "-v", "error", "-nostdin", "-y", "-i", path, "-vn", "-ac", "2", "-ar", str(SR), "-c:a", "pcm_s16le", out],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
        if r.returncode or not os.path.exists(out):
            raise MixError(f"Lecture impossible : {os.path.basename(path)}")
        _wav_cache[path] = out
        return out


def read(path, a: int, b: int) -> np.ndarray:
    """Échantillons [a, b[ en stéréo ; du silence avant le début et après la fin."""
    import soundfile as sf
    out = np.zeros((max(0, b - a), 2), np.float32)
    with sf.SoundFile(playable(path)) as f:
        i, j = max(0, a), min(b, f.frames)
        if j > i:
            f.seek(i)
            y = f.read(j - i, dtype="float32", always_2d=True)
            if y.shape[1] == 1:
                y = np.repeat(y, 2, axis=1)
            out[i - a:i - a + len(y)] = y[:, :2]
    return out


# ======================================================================================
# Traitements
# ======================================================================================
def stretch(src: np.ndarray, map_out: np.ndarray, map_src: np.ndarray, n_out: int,
            guide: np.ndarray | None = None, free: int = 300) -> np.ndarray:
    """Étire `src` sans changer la hauteur, temps par temps. `map_out` / `map_src` : position de chaque
    temps à la sortie et dans la source (en échantillons) ; le tempo peut donc varier en douceur.

    Le son est recopié tel quel, et l'attaque de chaque temps tombe juste. L'écart de durée est
    absorbé dans la seconde moitié du temps, loin de la grosse caisse, par un petit saut placé là où
    les ondes se ressemblent le plus (`guide` : signal mono à écouter pour cela, par défaut `src`)."""
    W, D = 1200, 4                                 # fondu d'un saut (27 ms), sous-échantillonnage
    MAXJ = 480                                     # saut maximum : 11 ms
    R = free                                       # liberté autour du saut idéal (300 : ± 7 ms)
    pad = 6000
    x = np.pad(src, ((pad, pad), (0, 0)))
    m = np.pad(src.mean(axis=1) if guide is None else guide, (pad, pad))
    m4 = m[:len(m) // D * D].reshape(-1, D).mean(axis=1)
    e4 = np.concatenate([[0.0], np.cumsum(m4.astype(np.float64) ** 2)])
    mo, ms = np.asarray(map_out, float), np.asarray(map_src, float)
    lim, w4 = len(m4), W // D
    lags = np.arange(-R // D, R // D + 1)

    def nominal(o: float) -> float:
        if o >= mo[-1]:
            return ms[-1] + o - mo[-1]
        return float(np.interp(o, mo, ms))
    cur = int(round(nominal(0.0)))                 # décalage actuel : source = sortie + cur
    segs = [(0, cur)]                              # (début dans la sortie, décalage)
    for k in range(len(mo) - 1):
        o0, o1 = mo[k], mo[k + 1]
        if o0 >= n_out:
            break
        beat = o1 - o0
        kick = o1 + 0.05 * beat                    # ce qui doit tomber juste : l'attaque suivante
        need = nominal(kick) - kick - cur
        if abs(need) < 88:                         # moins de 2 ms : rien à faire
            continue
        n = int(np.ceil(abs(need) / MAXJ))
        for j in range(n):
            left = nominal(kick) - kick - cur
            ideal = left / (n - j)
            best = None
            for f in (0.0, 0.04, 0.08, 0.12) if n == 1 else (0.0,):
                u = int(o0 + beat * (0.40 + f + 0.46 * (j + 0.5) / n if n > 1 else 0.55 + 2.2 * f))
                a4 = (u + cur + pad) // D
                b4 = a4 + int(round(ideal / D))
                if a4 < 0 or b4 + lags[0] < 0 or max(a4, b4 + lags[-1]) + w4 + 2 >= lim:
                    continue
                tpl = m4[a4:a4 + w4]
                zone = m4[b4 + lags[0]:b4 + lags[-1] + w4]
                c = np.correlate(zone, tpl, "valid")
                z = b4 + lags[0]
                e = e4[z + w4:z + w4 + len(c)] - e4[z:z + len(c)]
                c = c / np.sqrt((e + 1e-7) * (float(np.dot(tpl, tpl)) + 1e-7))
                off = np.abs(lags) * D / 44.1                            # erreur (ms) au prochain temps
                score = c - 0.02 * off - 0.09 * np.maximum(0.0, off - 3.0)
                i = int(np.argmax(score))
                if best is None or score[i] > best[0]:
                    best = (float(score[i]), u, (b4 + int(lags[i]) - a4) * D)
            if best is None:
                break
            _sc, u, jump = best
            p, q = u + cur + pad, u + cur + pad + jump
            ref = m[p:p + W:2]
            jump += max(range(-3, 4), key=lambda r: float(np.dot(m[q + r:q + r + W:2], ref)))   # à l'échantillon près
            if jump:
                cur += int(jump)
                segs.append((u, cur))
    out = np.zeros((n_out, 2), np.float32)
    ramp = (0.5 - 0.5 * np.cos(np.pi * (np.arange(W, dtype=np.float32) + 0.5) / W))[:, None]
    for i, (u, off) in enumerate(segs):
        if u >= n_out:
            break
        stop = min(n_out, segs[i + 1][0] + W) if i + 1 < len(segs) else n_out
        s0 = u + off + pad
        piece = x[max(0, s0):max(0, min(s0 + stop - u, len(x)))]
        lead = max(0, -s0)
        y = np.zeros((stop - u, 2), np.float32)
        y[lead:lead + len(piece)] = piece
        if i:
            k = min(W, len(y))
            y[:k] *= ramp[:k]
        if i + 1 < len(segs) and segs[i + 1][0] < n_out:
            k = min(W, stop - segs[i + 1][0])
            y[-k:] *= 1 - ramp[:k]
        out[u:stop] += y
    return out


def stretch_bands(src: np.ndarray, map_out: np.ndarray, map_src: np.ndarray, n_out: int) -> tuple[np.ndarray, np.ndarray]:
    """(graves, reste) étirés séparément. Le reste, où l'on entend le claquement de la grosse caisse, tombe
    juste à 2 ms près ; les graves ont un peu plus de liberté pour que leurs ondes se raccordent."""
    low = split_bass(src)
    return stretch(low, map_out, map_src, n_out, free=160), stretch(src - low, map_out, map_src, n_out, free=88)


_BLOCK, _EDGE = 65536, 8192


def split_bass(y: np.ndarray, low: float = 110.0, high: float = 210.0) -> np.ndarray:
    """Partie grave de `y` (le reste est y - grave : rien n'est perdu à la recombinaison).
    Les longs passages sont faits par blocs qui se recouvrent : la mémoire ne dépend plus de leur durée."""
    n = len(y)
    if not n:
        return y
    size = 1
    while size < n + 4096 and size < _BLOCK:
        size *= 2
    f = np.fft.rfftfreq(size, 1 / SR)
    g = np.clip((np.log(high) - np.log(np.maximum(f, 1.0))) / (np.log(high) - np.log(low)), 0, 1)
    g = (0.5 - 0.5 * np.cos(np.pi * g)).astype(np.float32)[:, None]
    if n + 4096 <= size:
        return np.fft.irfft(np.fft.rfft(y, size, axis=0) * g, size, axis=0)[:n].astype(np.float32)
    out, step = np.empty((n, y.shape[1]), np.float32), size - 2 * _EDGE
    for a in range(0, n, step):
        s, e, b = max(0, a - _EDGE), min(n, a + step + _EDGE), min(n, a + step)
        x = np.zeros((size, y.shape[1]), np.float32)
        x[_EDGE - (a - s):_EDGE - (a - s) + e - s] = y[s:e]
        out[a:b] = np.fft.irfft(np.fft.rfft(x, axis=0) * g, size, axis=0)[_EDGE:_EDGE + b - a]
    return out


def limiter(y: np.ndarray, ceiling: float = 0.97) -> np.ndarray:
    """Retient les pointes sans les écrêter (réduction de gain anticipée et adoucie)."""
    n = len(y)
    k = 128
    m = -(-n // k)
    pk = np.zeros(m)
    a = np.abs(y).max(axis=1)
    pk[:n // k] = a[:n // k * k].reshape(-1, k).max(axis=1)
    if m > n // k:
        pk[-1] = a[n // k * k:].max()
    if pk.max(initial=0) <= ceiling:
        return y
    g = np.minimum(1.0, ceiling / np.maximum(pk, 1e-9))
    r = 10
    p = np.pad(g, r, mode="edge")
    g = np.lib.stride_tricks.sliding_window_view(p, 2 * r + 1).min(axis=1)       # anticipation
    p = np.pad(g, r, mode="edge")
    g = np.convolve(p, np.ones(2 * r + 1) / (2 * r + 1), mode="valid")
    gain = np.interp(np.arange(n), np.arange(m) * k + k / 2, g).astype(np.float32)
    return np.clip(y * gain[:, None], -1.0, 1.0)


def gain_of(d: Deck, target: float) -> float:
    """Volume pour que tous les morceaux du mix sonnent aussi fort."""
    if not d.loudness:
        return 1.0
    return float(10 ** (np.clip(target - d.loudness, -9.0, 4.0) / 20))


# ======================================================================================
# Préparation d'un mix : qui entre où
# ======================================================================================
@dataclass
class Clip:
    deck: Deck
    gain: float = 1.0
    in_bar: int = 0                 # mesure où le morceau entre
    out_bar: int = 0                # mesure où commence la transition suivante
    out_pos: int = 0                # position dans le mix (échantillons) de in_bar
    head: int = 0                   # longueur de la partie étirée (transition + retour au tempo)
    map_out: np.ndarray | None = None      # repères (échantillons de sortie, relatifs à out_pos)…
    map_src: np.ndarray | None = None      # … et positions correspondantes dans le fichier

    def src_at(self, k):
        """Position dans le fichier (échantillons) pour une position k relative à l'entrée."""
        k = np.asarray(k, float)
        mo, ms = self.map_out, self.map_src
        y = np.interp(k, mo, ms)
        return np.where(k > mo[-1], ms[-1] + (k - mo[-1]), np.where(k < mo[0], ms[0] + (k - mo[0]), y))

    def out_of_src(self, s: float) -> float:
        """Position dans le mix (échantillons, relative à l'entrée) d'une position du fichier."""
        mo, ms = self.map_out, self.map_src
        if s >= ms[-1]:
            return mo[-1] + (s - ms[-1])
        return float(np.interp(s, ms, mo))


@dataclass
class Transition:
    kind: str
    start: int                      # dans le mix (échantillons)
    length: int
    bars: int
    swap: float = 0.5               # moment de l'échange des basses (0..1)
    ratio: float = 1.0              # étirement du morceau entrant
    note: str = ""
    voices: float = 0.0             # secondes où les deux voix s'entendent ensemble


def phrase(b: float, step: int = 8) -> int:
    return int(round(b / step)) * step


def best_ratio(a: Deck, b: Deck) -> float:
    """Tempo du morceau A par rapport à B (moitié et double acceptés)."""
    r = b.period / a.period
    return min((r, r * 2, r / 2), key=lambda v: abs(np.log(v)))


def out_point(d: Deck, entry: int, play_bars: int, need: int) -> int:
    """Mesure où l'on commence à sortir de ce morceau, sur un début de phrase."""
    end = d.last + 1
    outro = next(iter(d.cue_bars("outro")), None)
    latest = max(entry + 8, end - need)
    if outro is not None and outro + 4 <= end:
        natural = min(outro, latest) if end - outro < need else outro
    else:
        natural = latest
    if play_bars > 0 and entry + play_bars < natural - 4:
        want = entry + play_bars
        drops = [b for b in d.cue_bars("drop") if b >= entry]
        floor = (drops[0] + 16) if drops else entry + 16          # on entend au moins le premier drop
        marks = sorted({b for k, b in d.cues if k in ("break", "outro")} | {entry + phrase(want - entry)})
        ok = [b for b in marks if floor <= b <= natural]
        if ok:
            natural = min(ok, key=lambda b: abs(b - want) - (3 if b in d.cue_bars("break") else 0))
    return int(max(entry + 4, natural))


def in_point(d: Deck, bars: int) -> tuple[int, int]:
    """(mesure d'entrée, longueur de transition) : la transition se termine là où le morceau démarre
    vraiment (fin de l'intro), pour garder l'énergie."""
    first = max(d.first, next(iter(d.cue_bars("intro")), d.first))
    change = next((b for k, b in d.cues if k != "intro" and b > first + 2), None)
    if change is None:
        change = min(first + 16, max(first + 4, d.last - 16))
    room = change - first
    n = next((k for k in (64, 32, 16, 8, 4) if k <= min(bars, room)), 4)
    return max(first, change - n) if room >= 4 else first, n


def drop_point(d: Deck, bars: int) -> tuple[int, int] | None:
    """(mesure d'entrée, longueur) pour que la transition finisse pile sur le premier drop."""
    first = max(0, d.first)
    drop = next((b for b in d.cue_bars("drop") if b >= first + 4), None)
    if drop is None:
        return None
    n = next(k for k in (32, 16, 8, 4) if k <= min(bars, drop - first) or k == 4)
    return drop - n, n


def clash(a: Deck, b: Deck, out_bar: float, in_bar: float, n: int, k: float = 1.0) -> float:
    """Secondes où deux voix s'entendent ensemble pendant une transition de `n` mesures. `k` : durée d'une
    mesure de B dans le mix, en mesures de A (1 ; 0,5 ou 2 si les tempos sont doubles)."""
    if not a.voice or not b.voice or n <= 0:
        return 0.0
    lo, hi = 0.08 * n, 0.90 * n                              # tout au début et tout à la fin, un des deux est inaudible

    def seen(d: Deck, start: float, scale: float) -> list:
        w = [[(d.bar_at(s) - start) * scale, (d.bar_at(e) - start) * scale] for s, e in d.voice]
        return [[max(lo, x), min(hi, y)] for x, y in w if y > lo and x < hi]
    return voix.overlap(seen(a, out_bar, 1.0), seen(b, in_bar, k)) * 4 * a.period


def sing_apart(a: Deck, b: Deck, entry: int, out_bar: int, in_bar: int, n: int, k: float = 1.0) -> tuple[int, int, int] | None:
    """Même transition, décalée de quelques phrases (ou plus courte) pour que les deux voix ne se
    mélangent pas. None si ça n'apporte rien."""
    now = clash(a, b, out_bar, in_bar, n, k)
    if now < 1.5:
        return None
    best = (now, out_bar, in_bar, n)
    for cut in range(3):
        m = n >> cut
        if m < 4:
            break
        for out in range(out_bar - 32, out_bar + 33, 8):
            if out < max(entry + 8, 1) or out + m > a.last + 1:
                continue
            for enter in range(in_bar - 16, in_bar + 17, 8):
                x = enter + int((n - m) / k)
                if x < b.first or x + m / k > b.last - 8:
                    continue
                cost = clash(a, b, out, x, m, k) + 0.10 * abs(out - out_bar) + 0.14 * abs(enter - in_bar) + 2.0 * cut
                if cost < best[0] - 0.5:
                    best = (cost, out, x, m)
    return None if best[1:] == (out_bar, in_bar, n) else best[1:]


_COOK = threading.BoundedSemaphore(2)      # transitions calculées en même temps, tous mix confondus (~150 Mo chacune)
_LISTEN = threading.BoundedSemaphore(max(2, min(6, calme.many())))        # morceaux calés en même temps


class Mix:
    """Un mix prêt à être écouté : une suite de morceaux et de transitions, avec sa durée exacte.
    `options` : bars, kind, bass_swap, level, play_bars, et par transition `edits[i]` : {"kind",
    "bars", "out", "in"} (mesures) pour les réglages faits à la main."""

    def __init__(self, decks: list[Deck], bars: int = 16, kind: str = "auto", bass_swap: bool = True,
                 level: bool = True, play_bars: int = 0, edits: dict | None = None, mid: str = "", apart: bool = True):
        if len(decks) < 1:
            raise MixError("Il faut au moins un morceau.")
        self.id = mid or f"{time.time_ns():x}"
        self.bars, self.kind, self.bass_swap, self.level = int(bars), kind, bass_swap, level
        self.play_bars, self.apart = int(play_bars), apart            # apart : éviter deux voix ensemble
        self.edits = {int(k): v for k, v in (edits or {}).items()}
        louds = sorted(d.loudness for d in decks if d.loudness)
        self.target = louds[len(louds) // 2] if louds else 0.0
        self.clips = [Clip(d, gain_of(d, self.target) if level else 1.0) for d in decks]
        self.trans: list[Transition] = []
        self._cache: OrderedDict[int, np.ndarray] = OrderedDict()
        self._locks = [threading.Lock() for _ in decks]
        self._lock = threading.Lock()
        self._plan()

    # ------------------------------------------------------------------ calcul des positions
    def _plan(self) -> None:
        c0 = self.clips[0]
        c0.in_bar, c0.out_pos, c0.head = 0, 0, 0
        c0.map_out, c0.map_src = np.array([0.0, 1.0]), np.array([0.0, 1.0])       # lu depuis le début
        for i in range(1, len(self.clips)):
            self._join(i - 1)
        last = self.clips[-1]
        end = min(int(last.deck.duration * SR), int((last.deck.bar(last.deck.last + 1) + 4.0) * SR))
        self.length = int(last.out_pos + last.out_of_src(end))
        last.out_bar = last.deck.last + 1

    def _join(self, i: int) -> None:
        A, B = self.clips[i], self.clips[i + 1]
        a, b = A.deck, B.deck
        ed = self.edits.get(i) or {}
        bars = int(ed.get("bars") or self.bars)
        kind = ed.get("kind") or self.kind
        ratio = best_ratio(a, b)
        note = ""
        sync = a.pulse and b.pulse and abs(np.log(ratio)) <= np.log(1 + STRETCH_MAX)
        if not sync:
            note = "tempos trop différents" if a.pulse and b.pulse else "pas de tempo franc"
            kind = "echo"
        if kind == "auto":
            kind = "fondu"
        dp = drop_point(b, min(bars, 16)) if kind == "drop" else None
        if kind == "drop" and dp is None:
            kind, note = "fondu", "pas de drop dans ce morceau"
        if kind == "echo":
            in_bar, n = b.first, 0
        elif kind == "drop":
            in_bar, n = dp
        else:
            in_bar, n = in_point(b, bars)
        if ed.get("in") is not None:
            in_bar = max(0, min(int(ed["in"]), b.last - 4))
        entry = A.in_bar + (self.trans[i - 1].bars if i > 0 else 0)
        need = max(n, 4) if kind != "echo" else 2
        out_bar = out_point(a, entry, self.play_bars, need)
        if ed.get("out") is not None:
            out_bar = max(entry + 1, min(int(ed["out"]), a.last + 1))
        if kind != "echo" and out_bar + n > a.last + 1 and ed.get("out") is None:
            n = next((k for k in (32, 16, 8, 4, 2) if out_bar + k <= a.last + 1 and k <= n), 2)
            if kind == "fondu":
                in_bar = max(b.first, in_bar + (in_point(b, bars)[1] - n)) if ed.get("in") is None else in_bar
        mult = ratio / (b.period / a.period)                 # 2 ou 0,5 si les tempos sont doubles
        half = 1.0 if abs(mult - 1) < 0.01 else 0.5 if mult > 1 else 2.0
        if kind == "fondu" and self.apart and not {"in", "out", "bars"} & {x for x, v in ed.items() if v is not None}:
            moved = sing_apart(a, b, entry, out_bar, in_bar, n, half)
            if moved:
                out_bar, in_bar, n = moved
                note = "décalée pour ne pas mélanger deux voix"
        A.out_bar = out_bar
        start = A.out_pos + int(round(A.out_of_src(a.bar(out_bar) * SR)))
        if kind == "echo":
            beat_out = a.period * SR
            length = int(round(beat_out * 8))                 # queue de l'écho : 2 mesures
            lead = int(round(beat_out * 4)) if b.pulse else 0  # B démarre une mesure après
            B.out_pos = start + lead
            src0 = max(0.0, b.bar(in_bar)) * SR
            B.map_out, B.map_src, B.head = np.array([0.0, 1.0]), np.array([src0, src0 + 1.0]), 0
            B.in_bar = in_bar
            self.trans.append(Transition("echo", start, max(length, lead + int(beat_out)), 0, 1.0, 1.0, note))
            return
        # B est étiré au tempo de A pendant la transition, puis revient à son tempo en RAMP_BARS mesures
        beat_a = a.period * SR                               # durée d'un temps dans le mix
        beat_b_out = beat_a * half
        nat = b.period * SR
        n_beats_out = int(n * 4 / half)
        durs = [beat_b_out] * n_beats_out
        if abs(ratio - 1) > 0.0004:
            m = RAMP_BARS * 4
            durs += [beat_b_out + (nat - beat_b_out) * (k + 0.5) / m for k in range(m)]
        k = np.arange(len(durs) + 1)
        B.map_src = b.beat(in_bar * 4 + k) * SR
        B.map_out = np.concatenate([[0.0], np.cumsum(durs)])
        B.in_bar, B.out_pos = in_bar, start
        B.head = int(round(B.map_out[-1]))
        length = int(round(n * 4 * beat_a))
        swap = 1.0 if kind == "drop" else 0.5
        self.trans.append(Transition(kind, start, length, n, swap, float(ratio), note, round(clash(a, b, out_bar, in_bar, n, half), 1)))

    # ------------------------------------------------------------------ morceaux calculés
    def _raw(self, i: int, a: int, b: int) -> np.ndarray:
        """Son du morceau i entre deux positions du mix, à son tempo dans le mix (sans fondu)."""
        c = self.clips[i]
        s = int(round(float(c.src_at(a - c.out_pos))))
        return read(where(c.deck), s, s + (b - a)) * c.gain

    def _render(self, i: int, wanted=lambda: True) -> np.ndarray | None:
        """Transition i -> i+1 calculée en entier, avec le retour au tempo du nouveau morceau."""
        with self._lock:
            y = self._cache.get(i)
            if y is not None:
                self._cache.move_to_end(i)
                return y
        with self._locks[i]:
            with self._lock:
                if i in self._cache:
                    return self._cache[i]
            with _COOK:
                if not wanted():                             # préparé d'avance, et remplacé pendant l'attente
                    return None
                y = self._compute(i)
            with self._lock:
                self._cache[i] = y
                while len(self._cache) > 4:
                    self._cache.popitem(last=False)
            return y

    def span(self, i: int) -> tuple[int, int]:
        """Zone du mix couverte par le calcul de la transition i."""
        t, B = self.trans[i], self.clips[i + 1]
        return t.start, max(t.start + t.length, B.out_pos + B.head)

    def _compute(self, i: int) -> np.ndarray:
        t, A, B = self.trans[i], self.clips[i], self.clips[i + 1]
        a, b = self.span(i)
        n = b - a
        L = t.length
        if t.kind == "echo":
            out = self._echo(i, n)
            j = B.out_pos - a
            if j < n:
                yb = self._raw(i + 1, B.out_pos, b)
                k = min(len(yb), int(0.004 * SR))
                yb[:k] *= np.linspace(0, 1, k, dtype=np.float32)[:, None]
                out[j:] += yb
            return limiter(out).astype(np.float32)
        # B, étiré si besoin
        lb = None
        if B.head and np.allclose(np.diff(B.map_out), np.diff(B.map_src), atol=0.6):
            yb = self._raw(i + 1, a, b)                              # même tempo : copie exacte
        else:
            s0, s1 = int(B.map_src[0]) - SR // 4, int(B.map_src[-1]) + SR // 2
            lb, hb = stretch_bands(read(where(B.deck), s0, s1) * B.gain, B.map_out, B.map_src - s0, n)
            yb = lb + hb
            k = min(int(0.05 * SR), n)                              # raccord avec la suite, lue telle quelle
            tail = self._raw(i + 1, b - k, b)
            r = np.linspace(0, 1, k, dtype=np.float32)[:, None]
            yb[-k:] = yb[-k:] * np.cos(r * np.pi / 2) ** 2 + tail * np.sin(r * np.pi / 2) ** 2
        ya = self._raw(i, a, a + L)
        x = (np.arange(L, dtype=np.float32) / max(1, L))[:, None]
        beat = A.deck.period * SR / max(1, L)                        # un temps, en fraction de la transition
        ease = lambda v: np.sin(np.clip(v, 0, 1) * np.pi / 2)        # noqa: E731
        if t.kind == "drop":                                         # B monte sous A, puis A coupe net sur le drop
            ga = np.where(x < 1 - beat * 0.1, 1.0, np.clip((1 - x) / (beat * 0.1), 0, 1)).astype(np.float32)
            gb = (ease(x * 1.15) * 0.9).astype(np.float32)
            la, lb = ga, np.zeros_like(x)
        else:
            ga = ease((1 - x) / 0.55).astype(np.float32)             # A reste plein puis s'efface
            gb = ease(x / 0.45).astype(np.float32)
            if self.bass_swap:
                s = np.clip((x - t.swap) / max(1e-6, beat * 0.5) + 0.5, 0, 1)
                la, lb = np.cos(s * np.pi / 2).astype(np.float32), np.sin(s * np.pi / 2).astype(np.float32)
            else:
                la, lb = ga, gb
        lowa = split_bass(ya)
        lowb = lb[:L] if lb is not None and n - L > SR // 4 else split_bass(yb[:L + SR // 5])[:L]
        out = yb
        mid_b = yb[:L] - lowb
        out[:L] = (ya - lowa) * ga + lowa * la + mid_b * gb + lowb * lb
        return limiter(out).astype(np.float32)

    def _echo(self, i: int, n: int) -> np.ndarray:
        """Le dernier temps de A se répète en s'éloignant (retard d'un demi-temps) et en s'éclaircissant."""
        t, A = self.trans[i], self.clips[i]
        beat = int(A.deck.period * SR)
        out = np.zeros((n, 2), np.float32)
        last = self._raw(i, t.start - beat, t.start)
        k = min(256, beat // 8)
        env = np.ones(beat, np.float32)
        env[:k], env[-k:] = np.linspace(0, 1, k), np.linspace(1, 0, k)
        piece = last * env[:, None]
        g = 0.62
        for r in range(12):
            piece = piece - 0.55 * split_bass(piece, 140 + 90 * r, 300 + 160 * r)
            p = r * beat // 2 * 1
            m = min(beat, n - p)
            if m <= 0 or g < 0.01:
                break
            out[p:p + m] += piece[:m] * g
            g *= 0.62
        return out

    # ------------------------------------------------------------------ lecture
    def read(self, a: int, b: int) -> np.ndarray:
        """Échantillons [a, b[ du mix (stéréo, 44,1 kHz)."""
        a, b = max(0, a), min(b, self.length)
        out = np.zeros((max(0, b - a), 2), np.float32)
        pos = a
        while pos < b:
            i, stop, solo = self._where(pos)
            e = min(b, stop)
            if solo:
                y = self._raw(i, pos, e)
                if self.clips[i].gain > 1.0:
                    y = limiter(y)
            else:
                s, _e = self.span(i)
                y = self._render(i)[pos - s:e - s]
            out[pos - a:pos - a + len(y)] = y
            pos = e
        return out

    def _where(self, pos: int) -> tuple[int, int, bool]:
        """(n°, fin de la zone, morceau seul ?) à une position du mix."""
        for i in range(len(self.trans)):
            s, e = self.span(i)
            if pos < s:
                return i, s, True
            if pos < e:
                return i, e, False
        return len(self.clips) - 1, self.length, True

    def forget(self) -> None:
        """Rend la mémoire des transitions déjà calculées (elles se recalculent si on réécoute)."""
        with self._lock:
            self._cache.clear()

    def warm(self, pos: int, wanted=lambda: True) -> None:
        """Calcule à l'avance la prochaine transition (appelé pendant l'écoute)."""
        for i in range(len(self.trans)):
            if self.span(i)[1] > pos:
                if not wanted():
                    return
                self._render(i, wanted)
                if self.span(i)[0] <= pos and i + 1 < len(self.trans) and wanted():
                    self._render(i + 1)
                return

    # ------------------------------------------------------------------ description pour l'interface
    def describe(self) -> dict:
        clips = []
        for i, c in enumerate(self.clips):
            d = c.deck
            t0 = c.out_pos if i else 0
            t1 = self.trans[i].start + self.trans[i].length if i < len(self.trans) else self.length
            src0 = float(c.src_at(0)) / SR
            anchors = [(round((c.out_pos + float(o)) / SR, 4), round(float(s) / SR, 4))
                       for o, s in zip(c.map_out[::16], c.map_src[::16])]
            anchors.append((round((c.out_pos + float(c.map_out[-1])) / SR, 4), round(float(c.map_src[-1]) / SR, 4)))
            end_src = float(c.src_at(t1 - c.out_pos)) / SR
            anchors.append((round(t1 / SR, 4), round(end_src, 4)))
            cues = []
            for k, b in d.cues:
                p = (c.out_pos + c.out_of_src(d.bar(b) * SR)) / SR
                if t0 / SR - 0.01 <= p <= t1 / SR:
                    cues.append({"kind": k, "pos": round(p, 3), "bar": b})
            sung = []
            for s, e in d.voice or []:
                p, q = ((c.out_pos + c.out_of_src(x * SR)) / SR for x in (s, e))
                if q > t0 / SR + 0.2 and p < t1 / SR - 0.2:
                    sung.append([round(float(max(p, t0 / SR)), 2), round(float(min(q, t1 / SR)), 2)])
            clips.append({"i": i, "uid": d.uid, "path": str(d.path), "artist": d.artist, "title": d.title, "genre": d.genre,
                          "camelot": d.camelot, "bpm": round(d.bpm, 2), "energy": d.energy, "gain": round(c.gain, 3),
                          "start": round(t0 / SR, 3), "end": round(t1 / SR, 3), "src": round(src0, 3), "map": anchors,
                          "inBar": c.in_bar, "outBar": c.out_bar, "first": d.first, "last": d.last,
                          "barLen": round(4 * d.period, 5), "t0": round(d.t0, 4), "cues": cues, "voice": sung})
        trans = [{"i": i, "kind": t.kind, "label": KIND_LABELS[t.kind], "start": round(t.start / SR, 3), "end": round((t.start + t.length) / SR, 3),
                  "swap": round((t.start + t.length * t.swap) / SR, 3), "bars": t.bars, "ratio": round((t.ratio - 1) * 100, 2), "note": t.note, "voices": t.voices,
                  "back": round(self.span(i)[1] / SR, 3)} for i, t in enumerate(self.trans)]
        return {"id": self.id, "duration": round(self.length / SR, 3), "clips": clips, "transitions": trans,
                "bars": self.bars, "kind": self.kind, "playBars": self.play_bars, "bassSwap": self.bass_swap}

    # ------------------------------------------------------------------ export
    def tracklist(self) -> str:
        lines = []
        for i, c in enumerate(self.clips):
            t = int((c.out_pos if i else 0) / SR)
            extra = " · ".join(x for x in (f"{c.deck.bpm:.0f} BPM", c.deck.camelot) if x)
            lines.append(f"{t // 3600:d}:{t // 60 % 60:02d}:{t % 60:02d}  {c.deck.artist} - {c.deck.title}  [{extra}]")
        return "\n".join(lines) + "\n"

    def export(self, out: Path, bitrate: int = 320, progress=lambda a, b: None, stop=None) -> Path:
        """Écrit tout le mix en MP3 (ou WAV selon l'extension) et la liste des morceaux à côté."""
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.stem + ".part" + out.suffix)
        step = SR * 6
        ff = analysis._ffmpeg()
        try:
            if out.suffix.lower() == ".wav" or not ff:
                import soundfile as sf
                if out.suffix.lower() != ".wav":
                    out, tmp = out.with_suffix(".wav"), tmp.with_suffix(".wav")
                with sf.SoundFile(str(tmp), "w", SR, 2, "PCM_16") as f:
                    for a in range(0, self.length, step):
                        if stop is not None and stop.is_set():
                            raise MixError("Export annulé.")
                        f.write(self.read(a, a + step))
                        progress(min(a + step, self.length), self.length)
            else:
                kw = {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}
                cmd = [ff, "-v", "error", "-y", "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "pipe:0", "-c:a", "libmp3lame",
                       "-b:a", f"{int(bitrate)}k", "-id3v2_version", "3", "-metadata", f"title={out.stem}",
                       "-metadata", "artist=MusicSorter AutoMix", str(tmp)]
                p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
                try:
                    for a in range(0, self.length, step):
                        if stop is not None and stop.is_set():
                            raise MixError("Export annulé.")
                        p.stdin.write((self.read(a, a + step) * 32767).astype("<i2").tobytes())
                        progress(min(a + step, self.length), self.length)
                finally:
                    p.stdin.close()
                    p.wait(timeout=120)
                if p.returncode:
                    raise MixError("L'encodage MP3 a échoué.")
            os.replace(tmp, out)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
        out.with_suffix(".txt").write_text(self.tracklist(), encoding="utf-8")
        return out
