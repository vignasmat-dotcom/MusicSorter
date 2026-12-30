"""Séparer un morceau en voix, batterie, basse et mélodie, à la demande.

Le module (le réseau « HT Demucs » de Meta AI et le moteur de calcul de Microsoft, 330 Mo en tout) n'est pas livré avec le
logiciel : il se télécharge une seule fois, le jour où tu t'en sers. Chaque fichier est contrôlé (sha256) avant d'être gardé.
Le calcul se fait dans un petit programme à part (separateur.py), sur la carte graphique si elle le permet, sinon sur le
processeur. Le morceau d'origine n'est jamais modifié : les pistes vont dans « _Séparés »."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

from . import files
from .config import APP_NAME, STEMS_DIR, VERSION, data_dir
from .textutil import safe_component

MODEL = {"name": "htdemucs.onnx", "size": 306_596_873, "sha256": "30cc9f4757be87b9fec77230ff30d8c37bd52cf2bf20043bd51d4a1157e3e5dd",
         "url": "https://github.com/mixxxdj/demucs/releases/download/v4.0.1-28-g2e8f87e-onnxmodel/htdemucs.onnx"}
ENGINE = {"name": "moteur.whl", "size": 25_112_253, "sha256": "2f1031cb2281e5b27cca9efe0b9399317c7286e4d226f7a79d4ab79bbd94d19e",
          "url": "https://files.pythonhosted.org/packages/60/53/2bd2696fac19cf8ca55496a0bcfe431f3aff9579eabbb0e231dc238acf6f/onnxruntime_directml-1.24.4-cp313-cp313-win_amd64.whl"}
REDIST = "https://aka.ms/vs/17/release/vc_redist.x64.exe"            # composant de Microsoft, s'il manque sur ce PC
KINDS = ("voix", "instrumental", "batterie", "basse", "melodie")
LABELS = {"voix": "Voix", "instrumental": "Instrumental", "batterie": "Batterie", "basse": "Basse", "melodie": "Mélodie"}
LIVE = (("voix", "batterie", "basse", "melodie"), ("voix", "instrumental"))         # ce qui, additionné, redonne le morceau
FORMATS = {"flac": ".flac", "mp3": ".mp3"}
SHEET = "pistes.json"
WORKER = Path(__file__).with_name("separateur.py")


class CannotSplit(Exception):
    """Message à montrer tel quel."""


class Stopped(Exception):
    pass


def folder() -> Path:
    return data_dir() / "separation"


# ======================================================================================
# Le module
# ======================================================================================
def _own_engine() -> bool:
    """Le moteur de calcul est déjà dans ce Python (ordinateur de développeur)."""
    from importlib.util import find_spec
    return find_spec("onnxruntime") is not None


def supported() -> bool:
    return _own_engine() or (sys.platform == "win32" and sys.version_info[:2] == (3, 13) and sys.maxsize > 2 ** 32)


def _has(p: Path, part: dict) -> bool:
    try:
        return p.stat().st_size == part["size"]
    except OSError:
        return False


def _engine_ready() -> bool:
    return _own_engine() or (folder() / "moteur" / "pret.txt").exists()


def ready() -> bool:
    return supported() and _has(folder() / MODEL["name"], MODEL) and _engine_ready()


def to_download() -> int:
    """Octets qui restent à télécharger."""
    n = 0
    if not _has(folder() / MODEL["name"], MODEL):
        n += MODEL["size"] - _partial(MODEL)
    if not _engine_ready():
        n += ENGINE["size"] - _partial(ENGINE)
    return n


def _partial(part: dict) -> int:
    try:
        return min(part["size"], (folder() / (part["name"] + ".part")).stat().st_size)
    except OSError:
        return 0


def _get(part: dict, progress, stop: threading.Event) -> Path:
    """Télécharge un fichier du module ; un téléchargement coupé reprend où il en était."""
    import requests
    d = folder()
    to, tmp = d / part["name"], d / (part["name"] + ".part")
    for go in range(6):
        have = _partial(part)
        h = hashlib.sha256()
        if have:
            with open(tmp, "rb") as f:
                for b in iter(lambda: f.read(1 << 20), b""):
                    h.update(b)
        try:
            if have < part["size"]:
                head = {"User-Agent": f"{APP_NAME}/{VERSION}", "Accept-Encoding": "identity", **({"Range": f"bytes={have}-"} if have else {})}
                with requests.get(part["url"], stream=True, timeout=30, headers=head) as r:
                    if have and r.status_code != 206:                       # ce site ne sait pas reprendre : on recommence
                        have, h = 0, hashlib.sha256()
                    if r.status_code not in (200, 206):
                        raise CannotSplit(f"Téléchargement impossible (le site répond {r.status_code}). Réessaie plus tard.")
                    with open(tmp, "ab" if have else "wb") as f:
                        for b in r.iter_content(1 << 18):
                            if stop.is_set():
                                raise Stopped
                            have += len(b)
                            if have > part["size"]:
                                break
                            f.write(b)
                            h.update(b)
                            progress(have)
        except (requests.RequestException, OSError) as e:
            if go == 5:
                raise CannotSplit("Connexion coupée pendant le téléchargement. Relance : il reprendra où il en était.") from e
            if stop.wait(2 + 3 * go):
                raise Stopped from e
            continue
        if have == part["size"] and h.hexdigest() == part["sha256"]:
            os.replace(tmp, to)
            return to
        if have >= part["size"]:                                            # pas le bon contenu : jamais gardé
            files.drop(tmp)
    raise CannotSplit("Le fichier téléchargé est abîmé. Réessaie plus tard.")


def install(progress=lambda done, total: None, stop: threading.Event | None = None) -> None:
    """Télécharge et contrôle le module, s'il n'est pas déjà là."""
    stop = stop or threading.Event()
    if not supported():
        raise CannotSplit("La séparation a besoin de MusicSorter installé avec son installateur, sur Windows 64 bits.")
    d = folder()
    d.mkdir(parents=True, exist_ok=True)
    total = to_download()
    if total and 0 <= files.free(d) < total * 2 + 300_000_000:
        raise CannotSplit("Pas assez de place sur le disque de Windows : il faut environ 1 Go de libre.")
    done = 0
    if not _engine_ready():
        base = _partial(ENGINE)
        w = _get(ENGINE, lambda n: progress(n - base, total), stop)
        done += ENGINE["size"] - base
        to = d / "moteur"
        with zipfile.ZipFile(w) as z:
            for i in z.infolist():
                p = i.filename
                if i.is_dir() or ".." in p or not p.startswith("onnxruntime/") or p.split("/")[1] in ("transformers", "quantization", "tools", "datasets", "backend"):
                    continue
                q = to / p
                q.parent.mkdir(parents=True, exist_ok=True)
                q.write_bytes(z.read(i))
        (to / "pret.txt").write_text(ENGINE["sha256"], encoding="utf-8")
        files.drop(w)
    if not _has(d / MODEL["name"], MODEL):
        base = _partial(MODEL)
        _get(MODEL, lambda n: progress(done + n - base, total), stop)


def remove() -> int:
    """Efface le module (il se retéléchargera au besoin). Renvoie la place libérée, en octets."""
    import shutil
    n = sum(p.stat().st_size for p in folder().rglob("*") if p.is_file()) if folder().exists() else 0
    shutil.rmtree(folder(), ignore_errors=True)
    return n


# ======================================================================================
# Séparer
# ======================================================================================
def place(root: Path, artist: str, title: str) -> tuple[Path, str]:
    """(dossier des pistes d'un morceau, début de leurs noms). Assez court pour Windows."""
    base = safe_component(f"{artist.split(',')[0].strip()} - {title}" if artist else title)[:90].rstrip(" .") or "Morceau"
    return Path(root) / STEMS_DIR / base, base


def names_of(base: str, kinds, fmt: str) -> dict[str, str]:
    return {k: f"{base} ({LABELS[k]}){FORMATS[fmt]}" for k in kinds}


def split(src: Path, out: Path, base: str, kinds, fmt: str = "flac", progress=lambda pct, left, device: None,
          stop: threading.Event | None = None, again: bool = False) -> dict:
    """Sépare `src` dans le dossier `out`. Renvoie {"files": {sorte: nom}, "device", "seconds", "dur"}."""
    stop = stop or threading.Event()
    kinds = [k for k in KINDS if k in kinds]
    if not kinds:
        raise CannotSplit("Choisis au moins une piste à garder.")
    size = 5_300_000 if fmt == "flac" else 2_400_000                         # (octets par minute et par piste, largement compté)
    names = names_of(base, kinds, fmt)
    out.mkdir(parents=True, exist_ok=True)
    if 0 <= files.free(out) < size * 12 * len(kinds):
        raise CannotSplit("Pas assez de place sur le disque de ta bibliothèque.")
    d = folder()
    args = {"src": str(src), "out": str(out), "model": str(d / MODEL["name"]), "engine": "" if _own_engine() else str(d / "moteur"),
            "kinds": kinds, "names": names, "fmt": fmt, "device": _device()}
    exe = os.environ.get("MUSICSORTER_PYTHON") or sys.executable
    if os.path.basename(exe).lower() == "pythonw.exe" and os.path.exists(exe[:-5] + ".exe"):
        exe = exe[:-5] + ".exe"
    env = {k: v for k, v in os.environ.items() if k not in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")}
    kw = {"creationflags": 0x08000000 | 0x00004000} if os.name == "nt" else {}                # sans fenêtre, et moins prioritaire que le reste
    p = subprocess.Popen([exe, str(WORKER), json.dumps(args)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, env=env, **kw)
    end, got, wrong, device = threading.Event(), {}, "", ""

    def guard():
        while not end.wait(0.2):
            if stop.is_set():
                p.kill()
                return
    threading.Thread(target=guard, daemon=True).start()
    try:
        for line in p.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            device = m.get("device") or device
            if "pct" in m:
                progress(float(m["pct"]), float(m.get("left") or 0), device)
            if m.get("done"):
                got = m
            if m.get("slow"):                                                  # cette carte graphique est plus lente que le processeur
                _device("cpu")
            wrong = m.get("error") or wrong
        p.wait(30)
    finally:
        end.set()
        if p.poll() is None:
            p.kill()
        p.stdout.close()
        p.stdin.close()
    if stop.is_set() or not got:
        for n in names.values():
            files.drop(out / (n + ".part"))
        if stop.is_set():
            raise Stopped
        if device == "carte graphique" and not again:                         # elle a tout fait planter : on recommence sans elle
            _device("cpu")
            return split(src, out, base, kinds, fmt, progress, stop, True)
        raise CannotSplit(_explain(wrong))
    sheet = {"files": names, "device": got.get("device"), "seconds": got.get("seconds"), "dur": got.get("dur"), "source": str(src)}
    old = read(out)
    if old:
        sheet["files"] = {**{k: n for k, n in old["files"].items() if (out / n).exists()}, **names}
    (out / SHEET).write_text(json.dumps(sheet, ensure_ascii=False), encoding="utf-8")
    return {**sheet, "made": names}


def _device(put: str = "") -> str:
    """« auto », ou « cpu » si la carte graphique a déjà échoué sur ce PC."""
    p = folder() / "appareil.txt"
    try:
        if put:
            p.write_text(put, encoding="utf-8")
        return p.read_text(encoding="utf-8").strip() or "auto"
    except OSError:
        return "auto"


def _explain(wrong: str) -> str:
    if "DLL" in wrong or "onnxruntime_pybind11_state" in wrong:
        return "REDIST"
    if "memory" in wrong.lower() or "alloc" in wrong.lower():
        return "Pas assez de mémoire : ferme d'autres programmes et réessaie (il en faut environ 4 Go)."
    return "La séparation s'est arrêtée" + (f" ({wrong})" if wrong else "") + "."


# ======================================================================================
# Les pistes déjà là
# ======================================================================================
_SEEN: dict[str, tuple] = {}


def read(d: Path) -> dict | None:
    """Fiche d'un dossier de pistes : seulement les fichiers encore présents. None s'il n'y en a plus."""
    p = d / SHEET
    try:
        st = p.stat()
        known = _SEEN.get(str(p))
        if not known or known[0] != (st.st_mtime_ns, st.st_size):
            known = _SEEN[str(p)] = ((st.st_mtime_ns, st.st_size), json.loads(p.read_text(encoding="utf-8")))
        s = known[1]
        there = {k: n for k, n in (s.get("files") or {}).items() if k in LABELS and "/" not in n and "\\" not in n and (d / n).exists()}
        return {**s, "files": there} if there else None
    except (OSError, ValueError, AttributeError):
        return None


def live(s: dict | None) -> tuple:
    """Les pistes qu'on peut couper en direct : ensemble, elles redonnent le morceau entier."""
    return next((L for L in LIVE if s and all(k in s["files"] for k in L)), ())


class Sound:
    """Les pistes d'un morceau côte à côte, dans un seul son à 4 ou 8 canaux : elles ne peuvent pas se décaler."""

    def __init__(self, d: Path, s: dict):
        import soundfile as sf
        self.paths = [str(d / s["files"][k]) for k in live(s)]
        self.channels = 2 * len(self.paths)
        with sf.SoundFile(self.paths[0]) as f:
            self.sr, self.frames = f.samplerate, f.frames

    def read(self, a: int, b: int) -> bytes:
        import numpy as np
        import soundfile as sf
        out = np.zeros((b - a, self.channels), "<i2")
        for i, p in enumerate(self.paths):
            with sf.SoundFile(p) as f:
                if a:
                    f.seek(min(a, f.frames))
                y = f.read(b - a, dtype="int16", always_2d=True)
            out[:len(y), 2 * i:2 * i + 2] = y
        return out.tobytes()
