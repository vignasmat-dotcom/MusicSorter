"""Synchronisation entre tes PC, sans compte ni serveur : chaque PC dépose son propre fichier dans un
dossier partagé (OneDrive, Google Drive, Dropbox, clé USB…) et lit ceux des autres. Pour chaque
élément, la modification la plus récente gagne. Aucun morceau n'est copié, et les réglages propres à
un PC (dossiers, clés d'accès, taille de l'interface…) n'en sortent jamais."""
from __future__ import annotations

import json
import os
import platform
import re
import threading
import time
from dataclasses import asdict
from pathlib import Path

from . import learn, marks, regles, smart
from .config import APP_NAME, Settings, data_dir

FOLDER = f"{APP_NAME} synchro"
# Réglages propres à chaque PC, ou secrets : jamais partagés
LOCAL = {"source_dir", "dest_dir", "rb_xml", "sync_dir", "pc_name", "workers", "mini_geometry", "ui_scale", "settings_version",
         "acoustid_key", "audd_token", "lastfm_key", "discogs_token", "spotify_id", "spotify_secret", "contact_email", "view_mode", "watch_interval", "anim_mode",
         "backdrop", "backdrop_blur", "backdrop_dim", "touch_mode", "backup_dir", "backup_id", "backup_auto", "backup_days", "wiz_key", "ticketmaster_key", "concert_town", "concert_km", "lang"}
_lock = threading.RLock()


def pc_name(s: Settings) -> str:
    return (s.pc_name or platform.node() or "PC").strip()[:40]


def _file(folder: Path, name: str) -> Path:
    return folder / (re.sub(r"[^\w\-. ]+", "_", name) + ".json")


def _stamps_path() -> Path:
    return data_dir() / "synchro.json"


def _stamps() -> dict:
    try:
        d = json.loads(_stamps_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


def note_settings(s: Settings) -> None:
    """À appeler quand les réglages changent : date chaque réglage modifié."""
    with _lock:
        st = _stamps()
        known = st.setdefault("reglages", {})
        now = round(time.time(), 1)
        changed = False
        for k, v in asdict(s).items():
            if k in LOCAL:
                continue
            old = known.get(k)
            if old is None:
                known[k] = {"v": v, "t": 0}                 # valeur de départ : la plus faible
                changed = True
            elif old.get("v") != v:
                known[k] = {"v": v, "t": now}
                changed = True
        if changed:
            try:
                _write(_stamps_path(), st)
            except OSError:
                pass


def run(s: Settings) -> dict:
    """Dépose l'état de ce PC et reprend celui des autres. Renvoie un résumé pour l'interface."""
    if not s.sync_dir:
        raise ValueError("Choisis d'abord le dossier partagé.")
    base = Path(s.sync_dir)
    if not base.is_dir():
        raise FileNotFoundError(f"Dossier de synchro introuvable : {base}")
    folder = base if base.name == FOLDER else base / FOLDER
    folder.mkdir(exist_ok=True)
    with _lock:
        note_settings(s)
        me = pc_name(s)
        st = _stamps()
        others, got = [], {"marques": 0, "playlists": 0, "corrections": 0, "regles": 0, "reglages": []}
        for f in sorted(folder.glob("*.json")):
            if f == _file(folder, me):
                continue
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue                                   # en cours de copie par le cloud : la prochaine fois
            if not isinstance(d, dict) or d.get("app") != APP_NAME:
                continue
            others.append({"nom": d.get("pc") or f.stem, "t": d.get("t") or 0})
            got["marques"] += marks.get().merge(d.get("marques") or {})
            got["playlists"] += smart.merge(d.get("playlists") or [])
            got["corrections"] += learn.get().merge(d.get("corrections") or {})
            got["regles"] += regles.merge(d.get("regles") or [])
            mine = st.setdefault("reglages", {})
            for k, e in (d.get("reglages") or {}).items():
                if k in LOCAL or not hasattr(s, k) or not isinstance(e, dict):
                    continue
                if float(e.get("t") or 0) > float((mine.get(k) or {}).get("t") or 0):
                    if type(getattr(s, k)) is not type(e.get("v")) and not (
                            isinstance(getattr(s, k), float) and isinstance(e.get("v"), int)):
                        continue
                    mine[k] = {"v": e["v"], "t": e["t"]}
                    if getattr(s, k) != e["v"]:
                        setattr(s, k, e["v"])
                        got["reglages"].append(k)
        if got["reglages"]:
            s.save()
        st["dernier"] = round(time.time(), 1)
        _write(_stamps_path(), st)
        _write(_file(folder, me), {"app": APP_NAME, "pc": me, "t": round(time.time(), 1), "marques": marks.get().data,
                                   "playlists": smart.load_all(True), "corrections": learn.get().export(), "regles": regles.load_all(True),
                                   "reglages": st.get("reglages") or {}})
    return {"pc": me, "autres": others, "recu": got, "dossier": str(folder), "t": st["dernier"]}


def last() -> float:
    return float(_stamps().get("dernier") or 0)


def suggestions() -> list[dict]:
    """Dossiers partagés trouvés sur ce PC (OneDrive, Google Drive, Dropbox…)."""
    out = []
    home = Path.home()
    for name, p in (("OneDrive", os.environ.get("OneDrive") or home / "OneDrive"), ("OneDrive", os.environ.get("OneDriveCommercial") or ""),
                    ("Dropbox", home / "Dropbox"), ("Google Drive", home / "Google Drive"), ("Google Drive", "G:/Mon Drive"),
                    ("Google Drive", "G:/My Drive"), ("iCloud Drive", home / "iCloudDrive"), ("Nextcloud", home / "Nextcloud")):
        try:
            if p and Path(p).is_dir() and str(p) not in {o["dossier"] for o in out}:
                out.append({"nom": name, "dossier": str(p)})
        except OSError:
            continue
    return out
