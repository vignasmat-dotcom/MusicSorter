"""Historique des actions de MusicSorter, avec annulation en plusieurs étapes.

Chaque action qui touche des fichiers (rangement, doublons isolés, noms nettoyés, conversions
en MP3, sets enregistrés) est notée dans le dossier de données, sous « historique » :
  <id>.json        description de l'action (type, date, nombre de fichiers, annulée ou non)
  <id>.ops.jsonl   les opérations, une par ligne, écrites au fur et à mesure
Les rangements et les doublons gardent leur journal dans la bibliothèque (.musicsorter) :
l'entrée de l'historique pointe simplement vers ce journal.
Les actions sans fichier (analyse, export rekordbox) sont aussi notées, pour mémoire.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

from .config import META_DIR, data_dir
from .textutil import accord

KINDS = {
    "ranger": "Rangement",
    "doublons": "Doublons isolés",
    "renommer": "Noms nettoyés",
    "reorganiser": "Bibliothèque réorganisée",
    "corriger": "Infos corrigées",
    "convertir": "Conversion en MP3",
    "set": "Set enregistré",
    "archiver": "Mis en archives",
    "mp3": "Remplacés par des MP3",
    "reparer": "Morceau réparé",
    "extended": "Extended maison",
    "analyse": "Analyse",
    "sauvegarder": "Sauvegarde",
    "export": "Export rekordbox",
}
ICONS = {"ranger": "⇲", "doublons": "⧉", "renommer": "✎", "reorganiser": "⇄", "convertir": "▣", "set": "✦",
         "analyse": "◎", "export": "⇪"}
UNDOABLE = {"ranger", "doublons", "archiver", "mp3", "renommer", "reorganiser", "corriger", "convertir", "set", "reparer", "extended"}
MAX_ENTRIES = 400                  # au-delà, les plus anciennes notes sans fichier sont effacées

_lock = threading.Lock()
_seq = 0


def hist_dir() -> Path:
    d = data_dir() / "historique"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _new_id() -> str:
    global _seq
    with _lock:
        _seq = (_seq + 1) % 1000
        return f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() // 1000 % 1000000:06d}{_seq:03d}"


def _write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ======================================================================================
class Action:
    """Une action en cours. Rien n'est écrit tant qu'aucune opération n'est notée (une action
    qui ne fait rien n'apparaît pas dans l'historique)."""

    def __init__(self, kind: str, label: str = "", detail: str = "", root: Path | str | None = None,
                 journal: Path | str | None = None):
        self.kind = kind
        self.label = label
        self.detail = detail
        self.root = str(root) if root else ""
        self.journal = str(journal) if journal else ""
        self.id = _new_id()
        self.count = 0
        self.started = False
        self.time = time.time()

    @property
    def meta_path(self) -> Path:
        return hist_dir() / f"{self.id}.json"

    @property
    def ops_path(self) -> Path:
        return hist_dir() / f"{self.id}.ops.jsonl"

    def _meta(self) -> dict:
        return {"id": self.id, "time": self.time, "kind": self.kind, "label": self.label,
                "detail": self.detail, "root": self.root, "journal": self.journal,
                "count": self.count, "undone": False}

    def start(self) -> None:
        """Inscrit l'action dans l'historique (appelé avec ou sans le verrou)."""
        if not self.started:
            self.started = True
            try:
                _write_json(self.meta_path, self._meta())
            except OSError:
                pass

    def record(self, op: str, src: Path | str | None, dst: Path | str) -> None:
        with _lock:
            self.start()
            self.count += 1
            try:
                with open(self.ops_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"op": op, "src": str(src) if src else None, "dst": str(dst)},
                                       ensure_ascii=False) + "\n")
            except OSError:
                pass

    def finish(self, label: str | None = None, detail: str | None = None) -> None:
        if label is not None:
            self.label = label
        if detail is not None:
            self.detail = detail
        if not self.started:
            return
        meta = _read_json(self.meta_path) or self._meta()
        meta.update(label=self.label, detail=self.detail, count=self.count)
        try:
            _write_json(self.meta_path, meta)
        except OSError:
            pass


def begin(kind: str, label: str = "", detail: str = "") -> Action:
    return Action(kind, label, detail)


def note(kind: str, label: str, detail: str = "") -> None:
    """Action sans fichier modifié (analyse, export…) : notée pour mémoire."""
    a = Action(kind, label, detail)
    a.start()
    _trim()


def register_journal(kind: str, root: Path, journal: Path, label: str = "") -> Action:
    a = Action(kind, label, "", root=root, journal=journal)
    a.start()
    return a


def _trim() -> None:
    metas = sorted(hist_dir().glob("*.json"))
    extra = len(metas) - MAX_ENTRIES
    for m in metas:
        if extra <= 0:
            break
        e = _read_json(m) or {}
        if e.get("kind") in UNDOABLE and not e.get("undone"):
            continue                       # une action encore annulable n'est jamais effacée
        for p in (m, m.with_suffix(".ops.jsonl")):
            try:
                p.unlink()
            except OSError:
                pass
        extra -= 1


# ======================================================================================
# Lecture
# ======================================================================================
def _journal_state(entry: dict) -> tuple[int, bool, bool]:
    """(nombre d'opérations, annulé ?, journal retrouvé ?) d'une entrée liée à un journal."""
    j = Path(entry["journal"])
    done = j.with_suffix(".annule")
    for p, undone in ((j, False), (done, True)):
        if p.exists():
            try:
                # (un morceau déplacé ET corrigé ne compte qu'une fois)
                n = sum(1 for line in p.read_text(encoding="utf-8").splitlines() if line.strip() and '"moved": true' not in line)
            except OSError:
                n = entry.get("count", 0)
            return n, undone, True
    return entry.get("count", 0), bool(entry.get("undone")), False


def entries() -> list[dict]:
    """Toutes les actions, de la plus récente à la plus ancienne."""
    out = []
    for m in hist_dir().glob("*.json"):
        e = _read_json(m)
        if not e or "kind" not in e:
            continue
        e["found"] = True
        if e.get("journal"):
            e["count"], e["undone"], e["found"] = _journal_state(e)
        elif e["kind"] in UNDOABLE:
            ops = m.with_suffix(".ops.jsonl")
            try:
                e["count"] = sum(1 for line in ops.read_text(encoding="utf-8").splitlines() if line.strip())
            except OSError:
                e["count"] = 0
        if e["kind"] == "mp3":                         # (deux opérations par fichier : l'original part, le MP3 arrive)
            e["count"] = (e["count"] + 1) // 2
        e["undoable"] = (e["kind"] in UNDOABLE and not e.get("undone") and e.get("count", 0) > 0
                         and e["found"])
        e["title"] = e.get("label") or KINDS.get(e["kind"], e["kind"])
        out.append(e)
    out.sort(key=lambda e: (e.get("time", 0), e["id"]), reverse=True)
    return out


def ops_of(entry: dict) -> list[dict]:
    if entry.get("journal"):
        j = Path(entry["journal"])
        p = j if j.exists() else j.with_suffix(".annule")
    else:
        p = hist_dir() / f"{entry['id']}.ops.jsonl"
    try:
        return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, ValueError):
        return []


def import_library(root: Path | str) -> int:
    """Ajoute à l'historique les rangements faits avant cette version (journaux de la
    bibliothèque qui n'y figurent pas encore)."""
    meta = Path(root) / META_DIR
    if not meta.is_dir():
        return 0
    known = set()
    for m in hist_dir().glob("*.json"):
        e = _read_json(m) or {}
        if e.get("journal"):
            known.add(os.path.normcase(str(Path(e["journal"]).with_suffix(""))))
    n = 0
    for p in sorted(list(meta.glob("journal-*.jsonl")) + list(meta.glob("journal-*.annule"))):
        if os.path.normcase(str(p.with_suffix(""))) in known:
            continue
        m = re.match(r"journal-(\d{8})-(\d{6})", p.stem)
        try:
            t = time.mktime(time.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")) if m else p.stat().st_mtime
        except (ValueError, OSError):
            t = time.time()
        a = Action("ranger", "", "", root=root, journal=p.with_suffix(".jsonl"))
        a.time = t
        a.id = time.strftime("%Y%m%d-%H%M%S", time.localtime(t)) + f"-{n:06d}imp"
        a.start()
        n += 1
    return n


# ======================================================================================
# Annulation
# ======================================================================================
def to_undo(target: dict, all_entries: list[dict]) -> list[dict]:
    """Actions à annuler pour revenir avant `target` : elle-même et toutes les actions plus
    récentes encore actives, de la plus récente à la plus ancienne."""
    out = []
    for e in all_entries:                  # déjà triées de la plus récente à la plus ancienne
        if e["undoable"]:
            out.append(e)
        if e["id"] == target["id"]:
            break
    return out


def _prune_dirs(dirs: set[Path], stop: Path | None) -> None:
    for d in sorted(dirs, key=lambda p: -len(p.parts)):
        p = d
        while p.exists() and (stop is None or (p != stop and stop in p.parents)):
            try:
                p.rmdir()
            except OSError:
                break
            p = p.parent


def undo(entry: dict, log=print) -> dict:
    """Annule une action. Renvoie {"count": n, "moved": {ancien chemin: chemin rétabli},
    "deleted": [fichiers supprimés]} pour mettre le tableau à jour."""
    changes = {"count": 0, "moved": {}, "deleted": []}
    ops = ops_of(entry)
    if entry.get("journal"):
        from .library import undo_journal
        for op in ops:
            if op["op"] in ("move", "copy") and op.get("src"):
                changes["moved"][op["dst"]] = op["src"]
            elif op["op"] == "create":
                if op.get("src"):                            # (un MP3 qui avait pris la place d'un original)
                    changes["moved"][op["dst"]] = op["src"]
                else:
                    changes["deleted"].append(op["dst"])
        changes["count"] = undo_journal(Path(entry["root"]), Path(entry["journal"]), log=log)
        # (ce qui est resté en place, comme un seul exemplaire, n'a pas bougé)
        changes["moved"] = {d: s for d, s in changes["moved"].items() if not os.path.exists(d)}
        if entry["kind"] in ("mp3", "reparer"):
            changes["count"] = (changes["count"] + 1) // 2
    else:
        n = 0
        dirs: set[Path] = set()
        for op in reversed(ops):
            dst = Path(op["dst"])
            src = Path(op["src"]) if op.get("src") else None
            try:
                if op["op"] in ("move", "rename") and src:
                    if dst.exists() and not src.exists():
                        src.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(dst), str(src))
                        changes["moved"][str(dst)] = str(src)
                        n += 1
                        if op["op"] == "move":
                            dirs.add(dst.parent)
                    elif not dst.exists():
                        log(f"Introuvable, rien à remettre : {dst.name}")
                    else:
                        log(f"Un fichier porte déjà l'ancien nom, gardé tel quel : {src.name}")
                elif op["op"] == "create":
                    if dst.exists():
                        dst.unlink()
                        changes["deleted"].append(str(dst))
                        n += 1
            except OSError as e:
                log(f"Impossible d'annuler {dst.name} : {e}")
        _prune_dirs(dirs, None)
        changes["count"] = n
    meta_p = hist_dir() / f"{entry['id']}.json"
    meta = _read_json(meta_p)
    if meta is not None:
        meta.update(undone=True, undo_time=time.time())
        try:
            _write_json(meta_p, meta)
        except OSError:
            pass
    return changes


def describe(entry: dict) -> str:
    """Résumé lisible d'une entrée (pour la liste)."""
    n = entry.get("count", 0)
    k = entry["kind"]
    if entry.get("label"):
        return accord(entry["label"])
    if k == "ranger":
        return f"Rangement de {n} fichier{'s' if n > 1 else ''}"
    if k == "doublons":
        return f"{n} doublon{'s' if n > 1 else ''} isolé{'s' if n > 1 else ''}"
    if k == "renommer":
        return f"{n} nom{'s' if n > 1 else ''} de fichier nettoyé{'s' if n > 1 else ''}"
    if k == "corriger":
        return f"Infos corrigées sur {n} fichier{'s' if n > 1 else ''}"
    if k == "mp3":
        return f"{n} fichier{'s' if n > 1 else ''} remplacé{'s' if n > 1 else ''} par un MP3"
    if k == "convertir":
        return f"{n} fichier{'s' if n > 1 else ''} converti{'s' if n > 1 else ''} en MP3"
    return KINDS.get(k, k)


def op_text(op: dict) -> str:
    src = Path(op["src"]).name if op.get("src") else ""
    dst = Path(op["dst"])
    o = op["op"]
    if o == "rename":
        return f"{src}  →  {dst.name}"
    if o == "copy":
        return f"Copie : {dst.parent.name}/{dst.name}"
    if o == "move":
        return f"Déplacé : {src}  →  {dst.parent.name}/{dst.name}"
    if o == "create":
        return f"Créé : {dst.name}"
    if o == "infos":
        return f"Infos changées : {dst.name}"
    return f"{o} : {dst.name}"
