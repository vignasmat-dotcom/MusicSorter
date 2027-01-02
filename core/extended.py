"""« Extended maison » : d'une version courte, fabrique une intro et une outro de batterie pour la mixer.

1. On cherche, mesure par mesure, où la batterie est la plus seule : un kick régulier, peu de mélodie, pas de voix.
2. On l'isole. Avec les pistes séparées (ou le module de séparation, s'il est installé), c'est sa vraie batterie. Sinon, on garde ce
   qui claque (vertical sur un spectre), ce qui est au centre, ce qui revient d'une mesure à l'autre, et on enlève ce qui reste là entre
   deux coups. Dans les graves, seul le kick passe : la basse qui remonte derrière lui est coupée au creux.
   Mesuré contre un vrai séparateur sur « Levels » : la mélodie qui reste baisse de 9 dB.
3. On construit : le kick seul, puis les charleys, puis toute la batterie ; au dernier temps un vide, et un son à l'envers qui amène le
   morceau. À la fin, l'inverse, sur la dernière mesure pleine ; ce qui résonne encore s'éteint par-dessus.

Tout est calé sur la grille du morceau : l'intro finit pile sur un premier temps."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import analysis, club, grille, structure

LENGTHS = (0, 16, 32, 64)                                   # temps
_N, _H = 2048, 512


class Impossible(Exception):
    """Ce morceau ne s'y prête pas : la phrase dit pourquoi."""


class Stopped(Exception):
    pass


@dataclass
class Plan:
    """Ce qu'on sait du morceau avant de construire."""
    bpm: float
    one: float                                              # le premier « 1 » où le son est là (s)
    sound: float                                            # où le son commence vraiment
    end: float                                              # la fin de la dernière mesure pleine, au bout d'une phrase
    last: float                                             # où le son s'arrête
    bars: int
    loops: list = field(default_factory=list)               # [(première mesure, note, kick en dB sous le plus fort, mesures)], la meilleure d'abord
    intro: int = 0                                          # temps de batterie qu'il a déjà, avant la musique…
    outro: int = 0                                          # … et après

    @property
    def bar(self) -> float:
        return 240 / self.bpm


def grid(cues) -> tuple[float, float] | None:
    """(tempo, un premier temps)."""
    g = structure.grid_of(cues or [])
    if not g or not g.get("bpm"):
        return None
    p = 60 / float(g["bpm"])
    return float(g["bpm"]), float(g["pos"]) + ((1 - int(g.get("beat") or 1)) % 4) * p


def _rank(X: np.ndarray, k: int, axis: int, q: float = 0.5) -> np.ndarray:
    """La valeur de rang `q` (0,5 : la médiane) de `k` voisins."""
    pad = [(0, 0), (0, 0)]
    pad[axis] = (k // 2, k // 2)
    W = np.lib.stride_tricks.sliding_window_view(np.pad(X, pad, mode="edge"), k, axis=axis)
    out, r = np.empty(X.shape, np.float32), int(k * q)
    for i in range(0, len(X), 256):
        out[i:i + 256] = np.partition(W[i:i + 256], r, axis=-1)[..., r]
    return out


# ======================================================================================
# Étudier le morceau
# ======================================================================================
def study(mono: np.ndarray, sr: int, cues, voice: list = ()) -> Plan:
    """`mono` : le morceau vers 22 kHz ; `voice` : les passages chantés [(début, fin)]."""
    g = grid(cues)
    if not g:
        raise Impossible("Je n'ai pas trouvé de tempo régulier dans ce morceau.")
    t, per, drift, ok = grille.fine_grid(mono, sr, g[1], 60 / g[0])           # (recalée au millième : une ancienne écoute avait 20 ms de retard)
    if drift:
        raise Impossible("Le tempo de ce morceau bouge (un vrai batteur) : une boucle ne tomberait pas juste.")
    bpm, one = (60 / per, t) if ok and abs(per * g[0] / 60 - 1) < 0.004 and abs(t - g[1]) < 0.06 else g
    bar = 240 / bpm
    k = int(sr * 0.01)
    lv = np.abs(mono[:len(mono) // k * k]).reshape(-1, k).max(1)
    hot = np.flatnonzero(lv > max(0.004, lv.max(initial=0) * 0.012))
    if not len(hot):
        raise Impossible("Ce morceau est muet.")
    start, last = hot[0] * 0.01, (hot[-1] + 1) * 0.01
    one = float(one + np.ceil((start - one) / bar - 0.06) * bar)             # (un peu avant zéro, si le fichier commence pile sur le coup)
    n = int((last - one) / bar + 0.02)
    if n < 24:
        raise Impossible("Ce morceau est trop court.")
    w = np.hanning(1024).astype(np.float32)
    F = np.lib.stride_tricks.sliding_window_view(np.pad(mono, (512, 1024)), 1024)[::512]
    S = np.concatenate([np.abs(np.fft.rfft(F[i:i + 2048] * w, axis=1)).astype(np.float32) for i in range(0, len(F), 2048)])
    hz, fps = np.fft.rfftfreq(1024, 1 / sr), sr / 512
    sung, hit = _rank(S, 17, 0) ** 2, _rank(S, 17, 1) ** 2
    M = hit / (sung + hit + 1e-9)
    E = S ** 2
    mid, low = (hz > 200) & (hz < 8000), hz < 150
    P, H, B, A = (E * M)[:, mid].sum(1), (E * (1 - M))[:, mid].sum(1), E[:, low].sum(1), E.sum(1)
    rows = []
    for i in range(n):
        a, q = (one + i * bar) * fps, bar * fps / 4

        def part(x, y):
            i = [min(len(B) - 1, max(0, int(a + j * q + q * x))) for j in range(4)]
            return [B[b:max(b + 1, int(a + j * q + q * y))].mean() for j, b in enumerate(i)]
        on, off, s = part(0, 0.35), part(0.55, 0.95), slice(max(0, int(a)), max(1, int(a + 4 * q)))
        sings = sum(max(0.0, min(e, one + (i + 1) * bar) - max(b, one + i * bar)) for b, e in voice or ()) / bar
        rows.append((P[s].mean(), H[s].mean(), np.mean(on), min(on), max(on), A[s].mean(), sings, np.mean(off)))
    R = np.array(rows, np.float64) + 1e-9

    def db(x):
        return 10 * np.log10(x)
    alone, steady, kick, full, sings = db(R[:, 0] / R[:, 1]), db(R[:, 3] / R[:, 4]), db(R[:, 2]), db(R[:, 5]), R[:, 6]
    bass = np.clip(db(R[:, 7] / R[:, 2]) + 12, 0, 12)                        # une basse continue sous le kick : on la séparerait mal
    # la fin : la dernière mesure encore pleine, puis le bout de phrase le plus proche
    loud = float(np.quantile(full[max(0, n - 24):], 0.7))
    e = max(i for i in range(n) if full[i] >= loud - 3.5) + 1
    marks = [round((float(c["pos"]) - one) / bar) for c in cues if structure.kind_of(c) in ("drop", "break", "build", "outro")]
    marks = [m for m in marks if 0 <= m < e] or [0]
    over = (e - marks[-1]) % 4
    if over == 1 and e - 1 > marks[-1]:
        e -= 1
    elif over == 3 and e + 1 <= n:
        e += 1
    plan = Plan(bpm, one, start, one + e * bar, last, n)
    # les mesures où la batterie se débrouille seule
    top, good, notes = float(kick.max()), (steady > -3.5) & (kick > kick.max() - 13), []
    for size in (4, 2):                                                      # (deux mesures seulement, quand le kick s'arrête toutes les quatre)
        for i in range(n - size + 1):
            w = slice(i, i + size)
            if good[w].all():
                v = float(np.clip(alone[w], -12, 14).mean() - 9 * sings[w].mean() + 0.25 * (kick[w].mean() - top) - 1.5 * np.ptp(kick[w]) - 0.5 * bass[w].mean())
                notes.append((i, v - (1.5 if (i - max((m for m in marks if m <= i), default=0)) % size else 0), top - float(kick[w].mean()), size))
        if notes:
            break
    for x in sorted(notes, key=lambda x: -x[1]):                             # des endroits vraiment différents
        if all(abs(x[0] - y[0]) >= 8 for y in plan.loops):
            plan.loops.append((x[0], round(x[1], 1), round(x[2], 1), x[3]))
        if len(plan.loops) == 4:
            break
    if not plan.loops:
        raise Impossible("Je ne trouve pas de kick régulier dans ce morceau : il n'y a pas de quoi faire une intro.")
    dry = (steady > -5) & (alone > 5) & (sings < 0.1) & (kick > top - 32)

    def run(d) -> int:
        """Combien de mesures de suite, en laissant passer une relance d'une mesure."""
        got = miss = 0
        for i, x in enumerate(d):
            got, miss = (i + 1, 0) if x else (got, miss + 1)
            if miss > 1:
                break
        return got
    plan.intro, plan.outro = 4 * run(dry), 4 * run(dry[:e][::-1])
    return plan


# ======================================================================================
# Isoler la batterie
# ======================================================================================
def _stft(y: np.ndarray, at: np.ndarray) -> np.ndarray:
    """Trames centrées sur `at` (en échantillons) : (trames, hauteurs, 2)."""
    w = np.hanning(_N + 1)[:-1].astype(np.float32)[None, :, None]
    i = at[:, None] + np.arange(-_N // 2, _N // 2)
    return np.fft.rfft(y[np.clip(i, 0, len(y) - 1)] * ((i >= 0) & (i < len(y)))[..., None] * w, axis=1)


def _mag(X: np.ndarray) -> np.ndarray:
    return np.abs(X.mean(2)).astype(np.float32)


def alike(y: np.ndarray, sr: int, start: float, bar: float, before: int, after: int) -> list[int]:
    """Les mesures voisines où l'on entend la même chose, comptées depuis `start`."""
    def look(b: int) -> np.ndarray:
        x = np.log1p(10 * _mag(_stft(y, np.round((start + b * bar + np.arange(32) * bar / 32) * sr).astype(np.int64)))[:, 2:200])
        return x / (np.linalg.norm(x) + 1e-9)
    ref = look(0)
    near = [(float((ref * look(b)).sum()), b) for b in range(-min(8, before), min(12, after))]
    return [b for v, b in sorted(near, reverse=True) if v > 0.86][:12]


def drums(y: np.ndarray, sr: int, start: float, bar: float, bars: int = 4, like: list = (), hard: bool = False) -> np.ndarray:
    """La batterie de `bars` mesures à partir de `start`. `like` : d'autres mesures où elle joue la même chose ; `hard` : un style où
    le kick dure tout le temps (hardstyle, hardcore…)."""
    n, at = int(round(bar * sr)), int(round(start * sr))
    k = -(-n // _H)
    hop = n / k                                                              # les trames tombent au même endroit de chaque mesure
    pos = np.round(np.arange(-4, bars * k + 5) * hop).astype(np.int64)
    X = _stft(y, at + pos)
    S = _mag(X)
    hit, sung = _rank(S, 31, 1), _rank(S, 17, 0)
    M = hit ** 2 / (hit ** 2 + sung ** 2 + 1e-9) * np.minimum(1, 2.2 * hit / (S + 1e-9))      # ce qui claque
    L, R = X[..., 0], X[..., 1]

    def wide(Z):
        P = np.pad(Z, ((0, 0), (1, 1)), mode="edge")
        return P[:, :-2] + P[:, 1:-1] + P[:, 2:]
    M = M * np.clip(wide(2 * (L * R.conj()).real) / (wide(np.abs(L) ** 2 + np.abs(R) ** 2) + 1e-12), 0, 1) ** 2              # au centre
    if len(like) >= 3:                                                       # ce qui revient d'une mesure à l'autre
        one = np.round(np.arange(k) * hop).astype(np.int64)
        Q = np.median([_mag(_stft(y, int(round((start + b * bar) * sr)) + one)) for b in like[:12]], 0)
        Q = np.maximum(Q, np.maximum(np.roll(Q, 1, 0), np.roll(Q, -1, 0)) * 0.7)
        M = M * np.minimum(1.0, Q[np.arange(-4, bars * k + 5) % k] / (S + 1e-9))
    V = S * M                                                                # moins ce qui reste là entre deux coups
    M = M * np.maximum(0, 1 - _rank(V, 21, 0, 0.4) / (V + 1e-9))
    f = np.fft.rfftfreq(_N, 1 / sr)
    z = (S * M)[:, (f > 1000) & (f < 9000)].sum(1)
    M = M * np.minimum(1, z / (np.quantile(z, 0.9) * 0.5 + 1e-9))[:, None]   # une trame presque vide se ferme
    M[:, f < 190] = 1.0                                                      # (les graves sont traités à part)
    w = np.hanning(_N + 1)[:-1].astype(np.float32)
    Y = np.fft.irfft(X * M[..., None], axis=1).astype(np.float32) * w[None, :, None]
    out, norm = np.zeros((bars * n + 8 * _N, 2), np.float32), np.zeros(bars * n + 8 * _N, np.float32)
    for i, p in enumerate(pos):
        a = int(p) + 4 * _N - _N // 2
        out[a:a + _N] += Y[i]
        norm[a:a + _N] += w ** 2
    out = (out / np.maximum(norm, 1e-3)[:, None])[4 * _N:4 * _N + bars * n]
    return _kick_only(out, sr, n / 4, hard)


def _kick_only(y: np.ndarray, sr: int, beat: float, hard: bool) -> np.ndarray:
    """Dans les graves, garde le kick et coupe la basse qui joue derrière. Plus haut, les côtés sont rapprochés."""
    from .mixer import split_bass
    low, deep = split_bass(y, 195.0, 270.0), split_bass(y, 120.0, 200.0)
    high = y - low
    y = low + high.mean(1, keepdims=True) * 0.7 + high * 0.3
    m, q = int(len(low) / beat), int(beat / 16)
    B = np.stack([deep[int(i * beat):int(i * beat) + 16 * q] for i in range(m)])
    e = np.median((B.reshape(m, 16, q * 2) ** 2).sum(2), 0)
    if e.max() <= 0:
        return y
    p = 10 * np.log10(e / e.max() + 1e-6)
    top = int(p[:6].argmax())
    dip = next((i for i in range(top + 2, 15) if p[i] <= p[top:i + 1].min() and p[i + 1:].max() > max(p[i] + 3, -24)), 0)      # un creux, puis ça remonte : une basse
    over = next((i for i in range(top + 2, 14) if p[i] < -17), 0)                                                             # ou bien il s'est éteint
    shut = min(x for x in (dip, over, 99) if x)
    if shut == 99 and hard:                                                  # un long kick : sa traîne en fait partie
        return y
    shut = min(shut, 8)
    x = (np.arange(len(y)) % beat) / beat
    shut = (shut + 0.5) / 16
    g = 0.5 - 0.5 * np.cos(np.pi * np.clip((shut + 0.06 - x) / 0.14, 0, 1))
    g = np.maximum(g, np.clip((x - 0.985) / 0.01, 0, 1))                     # (rouvert juste avant le coup suivant)
    return y - low * (1 - g.astype(np.float32))[:, None]


def _seam(y: np.ndarray, before: np.ndarray) -> np.ndarray:
    """Une boucle qui se referme sans accroc : sa fin glisse vers ce qui précédait son début."""
    f = len(before)
    w = np.linspace(0, np.pi / 2, f, dtype=np.float32)[:, None]
    y = y.copy()
    y[-f:] = y[-f:] * np.cos(w) + before * np.sin(w)
    return y


def loop_of(y: np.ndarray, sr: int, p: Plan, which: int, real: np.ndarray | None = None, at: int = 0, hard: bool = False) -> np.ndarray:
    """Quatre mesures de batterie, prêtes à tourner. `real` : la vraie piste de batterie, qui commence à l'échantillon `at` du morceau."""
    first, _, _, m = p.loops[which % len(p.loops)]
    start, n, fade = p.one + first * p.bar, int(round(p.bar * sr)), int(0.012 * sr)
    if real is not None:
        a = int(round(start * sr)) - at
        z = np.zeros((m * n + fade, 2), np.float32)
        lo, hi = max(0, a - fade), min(len(real), a + m * n)
        z[lo - a + fade:hi - a + fade] = real[lo:hi]
        body = _seam(z[fade:], z[:fade])
    else:
        like = alike(y, sr, start, p.bar, first, p.bars - first)
        body = drums(y, sr, start, p.bar, m, like, hard)
        body = _seam(body, drums(y, sr, start - p.bar, p.bar, 1, [b + 1 for b in like], hard)[-fade:] if first else np.zeros((fade, 2), np.float32))
    return np.tile(body, (4 // m, 1))


# ======================================================================================
# Construire
# ======================================================================================
def _layers(D: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    """(le kick seul, les charleys) d'une boucle de quatre mesures."""
    from .mixer import split_bass
    beat = len(D) / 16
    low = split_bass(D, 120.0, 200.0)
    rest = D - low
    high = D - split_bass(D, 5000.0, 7500.0)
    at, w = (np.arange(16) * beat).astype(int), int(0.06 * sr)
    bright = np.array([float((high[a:a + w] ** 2).sum()) + 0.3 * float((rest[a:a + w] ** 2).sum()) for a in at])
    boom = np.array([float((low[a:a + int(beat * 0.4)] ** 2).sum()) for a in at])
    bright[boom < np.median(boom) * 0.6] = np.inf
    a = at[int(bright.argsort()[3])]                                         # un des coups les plus nus : sans clap ni cymbale
    t = np.arange(int(beat))
    click = np.interp(t, [0, 0.045 * sr, 0.1 * sr], [1, 1, 0]).astype(np.float32)[:, None]
    one = rest[a:a + len(t)]
    K = low.copy()
    for b in at:
        m = min(len(one), len(K) - b)
        K[b:b + m] += one[:m] * click[:m]
    return K, high


def _ride(n: int, beat: float, points: list) -> np.ndarray:
    """Une courbe de volume : [(temps, gain)]."""
    return np.interp(np.arange(n), [b * beat for b, _ in points], [v for _, v in points]).astype(np.float32)[:, None]


@dataclass
class Version:
    sr: int
    sound: np.ndarray
    start: float                                            # où le morceau commence, dans la nouvelle version
    shift: float                                            # à ajouter à un temps d'avant pour l'avoir ici
    outro: float                                            # où commence la nouvelle outro (0 : aucune)


def build(y: np.ndarray, sr: int, p: Plan, loop: np.ndarray, intro: int = 32, outro: int = 32, swell: bool = True, quiet: float = 0.0) -> Version:
    """`y` : le morceau, en stéréo ; `loop` : quatre mesures de sa batterie ; `quiet` : de combien son kick est sous le plus fort (dB)."""
    n = len(loop) // 4
    beat = n / 4
    K, high = _layers(loop, sr)
    z = max(0, int(round(-p.one * sr)))                                      # son premier temps tombe un rien avant le fichier
    if z:
        y = np.concatenate([np.zeros((z, 2), y.dtype), y])

    def lay(x, beats, ride):
        m = int(round(beats * beat))
        return np.tile(x, (-(-m // len(x)), 1))[:m] * _ride(m, beat, ride)
    a0, a1 = int(round(p.sound * sr)) + z, int(round(p.one * sr)) + z
    head = np.zeros((0, 2), np.float32)
    if intro:
        e, h, g = float(intro), intro / 2, 10 ** (float(np.clip(quiet - 3, 0, 7)) / 20)
        head = lay(K, e, [(0, 1), (h - 0.02, 1), (h, 0), (e, 0)]) + lay(high, e, [(0, 0), (h / 2 - 0.02, 0), (h / 2, 0.45), (h - 0.02, 0.8), (h, 0), (e, 0)])
        head = (head + lay(loop, e, [(0, 0), (h - 0.02, 0), (h, 1), (e - 1, 1), (e - 0.96, 0), (e, 0)])) * g
        if swell:
            head += _swell(y, sr, a1, n, len(head))
    lead = min(max(0, a1 - a0), len(head), n)                                # ce qui précède le premier temps joue sur la fin de l'intro
    stop, last = int(round(p.end * sr)) + z, int(round(p.last * sr)) + z
    foot = np.zeros((0, 2), np.float32)
    if outro:
        e, h, g = float(outro), outro / 2, 10 ** (float(np.clip(quiet - 1, 0, 8)) / 20)
        foot = lay(loop, e, [(0, 1), (h - 0.02, 1), (h, 0), (e, 0)]) + lay(K, e, [(0, 0), (h - 0.02, 0), (h, 1), (e - 0.3, 1), (e, 0)])
        foot = (foot + lay(high, e, [(0, 0), (h - 0.02, 0), (h, 0.8), (h * 1.5 - 0.02, 0.45), (h * 1.5, 0), (e, 0)])) * g
        t = y[stop:min(last, stop + 2 * n)]
        if len(t):                                                           # ce qui résonne encore, sans ses graves
            from .mixer import split_bass
            e0 = min(stop, sr // 4)
            low = split_bass(y[stop - e0:stop + len(t)], 140.0, 260.0)[e0:]
            t = (t - low) * _ride(len(t), 1, [(0, 1), (len(t) * 0.3, 0.8), (len(t), 0.0)]) + low * _ride(len(t), 1, [(0, 1), (0.02 * sr, 0), (len(t) + 0.02 * sr, 0)])
            foot[:len(t)] += t[:len(foot)]
    begin, finish = (a1 if intro else max(z, min(a0, a1))), (stop if outro else last)
    out = np.concatenate([head, y[begin:finish], foot]).astype(np.float32)
    if lead:                                                                 # (ses graves attendent le dernier temps : deux kicks ne se marchent pas dessus)
        from .mixer import split_bass
        low = split_bass(y[a1 - lead:a1 + sr // 4], 140.0, 260.0)[:lead]
        late = np.clip((np.arange(lead) - (lead - 0.96 * beat)) / (0.01 * sr), 0, 1).astype(np.float32)[:, None]
        out[len(head) - lead:len(head)] += (y[a1 - lead:a1] - low * (1 - late)) * np.minimum(1, np.arange(lead) / max(1, int(0.004 * sr))).astype(np.float32)[:, None]
    at = len(head) + (a1 - begin)
    peak = max(float(np.abs(y).max()), 0.9)
    return Version(sr, _hold(out, peak), max(0, at) / sr, at / sr - p.one, (len(out) - len(foot)) / sr if outro else 0.0)


def _swell(y: np.ndarray, sr: int, at: int, bar: int, size: int) -> np.ndarray:
    """Le début du morceau, à l'envers et sans graves, qui gonfle pendant la dernière mesure."""
    from .mixer import split_bass
    out = np.zeros((size, 2), np.float32)
    x = y[at:at + bar]
    if len(x) < bar or size < bar:
        return out
    x = (x - split_bass(x, 400.0, 800.0))[::-1]
    k, z = int(0.03 * sr), x.copy()                                          # un peu de flou : on n'entend plus les notes, juste une montée
    for d, g in ((k, 0.6), (int(2.3 * k), 0.45), (int(3.9 * k), 0.3)):
        z[d:] += x[:-d] * g
    t = np.linspace(0, 1, bar, dtype=np.float32)[:, None]
    level = float(np.sqrt((z[:bar // 2] ** 2).mean()) + 1e-6)
    out[-bar:] = z * (t ** 2.5 * min(0.45, 0.09 / level) * np.minimum(1, (1 - t) * bar / (0.004 * sr)))
    return out


def _hold(y: np.ndarray, top: float) -> np.ndarray:
    """Retient seulement les pointes que les ajouts ont créées."""
    from .mixer import limiter
    return limiter(y / top, 1.0) * top


def load(path, stop=None) -> tuple[np.ndarray, int]:
    """Le morceau entier, en stéréo, à sa fréquence."""
    parts, sr = [], 0
    for y, sr in club.blocks(path, 10.0, stop):
        parts.append(y.copy())
    if stop is not None and stop.is_set():
        raise Stopped
    if not parts:
        raise Impossible("Ce fichier ne contient pas de son.")
    return np.concatenate(parts), sr


def mono(y: np.ndarray, sr: int) -> tuple[np.ndarray, int]:
    q = max(1, int(round(sr / analysis.TARGET_SR)))
    return analysis._half(np.ascontiguousarray(y), q), sr // q


# ======================================================================================
# Autour
# ======================================================================================
def has_kick(real: np.ndarray, mix: np.ndarray, sr: int, p: Plan, first: int, bars: int, at: int) -> bool:
    """Cette piste de batterie contient-elle le kick ? Le séparateur range ceux du hardstyle avec la basse. Les deux sons commencent à
    l'échantillon `at` du morceau."""
    from .mixer import split_bass
    beat = p.bar / 4 * sr
    hits, w = ((p.one + first * p.bar) * sr - at + np.arange(bars * 4) * beat).astype(int), int(beat * 0.3)

    def force(z: np.ndarray) -> float:
        low = split_bass(z, 120.0, 200.0)
        return sum(float((low[max(0, i):max(0, i) + w] ** 2).sum()) for i in hits)
    return force(real) > 0.25 * force(mix)


def carry(cues, v: Version, p: Plan) -> list[dict]:
    """Les repères du morceau, à leur place dans la nouvelle version, avec sa nouvelle intro et sa nouvelle outro."""
    def put(name: str, kind: str, pos: float) -> dict:
        return {"name": name, "pos": round(max(0.0, pos), 3), "kind": kind, "auto": structure.CUE_VERSION}
    out = []
    for c in cues or []:
        k, pos = structure.kind_of(c), float(c.get("pos") or 0) + v.shift
        auto = k in ("intro", "outro") and not c.get("manual")
        if k == "grid" or v.outro and pos >= v.outro - 0.05 or auto and (k == "intro" and v.start > 0.05 or k == "outro" and v.outro):
            continue
        out.append({**c, "pos": round(float(max(0.0, pos)), 3)})
    if v.start > 0.05:
        out.append(put("Intro", "intro", 0.0))
        if not any(abs(c["pos"] - v.start) < 0.1 for c in out):
            out.append(put("Départ", "custom", v.start))
    if v.outro:
        out.append(put("Outro", "outro", v.outro))
    beat = p.bar / 4
    one = p.one + v.shift
    k = int(np.floor(one / beat + 1e-4))
    return sorted(out, key=lambda c: c["pos"]) + [{"name": "Grille", "kind": "grid", "pos": round(max(0.0, one - k * beat), 4), "bpm": round(p.bpm, 3), "beat": -k % 4 + 1, "auto": structure.CUE_VERSION}]
