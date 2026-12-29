"""Les mises à jour de MusicSorter installé.

Une mise à jour (.msmaj) est une version complète du programme, sans le moteur (Python), donc quelques Mo. Elle s'installe à
côté de celle qui tourne, dans versions\\<numéro>, et prend sa place au redémarrage. Chaque fichier est vérifié avant ; une
version qui ne démarre pas est mise de côté et la précédente revient toute seule (voir outils/windows/demarrage.py)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urljoin, urlparse

from . import files
from .config import APP_DIR, APP_NAME, VERSION, data_dir
from .errlog import log_error

EXT = ".msmaj"
BIG = 400_000_000                                 # au-delà, ce n'est pas une mise à jour de MusicSorter


class BadUpdate(Exception):
    """Fichier de mise à jour refusé (abîmé, pas pour ce logiciel, trop vieux…)."""


def number(v: str) -> tuple[int, ...]:
    n = [int(x) for x in re.findall(r"\d+", str(v))[:4]]
    return tuple(n + [0] * (4 - len(n)))


def root() -> Path | None:
    """Dossier d'installation, ou None si MusicSorter est lancé depuis un simple dossier."""
    r = os.environ.get("MUSICSORTER_RACINE")
    return Path(r) if r and (Path(r) / "versions").is_dir() else None


def engine() -> int:
    r = root()
    try:
        return int(json.loads((r / "moteur" / "moteur.json").read_text(encoding="utf-8"))["moteur"]) if r else 0
    except (OSError, ValueError, KeyError):
        return 0


def channel() -> str:
    """Adresse où les nouvelles versions sont annoncées (vide : seulement par fichier)."""
    try:
        return str(json.loads((APP_DIR / "app" / "canal.json").read_text(encoding="utf-8")).get("url") or "")
    except (OSError, ValueError):
        return ""


def news(version: str = VERSION) -> dict:
    try:
        return json.loads((APP_DIR / "app" / "nouveautes.json").read_text(encoding="utf-8")).get(version) or {}
    except (OSError, ValueError):
        return {}


# ======================================================================================
# Chercher et télécharger
# ======================================================================================
def _safe_url(u: str) -> str:
    p = urlparse(u)
    if p.scheme != "https" and not (p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost")):
        raise BadUpdate("adresse de mise à jour refusée (elle doit être en https)")
    return u


def look(url: str = "", timeout: float = 12) -> dict | None:
    """Dernière version annoncée, si elle est plus récente que celle-ci."""
    import requests
    url = url or channel()
    if not url:
        return None
    r = requests.get(_safe_url(url), params={"t": int(time.time() // 60)}, timeout=timeout, headers={"Cache-Control": "no-cache", "User-Agent": f"{APP_NAME}/{VERSION}"})
    r.raise_for_status()
    d = r.json()
    if d.get("app") != APP_NAME or not re.fullmatch(r"\d+(\.\d+){1,3}", str(d.get("version"))):
        raise BadUpdate("annonce de mise à jour illisible")
    if number(d["version"]) <= number(VERSION):
        return None
    big = d.get("installateur") or {}
    heavy = int(d.get("moteur") or 1) > engine() > 0                 # nouveau moteur : il faut l'installateur complet
    src = big if heavy else d
    if not re.fullmatch(r"[0-9a-f]{64}", str(src.get("sha256"))):
        raise BadUpdate("annonce de mise à jour incomplète")
    return {"version": d["version"], "date": str(d.get("date") or ""), "news": d.get("nouveautes") or {}, "heavy": heavy,
            "url": _safe_url(urljoin(url, str(src["fichier"]))), "sha256": src["sha256"], "size": int(src.get("taille") or 0)}


def fetch(offer: dict, progress=lambda f: None, stop=None) -> Path:
    """Télécharge et vérifie. Un fichier déjà là et intact n'est pas repris."""
    import requests
    d = data_dir() / "mises-a-jour"
    d.mkdir(parents=True, exist_ok=True)
    to = d / (f"MusicSorter-{offer['version']}" + (".exe" if offer["heavy"] else EXT))
    if to.exists() and digest(to) == offer["sha256"]:
        return to
    for old in d.iterdir():
        old.unlink(missing_ok=True)
    if files.free(d) < offer["size"] * 3 + 100_000_000:
        raise BadUpdate("pas assez de place sur le disque de Windows")
    tmp, h, n = to.with_suffix(".tmp"), hashlib.sha256(), 0
    with requests.get(offer["url"], stream=True, timeout=30, headers={"User-Agent": f"{APP_NAME}/{VERSION}"}) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for b in r.iter_content(1 << 16):
                if stop is not None and stop.is_set():
                    raise BadUpdate("arrêté")
                n += len(b)
                if n > BIG:
                    raise BadUpdate("fichier trop gros")
                h.update(b)
                f.write(b)
                progress(min(1.0, n / offer["size"]) if offer["size"] else 0)
    if h.hexdigest() != offer["sha256"]:
        files.drop(tmp)
        raise BadUpdate("téléchargement abîmé")
    os.replace(tmp, to)
    return to


def digest(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# ======================================================================================
# Installer
# ======================================================================================
def peek(path: Path) -> dict:
    """Fiche d'une mise à jour (version, nouveautés), après contrôle de sa forme."""
    try:
        with zipfile.ZipFile(path) as z:
            i = z.getinfo("maj.json")
            if i.file_size > 4_000_000 or sum(x.file_size for x in z.infolist()) > BIG:
                raise BadUpdate("ce fichier est bien trop gros")
            d = json.loads(z.read(i))
            names = {x.filename for x in z.infolist()} - {"maj.json"}
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
        raise BadUpdate("ce fichier n'est pas une mise à jour de MusicSorter, ou il est abîmé") from e
    if d.get("app") != APP_NAME or not re.fullmatch(r"\d+(\.\d+){1,3}", str(d.get("version"))) or not isinstance(d.get("fichiers"), dict):
        raise BadUpdate("ce fichier n'est pas une mise à jour de MusicSorter")
    if names != set(d["fichiers"]) or "musicsorter.py" not in names:
        raise BadUpdate("cette mise à jour est incomplète")
    for n in names:
        p = PurePosixPath(n)
        if p.is_absolute() or ".." in p.parts or "\\" in n or ":" in n or not n.isprintable():
            raise BadUpdate("cette mise à jour contient un chemin interdit")
    return d


def install(path: Path) -> str:
    """Installe un .msmaj à côté de la version qui tourne. Renvoie son numéro ; elle servira au prochain démarrage."""
    r = root()
    if r is None:
        raise BadUpdate("MusicSorter n'est pas installé avec l'installateur : lance MusicSorter-Installer.exe")
    d = peek(path)
    v = d["version"]
    if number(v) == number(VERSION):
        raise BadUpdate(f"tu as déjà la version {VERSION}")
    if number(v) < number(VERSION):
        raise BadUpdate(f"cette mise à jour ({v}) est plus ancienne que ta version ({VERSION})")
    if int(d.get("moteur") or 1) > engine():
        raise BadUpdate("cette version a besoin du nouvel installateur : télécharge MusicSorter-Installer.exe")
    to, tmp = r / "versions" / v, r / "versions" / (v + ".tmp")
    if not (_same_sheet(to, d)):
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        try:
            with zipfile.ZipFile(path) as z:
                for n, want in d["fichiers"].items():
                    b = z.read(n)                                         # (le zip vérifie aussi sa propre somme)
                    if hashlib.sha256(b).hexdigest() != want:
                        raise BadUpdate("cette mise à jour est abîmée, télécharge-la à nouveau")
                    p = tmp / n
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b)
                (tmp / "maj.json").write_bytes(z.read("maj.json"))        # en dernier : sans lui, la version est ignorée
            if to.exists():
                shutil.rmtree(to)
            files.settle(tmp, to)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    for n in ("refusee", "essais"):
        files.drop(to / n)
    _root_files(to, r)
    return v


def _same_sheet(to: Path, d: dict) -> bool:
    try:
        return json.loads((to / "maj.json").read_text(encoding="utf-8"))["fichiers"] == d["fichiers"]
    except (OSError, ValueError, KeyError):
        return False


def _root_files(to: Path, r: Path) -> None:
    """Le petit script de démarrage peut changer lui aussi."""
    new = to / "racine" / "demarrage.py"
    if new.exists():
        b = new.read_bytes()
        compile(b, "demarrage.py", "exec")                                # (jamais remplacé par un fichier illisible)
        cur = r / "demarrage.py"
        if not cur.exists() or cur.read_bytes() != b:
            tmp = r / "demarrage.py.tmp"
            tmp.write_bytes(b)
            os.replace(tmp, cur)


# ======================================================================================
# Redémarrer, confirmer, revenir en arrière
# ======================================================================================
def spawn(*args: str) -> None:
    """Relance MusicSorter ; la nouvelle fenêtre attend que celle-ci soit fermée."""
    r = root()
    if r is None:
        raise BadUpdate("MusicSorter n'est pas installé avec l'installateur")
    subprocess.Popen([str(r / "MusicSorter.exe"), "--apres", str(os.getpid()), *args], close_fds=True, cwd=str(r),
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def run_installer(exe: Path) -> None:
    """Nouveau moteur : l'installateur complet travaille sans fenêtre, puis rouvre MusicSorter."""
    r = root()
    if r is None:
        raise BadUpdate("MusicSorter n'est pas installé avec l'installateur")
    subprocess.Popen(f'"{exe}" /S /RELANCE /D={r}', close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))


def _good(r: Path) -> list[Path]:
    out = [p for p in (r / "versions").iterdir() if re.fullmatch(r"\d+(\.\d+){1,3}", p.name) and (p / "maj.json").exists()]
    return sorted(out, key=lambda p: number(p.name), reverse=True)


def previous() -> str:
    """Version d'avant, encore là pour y revenir."""
    r = root()
    return next((p.name for p in _good(r) if number(p.name) < number(VERSION) and (p / "ok").exists()), "") if r else ""


def go_back() -> str:
    v, r = previous(), root()
    if not v or r is None:
        raise BadUpdate("il n'y a pas de version précédente à remettre")
    for d in _good(r):                                                    # celle-ci, et celles entre les deux qui n'ont jamais marché
        if number(v) < number(d.name) <= number(VERSION):
            (d / "refusee").write_text("retour demandé", encoding="utf-8")
    files.drop(r / "versions" / v / "refusee")
    return v


def refused(v: str) -> bool:
    r = root()
    return bool(r and (r / "versions" / v / "refusee").exists())


def failed() -> str:
    """Version plus récente qui n'a pas démarré sur ce PC (dite une seule fois par lancement)."""
    r = root()
    for p in _good(r) if r else []:
        try:
            if number(p.name) > number(VERSION) and (p / "refusee").read_text(encoding="utf-8") != "retour demandé":
                return p.name
        except OSError:
            continue
    return ""


def waiting() -> str:
    """Version déjà installée, qui attend le prochain démarrage."""
    r = root()
    v = next((p.name for p in _good(r) if not (p / "refusee").exists()), "") if r else ""
    return v if v and number(v) > number(VERSION) else ""


def confirm() -> None:
    """La page s'est affichée : cette version marche. On garde les deux d'avant, le reste s'en va."""
    r = root()
    if r is None:
        return
    here = r / "versions" / VERSION
    try:
        if here.is_dir() and not (here / "ok").exists():
            (here / "ok").write_text(time.strftime("%Y-%m-%d %H:%M"), encoding="utf-8")
            files.drop(here / "essais")
        old = [p for p in _good(r) if number(p.name) < number(VERSION)]
        good = [p for p in old if (p / "ok").exists()]                    # (celles qui n'ont jamais marché ne servent plus à rien)
        for p in good[2:] + [p for p in old if p not in good] + list((r / "versions").glob("*.tmp")):
            shutil.rmtree(p, ignore_errors=True)
        for p in (data_dir() / "mises-a-jour").glob("MusicSorter-*"):     # déjà installée : le fichier ne sert plus
            if number(p.stem) <= number(VERSION):
                files.drop(p)
        if sys.platform.startswith("win"):
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\MusicSorter", 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, VERSION)
    except OSError as e:
        log_error("Confirmation de la version", e)
