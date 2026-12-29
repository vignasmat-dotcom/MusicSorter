"""Les bords d'un morceau : le blanc avant le premier son, le blanc après le dernier, et une fin coupée
net (téléchargement interrompu, extrait, enregistrement arrêté trop tôt)."""
from __future__ import annotations

import numpy as np

LEAD = 0.6                         # secondes de blanc au début à partir desquelles c'est gênant
TAIL = 4.0                         # et à la fin
CUT = -9.0                         # dB : le dernier instant est presque aussi fort que ce qui précède


def measure(y: np.ndarray, sr: int) -> dict:
    """{"son": durée vraiment lue, "debut": s, "fin": s, "net": dB}. `net` compare le tout dernier instant aux 4 secondes d'avant :
    0 = le son s'arrête en plein élan, -40 = il s'éteint doucement."""
    k = max(1, int(sr * 0.01))
    n = len(y) // k
    if n < 300:
        return {}
    lev = 10 * np.log10((np.asarray(y[:n * k], np.float32).reshape(n, k) ** 2).mean(1) + 1e-12)
    loud = float(np.percentile(lev, 90))
    on = lev > max(-66.0, loud - 50)
    run = on[:-2] & on[1:-1] & on[2:]                                    # au moins 30 ms de son
    at = np.nonzero(run)[0]
    if not len(at):
        return {}
    first, last = int(at[0]), int(at[-1]) + 2
    before = lev[max(first, last - 400):max(first + 1, last - 5)]
    return {"son": round(len(y) / sr, 1), "debut": round(first * k / sr, 2), "fin": round((n - 1 - last) * k / sr, 2),
            "net": round(float(lev[last - 4:last + 1].mean() - np.median(before)), 1)}


def clock(sec: float) -> str:
    return f"{int(sec) // 60}:{int(sec) % 60:02d}"


def on_phrase(end: float, cues) -> bool:
    """La fin tombe-t-elle pile sur une phrase de 8 mesures ? (les edits de DJ s'arrêtent comme ça exprès)"""
    from . import structure
    g = structure.grid_of(cues)
    if not g or not g.get("bpm"):
        return False
    beat = 60.0 / float(g["bpm"])
    x = (end - float(g["pos"])) / beat + int(g.get("beat") or 1) - 1
    return abs(x / 32 - round(x / 32)) * 32 * beat < 0.16


def flaws(q: dict | None, duration: float, cues=None) -> list[list]:
    """Ce qui cloche aux bords : [["coupe" | "debut" | "fin", texte, secondes]]."""
    q = q or {}
    if "net" not in q:
        return []
    told = float(duration or 0)
    out, real = [], min(told, float(q.get("son") or told)) if told else float(q.get("son") or 0)
    end = real - float(q["fin"])
    broken = told - real > max(4.0, 0.02 * told)                             # le fichier s'annonce plus long qu'il n'est
    full = told if broken else float(q.get("officiel") or 0)                 # (sinon, la durée de la même version en ligne)
    miss = full - end if full else 0
    whole = bool(full) and abs(miss) < 5
    clean = q["net"] <= CUT or q["fin"] >= 1.5 or whole or on_phrase(end, cues)
    if end > 20 and (broken or not clean) and not q.get("normal"):
        out.append(["coupe", f"s'arrête net à {clock(end)}" + (f", il manque {clock(miss)}" if miss >= 5 else ""), round(max(0.0, miss), 1)])
    if q["debut"] >= LEAD and not q.get("normal"):
        out.append(["debut", f"{q['debut']:.1f} s de blanc au début".replace(".", ","), q["debut"]])
    if q["fin"] >= TAIL and not q.get("normal"):
        out.append(["fin", f"{q['fin']:.0f} s de blanc à la fin", q["fin"]])
    return out
