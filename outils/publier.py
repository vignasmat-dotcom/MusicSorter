"""Envoie une nouvelle version à tous les MusicSorter installés.

    python3 outils/publier.py --depot /chemin/du/depot      (puis : git add, commit, push dans ce dépôt)

Le dépôt GitHub contient maj/derniere.json (l'annonce que chaque logiciel lit) et les fichiers .msmaj. Avant :
1. changer VERSION dans core/config.py, 2. écrire ce qui change dans app/nouveautes.json, 3. passer les tests.
Si outils/windows/moteur.txt a changé, il faut aussi --installateur : l'installateur complet est alors proposé."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "windows"))
import construire as C  # noqa: E402


def sheet(p: Path, name: str) -> dict:
    return {"fichier": name, "taille": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}


def mirror(depot: Path) -> None:
    """Le code du dépôt devient celui de cette version. Le reste du dépôt (maj, LICENSE…) ne bouge pas."""
    skip = shutil.ignore_patterns("__pycache__", "*.pyc", "*.tmp")
    for p in C.SRC.iterdir():
        if p.name.startswith(".") or p.name in ("maj", "__pycache__"):
            continue
        if p.is_dir():
            shutil.rmtree(depot / p.name, ignore_errors=True)
            shutil.copytree(p, depot / p.name, ignore=skip)
        else:
            shutil.copy2(p, depot / p.name)
    (depot / ".gitignore").write_text("__pycache__/\n*.pyc\n*.tmp\n", encoding="utf-8")
    (depot / ".gitattributes").write_text("* -text\n", encoding="utf-8")                      # les fichiers restent au bit près


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--depot", required=True)
    ap.add_argument("--travail", default=str(Path.home() / ".cache" / "musicsorter-windows"))
    ap.add_argument("--installateur", default="", help="fichier MusicSorter-Installer.exe à publier aussi")
    ap.add_argument("--installateur-url", default="", help="son adresse, s'il est dans une « release » GitHub")
    o = ap.parse_args()
    v, engine = C.version(), C.recipe()[0]
    news = json.loads((C.SRC / "app" / "nouveautes.json").read_text(encoding="utf-8")).get(v)
    if not news or not news.get("points"):
        sys.exit(f"Écris d'abord ce qui change dans app/nouveautes.json, sous « {v} ».")
    if not json.loads((C.SRC / "app" / "canal.json").read_text(encoding="utf-8")).get("url"):
        sys.exit("app/canal.json n'a pas d'adresse : les logiciels ne verraient pas les versions suivantes.")
    out = Path(o.depot) / "maj"
    out.mkdir(exist_ok=True)
    last = out / "derniere.json"
    old = json.loads(last.read_text(encoding="utf-8")) if last.exists() else {}
    num = lambda x: [int(n) for n in re.findall(r"\d+", x)]                                    # noqa: E731
    if old and num(old["version"]) >= num(v):
        sys.exit(f"La {old['version']} est déjà publiée : change VERSION dans core/config.py.")
    if old and engine > int(old.get("moteur") or 1) and not o.installateur:
        sys.exit("Le moteur a changé : donne aussi --installateur.")
    work = Path(o.travail)
    work.mkdir(parents=True, exist_ok=True)
    C.program(work / "programme")
    f = C.update_file(work / "programme", out)
    d = {"app": "MusicSorter", "version": v, "date": C.time.strftime("%Y-%m-%d"), "moteur": engine, **sheet(f, f.name), "nouveautes": news,
         "installateur": old.get("installateur") or {}}
    if o.installateur:
        exe = Path(o.installateur)
        if not o.installateur_url:
            shutil.copy2(exe, out / exe.name)
        d["installateur"] = sheet(exe, o.installateur_url or exe.name)
    for x in sorted(out.glob("*.msmaj"), key=lambda p: num(p.stem))[:-3]:                       # les trois dernières suffisent
        x.unlink()
    tmp = last.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(last)
    mirror(Path(o.depot))
    print(f"MusicSorter {v} prêt à partir : {f.name} ({f.stat().st_size / 1e6:.1f} Mo).")
    subprocess.run(["git", "-C", o.depot, "status", "--short"], check=False)


if __name__ == "__main__":
    main()
