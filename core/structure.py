"""Repères automatiques pour DJ : Intro, Break, Montée, Drop, Outro (et Break 2, Drop 2…).

Pensé pour la musique électronique à 4 temps (house, techno, trance, hardstyle…). Tout le
morceau est lu à basse résolution (~11 kHz mono), puis :
1. la grille des temps est calée sur la grosse caisse (BPM affiné au centième) ;
2. le premier temps des mesures et des phrases de 8 mesures est retrouvé là où la musique
   change (les changements tombent sur les débuts de phrase) ;
3. le morceau est découpé en sections (grave, bas-médium, médium, aigus mesurés mesure par
   mesure), en préférant couper aux débuts de phrase ;
4. chaque section reçoit un rôle : les drops sont les sections pleines qui arrivent après
   un passage plus calme (ou un silence juste avant), le break est le début de ce passage,
   la montée est la partie où les aigus grimpent juste avant le drop, l'outro est la
   dernière baisse qui ne remonte plus.
Les positions sont calées sur les temps, comme le ferait un DJ, puis la grille est précisée au
millième (grille.py). Quand le premier temps n'est pas net, c'est noté dans la grille (« doubt ») et
temps.py tranche plus tard, en arrière-plan.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import grille, temps
from .analysis import _frames_stft

SR = 11025
N_FFT, HOP = 512, 128
FPS = SR / HOP
_LAG = -0.032       # décalage (s) entre l'attaque mesurée et le vrai début du temps (calibré)
CUE_VERSION = 3     # change quand la détection change : les anciens repères sont recalculés

# Types de repères (réglables un par un) et couleurs des hot cues dans rekordbox (R, V, B)
KINDS = ("intro", "break", "build", "drop", "outro")
KIND_LABELS = {"intro": "Intro", "break": "Break", "build": "Montée", "drop": "Drop", "outro": "Outro"}
KIND_COLORS = {"intro": (40, 226, 20), "break": (48, 90, 255), "build": (255, 214, 0),
               "drop": (230, 40, 40), "outro": (255, 140, 0), "custom": (200, 120, 255)}
CUE_COLORS = {"Intro": KIND_COLORS["intro"], "Break": KIND_COLORS["break"],
              "Montée": KIND_COLORS["build"], "Drop": KIND_COLORS["drop"], "Outro": KIND_COLORS["outro"]}
CUE_ORDER = ("Intro", "Break", "Montée", "Drop", "Outro")
BANDS = ((35, 160), (160, 600), (600, 2500), (2500, 5500))      # grave, bas-médium, médium, aigus
FAINT = 2.75                # en dessous : aucune pulsation nette (folk, jazz, piano…), même le tempo est à vérifier
UNSURE, SHARP = 0.6, 3.2    # hésitation sur le premier temps, et netteté de la pulsation, à partir desquelles temps.py tranche
_last: dict = {}            # valeurs intermédiaires (pour les tests et le réglage)


# ======================================================================================
# Repères : type, couleur, filtrage
# ======================================================================================
def kind_of(c: dict) -> str:
    """Type d'un repère (les repères des anciennes versions n'ont que le nom)."""
    k = c.get("kind")
    if k:
        return k
    name = str(c.get("name", "")).split(" ")[0].lower()
    return {"intro": "intro", "break": "break", "montée": "build", "build": "build",
            "drop": "drop", "outro": "outro", "grille": "grid"}.get(name, "custom")


def color_of(c: dict) -> tuple[int, int, int]:
    return KIND_COLORS.get(kind_of(c), KIND_COLORS["custom"])


def grid_of(cues) -> dict | None:
    """Grille de tempo trouvée par l'analyse (premier temps, BPM affiné, n° du temps)."""
    for c in cues or []:
        if kind_of(c) == "grid":
            return c
    return None


def visible(cues, kinds=None, auto: bool = True) -> list[dict]:
    """Repères à montrer/exporter : sans la grille, seulement les types cochés. Si `auto`
    est faux (repères automatiques désactivés), seuls ceux placés à la main restent."""
    out = []
    for c in cues or []:
        k = kind_of(c)
        if k in ("grid", "none") or float(c.get("pos", 0)) < 0:
            continue
        if kinds is not None and k in KINDS and k not in kinds:
            continue                                # type décoché
        if not auto and not c.get("manual"):
            continue                                # repères automatiques désactivés
        out.append(c)
    return sorted(out, key=lambda c: c["pos"])


def renumber(cues) -> list[dict]:
    """Renomme Drop, Drop 2, Drop 3… dans l'ordre du morceau (après une modification)."""
    out, count = [], {}
    for c in sorted(cues or [], key=lambda c: (kind_of(c) == "grid", c["pos"])):
        c = dict(c)
        k = kind_of(c)
        if k in KINDS:
            count[k] = count.get(k, 0) + 1
            c["name"] = KIND_LABELS[k] + (f" {count[k]}" if count[k] > 1 else "")
            c["kind"] = k
        out.append(c)
    return out


def place(cues, kind: str, pos: float, name: str = "", slot: int = -1) -> list[dict]:
    """Ajoute un repère placé à la main (calé sur le temps le plus proche). Tous les repères du
    morceau deviennent « à toi » : l'analyse ne les remplacera plus."""
    new = [dict(c, manual=True) if kind_of(c) != "grid" else c for c in cues or []]
    pos = snap(pos, cues)
    new = [c for c in new if kind_of(c) == "grid" or abs(c["pos"] - pos) > 0.05]
    new.append({"name": name or KIND_LABELS.get(kind, "Repère"), "pos": pos,
                "kind": kind if kind in KINDS else "custom", "manual": True})
    if 0 <= slot < 8:                                                  # posé sur un pad des platines : il y reste
        for c in new:
            if c.get("slot") == slot:
                c.pop("slot")
        new[-1]["slot"] = slot
    return renumber(new)


def remove(cues, cue: dict) -> list[dict]:
    """Retire un repère ; les autres deviennent « à toi » (l'analyse ne les remet plus)."""
    out = [dict(c, manual=True) if kind_of(c) != "grid" else c for c in cues or []
           if not (abs(float(c.get("pos", -9)) - float(cue.get("pos", -1))) < 1e-3
                   and kind_of(c) == kind_of(cue))]
    if not any(kind_of(c) != "grid" for c in out):
        out.append({"name": "", "pos": -1.0, "kind": "none", "manual": True})   # « aucun repère » voulu
    return renumber(out)


def outdated(cues) -> bool:
    """Repères automatiques d'une ancienne version (à recalculer). Jamais si l'utilisateur
    en a placé ou déplacé à la main."""
    if not cues:
        return False
    if any(c.get("manual") for c in cues):
        return False
    return any(int(c.get("auto") or 1) < CUE_VERSION for c in cues)


def snap(pos: float, cues) -> float:
    """Ramène une position au temps le plus proche de la grille (si elle est connue)."""
    g = grid_of(cues)
    if not g or not g.get("bpm"):
        return round(max(0.0, pos), 3)
    beat = 60.0 / float(g["bpm"])
    k = round((pos - float(g["pos"])) / beat)
    return round(max(0.0, float(g["pos"]) + k * beat), 3)


def loops(cues, beats: int = 16, kinds=None) -> list[dict]:
    """Boucles prêtes à l'emploi pour mixer : à l'intro et à l'outro (longueur en temps)."""
    g = grid_of(cues)
    if not g or not g.get("bpm") or beats <= 0:
        return []
    span = beats * 60.0 / float(g["bpm"])
    out = []
    for c in visible(cues, kinds):
        k = kind_of(c)
        if k in ("intro", "outro"):
            out.append({"name": f"Boucle {KIND_LABELS[k].lower()}", "pos": c["pos"],
                        "end": round(c["pos"] + span, 3), "kind": "loop"})
    return out


# ======================================================================================
# Caractéristiques par trame
# ======================================================================================
def _features(y: np.ndarray):
    """Énergie de 4 bandes par trame + attaques dans le grave (grosse caisse)."""
    freqs = np.fft.rfftfreq(N_FFT, 1.0 / SR)
    M = np.zeros((len(freqs), len(BANDS)), np.float32)
    for k, (a, b) in enumerate(BANDS):
        M[(freqs >= a) & (freqs < b), k] = 1.0
    bass_bins = np.nonzero(M[:, 0])[0]
    bands, flux = [], []
    prev = None
    for S in _frames_stft(y, N_FFT, HOP, chunk=1024):
        bands.append((S * S) @ M)
        lb = np.log1p(S[:, bass_bins] * 50.0)
        d = np.diff(np.vstack([lb[:1] if prev is None else prev[None, :], lb]), axis=0)
        flux.append(np.maximum(0, d).sum(axis=1))
        prev = lb[-1]
    return np.concatenate(bands).astype(np.float64), np.concatenate(flux).astype(np.float64)


def _beat_grid(onset: np.ndarray, bpm: float, punch: np.ndarray | None = None
               ) -> tuple[float, float, float] | None:
    """Affine le BPM et trouve la phase : renvoie (période en trames, phase, netteté)."""
    env = np.convolve(onset, [0.25, 0.5, 0.25], mode="same")
    env = env - np.convolve(env, np.ones(int(FPS)) / int(FPS), mode="same")
    env = np.maximum(env, 0)
    n = len(env)
    idx = np.arange(n)

    def score(period: float, phases: np.ndarray, exact: bool):
        pos = phases[:, None] + np.arange(int((n - 1) / period))[None, :] * period
        if exact:
            vals = np.interp(pos, idx, env, right=0.0)
        else:                                             # passe grossière : trame la plus proche
            vals = env[np.minimum((pos + 0.5).astype(np.int64), n - 1)]
        s = vals.mean(axis=1)
        i = int(np.argmax(s))
        return float(s[i]), float(phases[i]), float(s.mean())

    best = None
    for b in np.arange(bpm * 0.985, bpm * 1.015 + 0.025, 0.05):
        p = 60 * FPS / b
        sc, ph, _m = score(p, np.arange(0, p, 1.0), False)
        if best is None or sc > best[0]:
            best = (sc, p, ph)
    _sc, p0, ph0 = best
    sc, ph0, mean = score(p0, np.arange(0, p0, 0.25), True)      # toutes les phases, au quart de trame
    best, b0 = (sc, p0, ph0), 60 * FPS / p0
    k_mid = 0.5 * (n - 1) / p0
    for b in np.arange(b0 - 0.06, b0 + 0.062, 0.004):            # BPM au centième, phase suivie au milieu
        p = 60 * FPS / b
        c = (ph0 + k_mid * (p0 - p)) % p
        sc, ph, _m = score(p, (c + np.arange(-1.5, 1.51, 0.25)) % p, True)
        if sc > best[0]:
            best = (sc, p, ph)
    best = (*best, mean)
    sc, period, phase, mean = best
    sharp = sc / (mean + 1e-12)
    # Grosse caisse ou contretemps (basse « offbeat ») ? Si les deux grilles se valent,
    # on prend celle qui tombe sur la première attaque du morceau (presque toujours un kick).
    half = (phase + period / 2) % period
    k = np.arange(int((n - 1) / period))
    sc2 = float(np.interp(half + k * period, idx, env, right=0.0).mean())
    choice = 0
    if sc2 > 0.6 * sc and punch is not None:
        # le « coup » de la grosse caisse (60-200 Hz, 60 premières ms) départage le temps du contretemps
        def hit(ph):
            i = np.clip(np.round(ph + k[1:-1] * period).astype(int)[:, None] + np.arange(-1, 5)[None, :], 0, n - 1)
            return punch[i].mean(axis=1)
        e1, e2 = hit(phase), hit(half)
        loud = (e1 + e2) >= np.percentile(e1 + e2, 45)
        gap = 10 * np.log10((e1[loud].mean() + 1e-12) / (e2[loud].mean() + 1e-12))
        if abs(gap) >= 1.5:
            choice = 1 if gap > 0 else 2
    if choice == 2:
        phase = half
    elif choice == 0 and sc2 > 0.6 * sc:
        strong = np.nonzero(env > 0.3 * np.percentile(env, 99.5))[0]
        if strong.size:
            f0 = float(strong[0])

            def dist(ph):
                d = (f0 - ph) % period
                return min(d, period - d)
            if dist(half) < dist(phase) and dist(half) < period / 8:
                phase = half
    return period, phase, sharp


def _db(x: np.ndarray) -> np.ndarray:
    return 10 * np.log10(x + 1e-12)


def _downbeat(Bb: np.ndarray, Fb: np.ndarray, first: int, known: int | None = None) -> tuple[int, int, float]:
    """Indice du premier temps des mesures (0..3) et des phrases de 8 mesures (0..31), et l'hésitation entre les
    deux meilleurs choix (0 : aucun doute, 1 : à égalité). `known` : premier temps déjà connu."""
    X = np.column_stack([Bb, Fb])
    X = np.maximum(X, np.percentile(X, 95, axis=0) - 30)
    nb, W = len(X), 4
    c = np.vstack([np.zeros((1, X.shape[1])), np.cumsum(X, axis=0)])
    j = np.arange(W, nb - W)
    d = (c[j + W] - c[j]) / W - (c[j] - c[j - W]) / W
    nov = np.zeros(nb)
    nov[j] = np.abs(d[:, [0, 4]]).sum(axis=1) + 0.5 * np.abs(d[:, 1:4]).sum(axis=1)
    peaks = [k for k in range(2, nb - 2) if nov[k] >= 6.0 and nov[k] == nov[k - 2:k + 3].max()]
    h = np.zeros(4)
    for k in peaks:
        h[k % 4] += nov[k]
    if len(peaks) >= 3 and h.max() > 0:
        j4 = int(np.argmax(h))
        if h[first % 4] >= 0.9 * h[j4]:
            j4 = first % 4                          # ex aequo : le 1er son est souvent un 1er temps
    else:                                           # morceau sans changement net : 1er son
        j4 = first % 4
    order = np.sort(h)
    unsure = 1.0 if h.max() <= 0 else float(order[-2] / order[-1])
    if known is not None:
        j4, unsure = known, 0.0
    ph = np.zeros(8)
    for k in peaks:
        if (k - j4) % 4 == 0:
            ph[((k - j4) // 4) % 8] += nov[k]
    _last["bar_score"] = h.copy()
    return j4, j4 + 4 * int(np.argmax(ph)), unsure


# ======================================================================================
# Découpage en sections (programmation dynamique)
# ======================================================================================
_WEIGHTS = np.array([1.0, 0.6, 0.6, 0.8])       # grave, bas-médium, médium, aigus
_LAMBDA = 34.0                                  # coût d'une coupure (dB² pondérés)
_MINLEN = 2                                     # mesures


def _segment(X: np.ndarray, pen: np.ndarray) -> list[int]:
    """Découpe X (mesures × bandes, dB) en morceaux à peu près constants. Une coupure en
    b coûte pen[b] : les débuts de phrase coûtent moins cher. Renvoie les débuts."""
    n = len(X)
    if n <= _MINLEN * 2:
        return [0]
    Xw = X * np.sqrt(_WEIGHTS)[None, :]
    c1 = np.vstack([np.zeros((1, X.shape[1])), np.cumsum(Xw, axis=0)])
    c2 = np.concatenate([[0.0], np.cumsum((Xw ** 2).sum(axis=1))])
    best = np.full(n + 1, np.inf)
    best[0] = 0.0
    prev = np.zeros(n + 1, int)
    for j in range(_MINLEN, n + 1):
        i = np.arange(0, j - _MINLEN + 1)
        i = i[(i == 0) | (i >= _MINLEN)]
        s1 = c1[j] - c1[i]
        cost = (c2[j] - c2[i]) - (s1 ** 2).sum(axis=1) / (j - i)
        tot = best[i] + cost + np.where(i == 0, 0.0, pen[np.minimum(i, n - 1)])
        k = int(np.argmin(tot))
        best[j], prev[j] = tot[k], i[k]
    starts, j = [], n
    while j > 0:
        j = int(prev[j])
        starts.append(j)
    return sorted(set(starts))


def _build_start(E: np.ndarray, Es: np.ndarray, mel: np.ndarray, starts: list[int], lo: int,
                 d: int, after_break: bool) -> int | None:
    """Début de la montée avant le drop d (le passage calme va de lo à d). Deux façons de
    monter : l'énergie qui revient par palier après le creux du break (grave filtré, basse
    sans grosse caisse…), ou les aigus et médiums qui grimpent (roulement de caisse claire,
    riser). Une montée dure 4 à 16 mesures."""
    if d - lo < 6:
        return None
    m = lo + int(np.argmin(Es[lo:max(lo + 1, d - 1)]))
    bottom = float(Es[m])
    cands = {d - L for L in (16, 8, 4)}
    if after_break:
        cands |= {a for a in starts if d - 16 <= a <= d - 4}
    best, best_s = None, 0.0
    for c in sorted(cands):
        L = d - c
        if c <= lo + 1 or d - 1 - c < 3:
            continue
        step = after_break and c > m and E[c:min(d - 1, c + 4)].mean() >= bottom + 3.0 \
            and Es[c:d - 1].min() >= bottom + 1.5
        seg = mel[c:d - 1]
        slope = float(np.polyfit(np.arange(len(seg)), seg, 1)[0])
        rise_db = float(mel[max(c, d - 3):d].max() - mel[c:c + 2].mean())
        h = c + L // 2                              # ça doit déjà monter dans la 1re moitié
        early = float(mel[h - 2:h].mean() - mel[c:c + 2].mean())
        rising = slope * L >= 3.0 and rise_db >= 3.0 and early >= 1.0
        if not (step or rising):
            continue
        s = (3.0 if step else 0.0) + max(0.0, rise_db) + 0.1 * L
        if s > best_s + 0.5:
            best, best_s = c, s
    return best


# ======================================================================================
# Détection
# ======================================================================================
def detect(y: np.ndarray, bpm: float, feats=None, fixed: tuple | None = None) -> list[dict]:
    """Renvoie les repères [{"name": "Drop", "pos": 120.31, "kind": "drop"}, …] (secondes)
    plus la grille de tempo ({"kind": "grid", "pos": 1er temps, "bpm": …, "beat": 1..4}).
    `fixed` : (un temps en s, durée d'un temps, True si c'est un premier temps), quand la grille est déjà connue."""
    _last.clear()
    if not bpm or bpm < 60 or bpm > 250:
        return []
    if feats is not None:                 # spectres déjà calculés pour le tempo (même résolution)
        if len(feats.full) < 30 * FPS or feats.peak < 1e-4:
            return []
        P, onset, punch = feats.bands * 0.25, feats.kick, feats.punch
    else:
        if y.size < SR * 30:
            return []
        peak = float(np.max(np.abs(y)))
        if peak < 1e-4:
            return []
        P, onset = _features(y / peak)
        punch = P[:, 0]
    if fixed:
        period, sharp = fixed[1] * FPS, 9.0
        phase = ((fixed[0] + _LAG) * FPS) % period
    else:
        grid = _beat_grid(onset, bpm, punch)
        if grid is None:
            return []
        period, phase, sharp = grid
    if sharp < 1.6:                       # pas de pulsation franche (ambient, parlé…)
        return []
    n = len(onset)
    if phase > period - 3:                # le tout premier temps tombe juste avant 0 : on le garde
        phase -= period
    beats = np.arange(phase, n - period, period)
    if len(beats) < 64:
        return []

    # Énergie moyenne par temps, bande par bande
    edges = np.clip(np.round(np.append(beats, beats[-1] + period)).astype(int), 0, n)
    cs = np.vstack([np.zeros((1, P.shape[1])), np.cumsum(P, axis=0)])
    cnt = np.maximum(1, np.diff(edges))[:, None]
    Pb = (cs[edges[1:]] - cs[edges[:-1]]) / cnt
    Bb = _db(Pb)                                   # temps × bandes
    Fb = _db(Pb.sum(axis=1))
    nb = len(beats)

    # Premier temps des mesures et des phrases : les sections changent au début des mesures
    # (la basse qui revient au drop, le break qui commence…). On repère les changements nets
    # d'un temps à l'autre (moyenne des 4 temps suivants contre les 4 précédents) et on
    # regarde sur quel temps de la mesure ils tombent.
    audible = np.nonzero(Fb > Fb.max() - 35)[0]
    first = int(audible[0]) if audible.size else 0
    known = int(round(((fixed[0] + _LAG) * FPS - phase) / period)) % 4 if fixed and fixed[2] else None
    j4, j32, unsure = _downbeat(Bb, Fb, first, known)

    bar_starts = np.arange(j4, nb - 3, 4)
    nbar = len(bar_starts)
    if nbar < 24:
        return []
    Xb = Bb[bar_starts[:, None] + np.arange(4)[None, :]].mean(axis=1)      # mesures × bandes
    Fbar = Fb[bar_starts[:, None] + np.arange(4)[None, :]].mean(axis=1)
    loud = Fbar > Fbar.max() - 30
    a_bars = np.nonzero(loud)[0]
    first_bar = int(np.searchsorted(bar_starts, first - 3))
    first_bar = min(first_bar, nbar - 1)
    last_bar = int(a_bars[-1]) if a_bars.size else nbar - 1
    ref = np.percentile(Xb[loud] if loud.sum() >= 8 else Xb, 95, axis=0)
    Xc = np.maximum(Xb, ref - 30)                   # les silences ne pèsent pas plus que -30 dB

    # Niveau de chaque mesure : écart au plus fort, surtout dans le grave
    deficit = np.clip(ref - Xc, 0, 30)
    E = -(deficit @ np.array([0.45, 0.2, 0.15, 0.2]))
    mel = Xc[:, 1:].mean(axis=1)                    # contenu « mélodique » (sans le grave)

    p8 = ((j32 - j4) // 4) % 8                      # n° de mesure où commencent les phrases

    def grid_rank(b: int) -> int:
        r = (b - p8) % 8
        return 0 if r == 0 else 1 if r == 4 else 2 if r % 2 == 0 else 3

    pen = _LAMBDA * np.array([(1.0, 1.7, 3.0, 4.5)[grid_rank(b)] for b in range(nbar)])
    starts = _segment(Xc, pen)
    seg_bounds = list(zip(starts, starts[1:] + [nbar]))
    segE = np.array([E[a:b].mean() for a, b in seg_bounds])
    _last.update(starts=starts, E=E, segE=segE, p8=p8, nbar=nbar)

    def seg_at(b: int) -> int:
        return int(np.searchsorted(starts, b, side="right") - 1)

    # ---------------------------------------------------------------- sections hautes/basses
    long_segs = [k for k, (a, b) in enumerate(seg_bounds) if b - a >= 4]
    top = max((segE[k] for k in long_segs), default=float(segE.max()))
    hi_thr, lo_thr = top - 3.5, top - 6.0
    bass_ref = float(ref[0])
    Es = np.convolve(E, np.ones(2) / 2, mode="same")
    seg_hi = segE >= hi_thr

    def high_after(b: int) -> int:
        """Nombre de mesures pleines à partir de b (les creux de 1-2 mesures ne coupent pas)."""
        k = seg_at(b)
        end = b
        for kk in range(k, len(seg_bounds)):
            a2, b2 = seg_bounds[kk]
            if not seg_hi[kk] and b2 - a2 >= 3 and segE[kk] < top - 5.0:
                break
            end = b2
        return end - b

    runs = []                                       # passages moins pleins : (début, fin)
    k = 0
    while k < len(seg_bounds):
        if seg_hi[k]:
            k += 1
            continue
        k2 = k
        while k2 + 1 < len(seg_bounds) and not seg_hi[k2 + 1]:
            k2 += 1
        runs.append((seg_bounds[k][0], seg_bounds[k2][1]))
        k = k2 + 1

    # ---------------------------------------------------------------- drops et breaks
    # (drop, début du break ou None, sorte, force)
    found: list[tuple[int, int | None, str, float]] = []
    for ra, rb in runs:
        if rb > last_bar - 6 or high_after(rb) < 8:
            continue                                # rien de plein après : c'est l'outro
        if ra <= first_bar + 2:                     # l'intro elle-même
            # un vrai break après une intro (l'énergie retombe nettement avant le drop) ?
            sub = None
            for a, b in seg_bounds:
                if a < first_bar + 4 or a >= rb - 3:
                    continue
                if E[a:b].mean() <= E[first_bar:a].mean() - 4.0 and \
                        int((Es[a:rb] <= lo_thr).sum()) >= 3 and Es[a:rb].max() < hi_thr:
                    sub = a
                    break
            jump = float(segE[seg_at(rb)] - E[max(ra, rb - 8):rb].mean())
            if sub is not None and jump >= 4.0:
                found.append((rb, sub, "break", top - float(Es[sub:rb].min())))
            elif rb - first_bar >= 4 and segE[seg_at(rb)] >= top - 2.0 and jump >= 4.0:
                found.append((rb, None, "intro", jump))
            continue
        low = int((Es[ra:rb] <= lo_thr).sum())
        depth = top - float(Es[ra:rb].min())
        if (rb - ra >= 6 and low >= 4) or (rb - ra >= 4 and low >= 3 and depth >= 9.0):
            found.append((rb, ra, "break", depth + 0.2 * (rb - ra)))
        elif rb - ra <= 5 and rb >= first_bar + 8:  # silence juste avant le drop
            gap = Xc[rb:rb + 4, 0].mean() - Xc[ra:rb, 0].min()
            if gap >= 12.0 and Xc[rb:rb + 4, 0].mean() >= bass_ref - 4 and segE[seg_at(rb)] >= top - 2.0:
                found.append((rb, None, "gap", gap / 4))
    _last.update(found=list(found), runs=runs, top=top)
    found.sort(key=lambda f: (f[2] != "break", -f[3]))
    chosen: list[tuple[int, int | None, str, float]] = []
    for f in found:
        if len(chosen) >= 3:
            break                                   # 3 drops au plus : après un break d'abord
        if all(abs(f[0] - c[0]) >= 16 for c in chosen):
            chosen.append(f)
    chosen.sort()
    drops = [c[0] for c in chosen]
    if not drops:                                   # pas de drop franc : la plus forte montée du grave
        gain = np.full(nbar, -99.0)
        for b in range(max(4, int(nbar * 0.08)), min(nbar - 4, int(nbar * 0.7))):
            gain[b] = (0.7 * (Xc[b:b + 4, 0].mean() - Xc[b - 4:b, 0].mean()) +
                       0.3 * (Fbar[b:b + 4].mean() - Fbar[b - 4:b].mean()))
        b = int(np.argmax(gain))
        if gain[b] >= 2.0:
            chosen = [(b, None, "bass", 0.0)]
            drops = [b]

    # ---------------------------------------------------------------- montées
    cues: list[tuple[str, int]] = [("intro", first_bar)]
    for d, br, sort, _ in chosen:
        if br is not None:
            cues.append(("break", br))
        if sort == "break":
            build = _build_start(E, Es, mel, starts, br, d, True)
            if build is not None and build >= br + 3:
                cues.append(("build", build))
        cues.append(("drop", d))

    # ---------------------------------------------------------------- outro
    after = drops[-1] if drops else first_bar
    outro = None
    if drops:
        Ed = segE[seg_at(drops[-1])]
        hi = np.nonzero(np.convolve(E, np.ones(2) / 2, mode="same")[:last_bar + 1] >= Ed - 2.5)[0]
        hi = hi[hi >= after]
        cand = int(hi[-1]) + 1 if hi.size else None
        best, best_s = None, 0.0
        for k, (a, b) in enumerate(seg_bounds):
            if a < after + 8 or a > last_bar - 6:
                continue
            bef = slice(max(after, a - 8), a)
            later = slice(a, last_bar + 1)
            d_mel = mel[bef].mean() - mel[later].max() if a < last_bar else 0
            d_all = E[bef].mean() - E[later].mean()
            d_bass = Xc[bef, 0].mean() - Xc[later, 0].mean()
            if max(d_mel + 1.0, d_all, d_bass - 1.0) < 1.5:
                continue
            s = max(d_mel, d_all, 0.5 * d_bass) + (1.0 if grid_rank(a) == 0 else 0.0)
            if last_bar + 1 - a in (16, 32, 64):
                s += 1.0
            if cand is not None and abs(a - cand) <= 2:
                s += 1.0
            if s > best_s:
                best, best_s = a, s
        outro = best
    if outro is None:
        # Sinon : 32 mesures avant la fin du son, calé sur une phrase
        b = max(after + 16, last_bar + 1 - 32)
        r = (b - p8) % 8
        b = b - r if r <= 4 else b + 8 - r
        if after + 8 <= b <= last_bar - 8 and E[b:last_bar + 1].mean() <= E[b - 8:b].mean() + 1.0:
            outro = b                               # (pas si la fin est plus forte : un dernier drop)
    if outro is not None:
        cues.append(("outro", outro))

    # ---------------------------------------------------------------- noms et positions
    def t_of_bar(bar: int) -> float:
        return float(beats[bar_starts[bar]] / FPS) - _LAG

    out, seen, count = [], set(), {}
    for kind, bar in sorted(cues, key=lambda kb: (kb[1], KINDS.index(kb[0]))):
        if bar in seen or not 0 <= bar < nbar:
            continue
        seen.add(bar)
        count[kind] = count.get(kind, 0) + 1
        name = KIND_LABELS[kind] + (f" {count[kind]}" if count[kind] > 1 else "")
        out.append({"name": name, "pos": round(max(0.0, t_of_bar(bar)), 3), "kind": kind,
                    "auto": CUE_VERSION})
    t0 = float(beats[0] / FPS) - _LAG
    out.append({"name": "Grille", "kind": "grid", "pos": round(t0, 4), "bpm": round(60 * FPS / period, 3),
                "beat": int((-j4) % 4) + 1, "auto": CUE_VERSION,
                **({"doubt": 2 if sharp < FAINT else 1} if not fixed and (unsure > UNSURE or sharp < SHARP) or fixed and unsure > UNSURE else {})})
    _last.update(drops=drops, cues=cues, bar_starts=bar_starts, beats=beats)
    return out


def faint(cues) -> bool:
    """Aucune pulsation nette dans ce morceau ?"""
    g = grid_of(cues)
    return not g or g.get("doubt") == 2


def unsure(cues) -> bool:
    """La grille trouvée par le logiciel est-elle à faire confirmer par temps.py ?"""
    g = grid_of(cues)
    return bool(g and g.get("doubt")) and temps.available()


def second_look(y: np.ndarray, sr: int, bpm: float, cues: list[dict], stop=lambda: False) -> list[dict] | None:
    """Premier temps pas net : temps.py réécoute le morceau et tranche. Repères corrigés, ou None s'il a été arrêté.
    Les repères posés à la main ne bougent pas."""
    g = grid_of(cues)
    if not g:
        return cues
    per = 60.0 / float(g["bpm"])
    t0 = float(g["pos"]) + ((1 - int(g["beat"])) % 4) * per
    v = temps.judge(y, sr, t0, per, cues, stop)
    if v is None:
        return None
    g.pop("doubt", None)
    if not v["shift"] and not v["beat"]:
        return cues
    new = detect_audio(y, sr, bpm, None, (t0 + (v["shift"] + v["beat"]) * per, per))
    if not grid_of(new):
        return cues
    grid_of(new).pop("doubt", None)
    mine = [c for c in cues if c.get("manual")]
    return [grid_of(new), *[c for c in cues if kind_of(c) != "grid"]] if mine else new


def no_pulse(y: np.ndarray, sr: int, bpm: float, stop=lambda: False) -> tuple[float, list[dict]]:
    """Aucune grosse caisse nette (folk, jazz, piano…) : temps.py cherche les temps comme une oreille. (BPM, repères) ;
    le BPM reste celui d'avant si le réseau n'entend rien de régulier."""
    v = temps.find(y, sr, stop) if temps.available() else None
    if not v or not v["bpm"]:
        return bpm, []
    cues = detect_audio(y, sr, v["bpm"], None, (v["first"], 60.0 / v["bpm"])) if v["first"] is not None else []
    for c in cues:
        c.pop("doubt", None)
    return v["bpm"], cues


def detect_file(path: Path, bpm: float, stop=lambda: False) -> list[dict]:
    """Repères d'un fichier, avec la seconde écoute s'il y a un doute."""
    from .analysis import decode_full, features
    y, sr = decode_full(Path(path))
    cues = detect_audio(y, sr, bpm, features(y, sr))
    return second_look(y, sr, bpm, cues, stop) or cues if unsure(cues) else cues


def detect_audio(y: np.ndarray, sr: int, bpm: float, feats=None, down: tuple | None = None) -> list[dict]:
    """Repères à partir du morceau déjà décodé (decode), avec ses spectres s'ils sont prêts. `down` : (premier temps d'une
    mesure en s, durée d'un temps), quand temps.py l'a trouvé."""
    from .analysis import resample
    ready = feats is not None and abs(feats.fps - FPS) < 0.5
    low = y if ready else resample(y, sr, SR)
    cues = detect(low, bpm, feats if ready else None, (*down, True) if down else None)
    g = grid_of(cues)
    if not g:
        return cues
    t0, per = float(g["pos"]), 60.0 / float(g["bpm"])
    t1, p, drift, ok = grille.fine_grid(y, sr, t0, per)
    if not ok or drift or abs(p / per - 1) > 0.004:
        return _settle(cues, t0, per, t0, per)
    if abs(p / per - 1) * len(y) / sr > 0.12 * per and not down:             # le tempo n'était pas tout à fait le bon : on relit avec le vrai
        again = detect(low, 60.0 / p, feats if ready else None, (t1, p, False))
        if grid_of(again):
            if g.get("doubt"):
                grid_of(again)["doubt"] = g["doubt"]
            return _settle(again, float(grid_of(again)["pos"]), p, t1, p)
    return _settle(cues, t0, per, t1, p)


def _settle(cues: list[dict], t0: float, per: float, t1: float, p: float) -> list[dict]:
    """Repères posés sur la grille exacte : le temps n° n passe de t0 + n × per à t1 + n × p."""
    for c in cues:
        if kind_of(c) != "grid":
            c["pos"] = round(float(max(0.0, t1 + round((float(c["pos"]) - t0) / per) * p)), 3)
    g = grid_of(cues)
    k = round((t0 - t1) / p)                                 # le même temps qu'avant, à sa place exacte
    pos, beat = t1 + k * p, int(g["beat"])
    while pos < -0.005:
        pos, beat = pos + p, beat % 4 + 1
    while pos - p >= -0.005:
        pos, beat = pos - p, (beat - 2) % 4 + 1
    g.update(pos=round(float(max(0.0, pos)), 4), bpm=round(float(60.0 / p), 3), beat=beat)
    return cues


# ======================================================================================
# rekordbox : POSITION_MARK (hot cues A-H, memory cues, boucles)
# ======================================================================================
def rekordbox_marks(cues: list[dict], kinds=None, hot: bool = True, loop_beats: int = 0,
                    auto: bool = True, late: float = 0.0) -> list[dict]:
    """`late` : ce que rekordbox compte en plus au début de ce fichier (voir mp3.py)."""
    marks = []
    shown = visible(cues, kinds, auto)
    # 8 hot cues (A-H) au plus : d'abord l'intro, les drops, l'outro puis les breaks. Ceux posés sur un pad des
    # platines gardent leur lettre (même règle que `slots` dans app/ui/js/dj/table.js)
    prio = {"intro": 0, "drop": 1, "outro": 2, "break": 3, "custom": 3, "build": 4}
    slot = {}
    for i, c in enumerate(shown):
        if 0 <= int(c.get("slot", -1)) < 8 and int(c["slot"]) not in slot.values():
            slot[i] = int(c["slot"])
    left = [n for n in range(8) if n not in slot.values()]
    best = sorted((i for i in range(len(shown)) if i not in slot), key=lambda i: (prio.get(kind_of(shown[i]), 5), shown[i]["pos"]))[:len(left)]
    slot.update(zip(sorted(best), left))
    for i, c in enumerate(shown):
        start = f"{float(c['pos']) + late:.3f}"
        r, g, b = color_of(c)
        marks.append({"Name": c["name"], "Type": "0", "Start": start, "Num": "-1"})
        if hot and i in slot:
            marks.append({"Name": c["name"], "Type": "0", "Start": start, "Num": str(slot[i]),
                          "Red": str(r), "Green": str(g), "Blue": str(b)})
    if loop_beats and auto:
        for lp in loops(cues, loop_beats, kinds):
            marks.append({"Name": lp["name"], "Type": "4", "Start": f"{lp['pos'] + late:.3f}",
                          "End": f"{lp['end'] + late:.3f}", "Num": "-1"})
    return marks
