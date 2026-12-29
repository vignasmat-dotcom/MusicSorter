"""Outils pour DJ : morceaux compatibles, générateur de set, statistiques."""
from __future__ import annotations

import math
import os
import time
from collections import Counter
from pathlib import Path

from .model import ST_DONE, Track
from .versions import song_key

# ======================================================================================
# Compatibilité harmonique (roue Camelot) et tempo
# ======================================================================================
def camelot_parts(c: str) -> tuple[int, str] | None:
    c = (c or "").strip().upper()
    if len(c) >= 2 and c[-1] in "AB" and c[:-1].isdigit() and 1 <= int(c[:-1]) <= 12:
        return int(c[:-1]), c[-1]
    return None


def harmonic(c1: str, c2: str) -> tuple[float, str]:
    """Note (0..1) et nom de la transition entre deux codes Camelot."""
    a, b = camelot_parts(c1), camelot_parts(c2)
    if not a or not b:
        return 0.0, ""
    (n1, l1), (n2, l2) = a, b
    d = (n2 - n1) % 12                         # 0..11, sens horaire
    if l1 == l2:
        if d == 0:
            return 1.0, "même tonalité"
        if d == 1:
            return 0.9, "+1"
        if d == 11:
            return 0.9, "−1"
        if d == 2:
            return 0.6, "+2 (énergie)"
        if d == 7:
            return 0.45, "+7 (énergie)"
        if d == 10:
            return 0.45, "−2"
        return 0.0, ""
    if d == 0:
        return 0.85, "relative " + ("majeure" if l2 == "B" else "mineure")
    if (l1 == "A" and d == 1) or (l1 == "B" and d == 11):
        return 0.55, "diagonale"
    return 0.0, ""


def tempo_match(b1: float, b2: float, tolerance: float = 6.0) -> tuple[float, str]:
    """Note (0..1) et écart de tempo en %, en acceptant la moitié / le double."""
    if not b1 or not b2:
        return 0.5, ""
    best = None
    for f, tag in ((1.0, ""), (2.0, " (×2)"), (0.5, " (÷2)")):
        pct = (b2 * f - b1) / b1 * 100
        if best is None or abs(pct) < abs(best[0]):
            best = (pct, tag)
    pct, tag = best
    if abs(pct) > tolerance:
        return 0.0, f"{pct:+.1f} %{tag}"
    return 1.0 - 0.8 * abs(pct) / tolerance, ("même tempo" if abs(pct) < 0.5 else f"{pct:+.1f} %") + tag


def _energy_close(e1: int, e2: int) -> float:
    if not e1 or not e2:
        return 0.6
    return max(0.0, 1.0 - abs(e1 - e2) / 5.0)


def same_file(a: Track, b: Track) -> bool:
    try:
        return os.path.normcase(str(a.path)) == os.path.normcase(str(b.path)) or \
            (a.artist, a.title, round(a.duration)) == (b.artist, b.title, round(b.duration)) and bool(a.title)
    except Exception:
        return False


def compatible(target: Track, pool: list[Track], limit: int = 50) -> list[dict]:
    """Morceaux qui se mixent bien avec `target`, du meilleur au moins bon."""
    out = []
    for t in pool:
        if t is target or same_file(t, target):
            continue
        h, hl = harmonic(target.camelot, t.camelot)
        if h <= 0:
            continue
        b, bl = tempo_match(target.bpm, t.bpm)
        if b <= 0:
            continue
        style = 1.0 if target.genre and t.genre == target.genre else 0.0
        score = 0.5 * h + 0.3 * b + 0.1 * _energy_close(target.energy, t.energy) + 0.1 * style
        out.append({"track": t, "score": score, "key": hl, "tempo": bl,
                    "energy": (t.energy - target.energy) if t.energy and target.energy else None})
    out.sort(key=lambda r: -r["score"])
    return out[:limit]


# ======================================================================================
# Générateur de set
# ======================================================================================
CURVES = {
    "montée": "L'énergie monte du début à la fin",
    "vague": "Monte, redescend un peu, puis finit au sommet",
    "pic": "Monte jusqu'aux 3/4 puis redescend en douceur",
    "plateau": "Énergie stable et soutenue",
}


def curve_value(curve: str, x: float) -> float:
    """Énergie voulue (0..1) à la position x (0..1) du set."""
    x = min(1.0, max(0.0, x))
    if curve == "plateau":
        return 0.7
    if curve == "pic":
        return 0.25 + 0.75 * (x / 0.75) if x <= 0.75 else 1.0 - 0.4 * ((x - 0.75) / 0.25)
    if curve == "vague":
        return 0.25 + 0.6 * x + 0.15 * math.sin(x * 2 * math.pi * 1.5)
    return 0.2 + 0.8 * x                                   # montée


def build_set(pool: list[Track], minutes: float = 60, curve: str = "montée",
              start: Track | None = None, styles: set[str] | None = None,
              bpm_range: tuple[float, float] | None = None, play_bars: int = 0) -> list[dict]:
    """Enchaîne des morceaux compatibles (tonalité, tempo) en suivant une courbe d'énergie.
    `play_bars` : mesures jouées de chaque morceau (0 = presque en entier), pour viser la bonne durée."""
    items = []
    seen = set()
    for t in pool:
        if not t.bpm or not t.camelot:
            continue
        if styles and t.genre not in styles and t is not start:
            continue
        if bpm_range and not (bpm_range[0] <= t.bpm <= bpm_range[1]) and t is not start:
            continue
        k = (t.artist.lower(), t.title.lower(), round(t.duration)) if t.title else str(t.path)
        if k in seen:
            continue
        seen.add(k)
        items.append(t)
    if not items:
        return []
    energies = [t.energy for t in items if t.energy]
    e_lo, e_hi = (min(energies), max(energies)) if energies else (1, 10)
    if e_hi - e_lo < 2:
        e_lo, e_hi = max(1, e_lo - 1), min(10, e_hi + 1)
    target_secs = minutes * 60
    avg = sum(t.duration or 360 for t in items) / len(items)

    def played(t: Track) -> float:
        """Durée jouée : ~70 % du morceau, ou le nombre de mesures demandé."""
        whole = (t.duration or avg) * 0.7
        return min(whole, max(16, play_bars) * 240 / t.bpm + 15) if play_bars else whole
    n_wanted = max(2, min(len(items), round(target_secs / max(30.0, sum(map(played, items)) / len(items)))))

    def want(i: int) -> float:
        return e_lo + (e_hi - e_lo) * curve_value(curve, i / max(1, n_wanted - 1))

    if start is None or start not in items:
        bpms = sorted(t.bpm for t in items)
        median = bpms[len(bpms) // 2]
        start = min(items, key=lambda t: (abs((t.energy or 5) - want(0)) + abs(t.bpm - median) / 4))
    chain = [{"track": start, "key": "", "tempo": "", "free": False}]
    used = {id(start)}
    songs = {id(t): song_key(t.artist, t.title) for t in items}         # jamais deux versions du même titre
    done = {songs[id(start)]} - {""}
    cur = start
    elapsed = played(start)
    while elapsed < target_secs and len(chain) < len(items):
        i = len(chain)
        goal = want(i)
        best, best_score, best_info = None, -1e9, None
        for t in items:
            if id(t) in used or songs[id(t)] in done:
                continue
            h, hl = harmonic(cur.camelot, t.camelot)
            b, bl = tempo_match(cur.bpm, t.bpm, 6.0)
            free = h <= 0 or b <= 0
            e = t.energy or 5
            score = (0.45 * h + 0.25 * b + 0.3 * max(0.0, 1 - abs(e - goal) / 4)
                     - (0.6 if free else 0.0)
                     - (0.25 if t.artist and t.artist == cur.artist else 0.0))
            if curve != "plateau" and t.bpm < cur.bpm - 2:
                score -= 0.1                       # on évite de ralentir pendant la montée
            if score > best_score:
                best, best_score, best_info = t, score, (hl, bl, free)
        if best is None:
            break
        hl, bl, free = best_info
        chain.append({"track": best, "key": hl, "tempo": bl, "free": free})
        used.add(id(best))
        done |= {songs[id(best)]} - {""}
        cur = best
        elapsed += played(best)
    return chain


def relabel(chain: list[dict]) -> list[dict]:
    """Recalcule les transitions après avoir retiré ou déplacé un morceau."""
    for i, c in enumerate(chain):
        if i == 0:
            c.update(key="", tempo="", free=False)
            continue
        a, b = chain[i - 1]["track"], c["track"]
        h, hl = harmonic(a.camelot, b.camelot)
        s, sl = tempo_match(a.bpm, b.bpm, 6.0)
        c.update(key=hl, tempo=sl, free=h <= 0 or s <= 0)
    return chain


def track_file(t: Track) -> Path:
    """Le fichier à mettre dans une playlist : la copie rangée dans la bibliothèque si le morceau
    a déjà été rangé, sinon le fichier d'origine."""
    if t.dest and t.status == ST_DONE and Path(t.dest).exists():
        return Path(t.dest)
    return Path(t.path)


def save_m3u8(chain: list[dict], out: Path, title: str = "") -> Path:
    """Playlist .m3u8 avec chemins complets (rekordbox, Serato, VirtualDJ, Traktor… la lisent)."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#EXTM3U"]
    if title:
        lines.append(f"#PLAYLIST:{title}")
    for c in chain:
        t = c["track"]
        p = track_file(t)
        lines.append(f"#EXTINF:{int(t.duration or 0)},{t.artist} - {t.title}")
        lines.append(os.path.abspath(str(p)))
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def default_set_name() -> str:
    return "Set - " + time.strftime("%Y-%m-%d %Hh%M")


# ======================================================================================
# Statistiques
# ======================================================================================
def stats(tracks: list[Track]) -> dict:
    n = len(tracks)
    by_style = Counter(t.genre or "Inconnu" for t in tracks)
    by_cam = Counter(t.camelot for t in tracks if t.camelot)
    by_energy = Counter(t.energy for t in tracks if t.energy)
    bpms = [t.bpm for t in tracks if t.bpm]
    by_artist = Counter()
    for t in tracks:
        if t.artist:
            by_artist[t.artist] += 1
    size = 0
    for t in tracks:
        size += t.size or 0
    return {
        "count": n,
        "duration": sum(t.duration or 0 for t in tracks),
        "size": size,
        "covers": sum(1 for t in tracks if t.has_cover or t.cover_file or getattr(t, "_cover_embedded", False)),
        "lossless": sum(1 for t in tracks if t.lossless),
        "styles": by_style.most_common(),
        "camelot": dict(by_cam),
        "energy": dict(by_energy),
        "bpms": bpms,
        "artists": by_artist.most_common(8),
        "with_key": sum(1 for t in tracks if t.camelot),
    }


def bpm_histogram(bpms: list[float], width: int = 2) -> list[tuple[int, int]]:
    if not bpms:
        return []
    lo = int(min(bpms)) // width * width
    hi = int(max(bpms)) // width * width
    counts = Counter(int(b) // width * width for b in bpms)
    return [(b, counts.get(b, 0)) for b in range(lo, hi + width, width)]
