"""Fabrique MusicSorter pour Windows, depuis Linux.

    python3 outils/windows/construire.py            -> sortie/MusicSorter-Installer.exe
    python3 outils/windows/construire.py --maj      -> sortie/MusicSorter-6.7.0.msmaj (la petite mise à jour)

Il faut : uv, pip, mingw-w64, nsis. Le moteur est gardé dans --travail et n'est refait que si moteur.txt change."""
from __future__ import annotations

import argparse
import compileall
import hashlib
import importlib.util
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent.parent
CODE = ["bin", "app", "core", "musicsorter.py", "cli.py", "styles.json", "README.md"]          # ce qui part chez les gens
UNCHECKED = py_compile.PycInvalidationMode.UNCHECKED_HASH                                  # jamais recompilé sur le PC : démarrage plus rapide


def run(*a, **k):
    subprocess.run([str(x) for x in a], check=True, **k)


def version() -> str:
    return re.search(r'^VERSION = "([\d.]+)"', (SRC / "core" / "config.py").read_text(encoding="utf-8"), re.M)[1]


def recipe() -> tuple[int, dict[str, str]]:
    d = {}
    for line in (HERE / "moteur.txt").read_text(encoding="utf-8").splitlines():
        p = line.split("#")[0].split()
        if p:
            d[p[0]] = p[1] if len(p) > 1 else ""
    return int(d.pop("moteur")), d


# ---------------------------------------------------------------- moteur
def engine(work: Path) -> Path:
    n, d = recipe()
    out, sig = work / "moteur", hashlib.sha256((HERE / "moteur.txt").read_bytes() + b"4").hexdigest()
    if (out / "moteur.json").exists() and json.loads((out / "moteur.json").read_text())["signature"] == sig:
        return out
    raw = work / "python"
    shutil.rmtree(out, ignore_errors=True)
    shutil.rmtree(raw, ignore_errors=True)
    run("uv", "python", "install", f"cpython-{d.pop('python')}-windows-x86_64-none", env={**os.environ, "UV_PYTHON_INSTALL_DIR": str(raw)})
    py = next(p for p in raw.iterdir() if p.is_dir() and not p.is_symlink() and (p / "python313.dll").exists())
    out.mkdir(parents=True)
    for f in ("python313.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll", "python.exe", "LICENSE.txt"):
        shutil.copy2(py / f, out / f)
    shutil.copytree(py / "DLLs", out / "DLLs", ignore=shutil.ignore_patterns("_test*", "_ctypes_test*", "*.pdb", "*.ico"))
    shutil.copytree(py / "tcl", out / "tcl", ignore=shutil.ignore_patterns("*.lib", "*.sh", "demos", "tzdata", "images", "tdbc*", "sqlite*", "thread*", "itcl*"))
    site = out / "site-packages"
    wheels = [f"{k}=={v}" if v else k for k, v in d.items() if k != "proxy_tools"]
    pip = [sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--no-compile", "--target", site, "--root-user-action=ignore"]
    run(*pip, "--only-binary=:all:", "--platform", "win_amd64", "--python-version", "3.13", *wheels)
    run(*pip, "proxy_tools")
    stdlib(py / "Lib", out / "python313.zip", work / "lib")
    prune(site)
    compileall.compile_dir(site, quiet=2, workers=0, invalidation_mode=UNCHECKED, stripdir=str(site), prependdir="site-packages")
    # Ce fichier fixe où Python cherche ses modules : ni le PC, ni un autre Python installé ne peuvent interférer.
    (out / "python313._pth").write_text("python313.zip\nDLLs\nsite-packages\n.\nimport site\n", encoding="utf-8")
    (out / "moteur.json").write_text(json.dumps({"moteur": n, "signature": sig}), encoding="utf-8")
    return out


def stdlib(lib: Path, to: Path, tmp: Path) -> None:
    """La bibliothèque standard en un seul fichier (des milliers de petits fichiers ralentissent l'installation et l'antivirus)."""
    shutil.rmtree(tmp, ignore_errors=True)
    drop = {"site-packages", "test", "tests", "idlelib", "ensurepip", "lib2to3", "turtledemo", "venv", "pydoc_data", "__pycache__", "__phello__", "_pyrepl", "curses"}
    shutil.copytree(lib, tmp, ignore=lambda d, names: [n for n in names if n in drop or n in ("turtle.py", "antigravity.py", "this.py")])
    compileall.compile_dir(tmp, quiet=2, workers=0, legacy=True, invalidation_mode=UNCHECKED, stripdir=str(tmp), prependdir="python313.zip")
    with zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(tmp.rglob("*")):
            if p.is_file() and p.suffix != ".py":
                z.write(p, p.relative_to(tmp).as_posix())


def prune(site: Path) -> None:
    for pat in ("numpy/**/tests", "numpy/f2py", "numpy/typing", "numpy/_pyinstaller", "numpy/random/lib", "numpy/_core/include", "numpy/_core/lib", "**/__pycache__",
                "PIL/_avif*", "PIL/AvifImagePlugin.py", "PIL/_imagingtk*", "webview/lib/pywebview-android.jar", "bin"):
        for p in list(site.glob(pat)):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    for p in list(site.rglob("*")):
        if p.is_file() and p.suffix in (".pyi", ".lib", ".a", ".pxd", ".h", ".c", ".pyx") or p.name in ("RECORD", "INSTALLER", "direct_url.json", "REQUESTED"):
            p.unlink()
    # la fenêtre de Windows : pywebview réclame les trois, même sur un PC 64 bits classique
    for need in ("webview/lib/Microsoft.Web.WebView2.Core.dll", "webview/lib/Microsoft.Web.WebView2.WinForms.dll", "pythonnet/runtime/Python.Runtime.dll", "clr_loader/ffi/dlls/amd64/ClrLoader.dll",
                 *(f"webview/lib/runtimes/{a}/native/WebView2Loader.dll" for a in ("win-x64", "win-x86", "win-arm64"))):
        if not (site / need).is_file():
            sys.exit(f"Il manque {need} : la fenêtre ne s'ouvrirait pas.")


# ---------------------------------------------------------------- programme
def program(to: Path) -> dict:
    """Copie le programme (déjà compilé) et écrit sa fiche maj.json, en dernier."""
    v, engine_no = version(), recipe()[0]
    assert importlib.util.MAGIC_NUMBER[:2] == (3571).to_bytes(2, "little"), "il faut Python 3.13 pour compiler"
    shutil.rmtree(to, ignore_errors=True)
    to.mkdir(parents=True)
    for n in CODE:
        a = SRC / n
        shutil.copytree(a, to / n, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")) if a.is_dir() else shutil.copy2(a, to / n)
    (to / "racine").mkdir()
    shutil.copy2(HERE / "demarrage.py", to / "racine" / "demarrage.py")        # le démarrage aussi peut être mis à jour
    for p in ("app", "core"):
        compileall.compile_dir(to / p, quiet=2, workers=0, invalidation_mode=UNCHECKED, stripdir=str(to), prependdir=v)
    for p in ("cli.py",):
        py_compile.compile(str(to / p), dfile=f"{v}/{p}", invalidation_mode=UNCHECKED)
    news = json.loads((SRC / "app" / "nouveautes.json").read_text(encoding="utf-8"))
    sheet = {"app": "MusicSorter", "version": v, "moteur": engine_no, "date": time.strftime("%Y-%m-%d"), "nouveautes": news.get(v) or {},
             "fichiers": {p.relative_to(to).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(to.rglob("*")) if p.is_file()}}
    (to / "maj.json").write_text(json.dumps(sheet, ensure_ascii=False, indent=1), encoding="utf-8")
    return sheet


def update_file(prog: Path, out: Path) -> Path:
    to = out / f"MusicSorter-{version()}.msmaj"
    tmp = to.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(prog / "maj.json", "maj.json")
        for p in sorted(prog.rglob("*")):
            if p.is_file() and p.name != "maj.json":
                z.write(p, p.relative_to(prog).as_posix())
    os.replace(tmp, to)
    return to


def launcher(to: Path, work: Path) -> None:
    w = work / "lanceur"
    shutil.rmtree(w, ignore_errors=True)
    w.mkdir()
    for f in ("lanceur.c", "lanceur.rc", "lanceur.manifest"):
        shutil.copy2(HERE / f, w / f)
    shutil.copy2(SRC / "app" / "ui" / "icone.ico", w / "icone.ico")
    v = version()
    run("x86_64-w64-mingw32-windres", "-c", "65001", "-DVERSION_4=" + ",".join((v.split(".") + ["0"] * 4)[:4]), f'-DVERSION_TXT=\\"{v}\\"', "lanceur.rc", "-O", "coff", "-o", "r.o", cwd=w)
    run("x86_64-w64-mingw32-gcc", "-municode", "-mwindows", "-Os", "-s", "-static", "-o", to, "lanceur.c", "r.o", "-lshell32", cwd=w)


def installer(work: Path, out: Path) -> Path:
    stage, v = work / "installation", version()
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    shutil.copytree(engine(work), stage / "moteur")
    program(stage / "versions" / v)
    launcher(stage / "MusicSorter.exe", work)
    shutil.copy2(HERE / "demarrage.py", stage / "demarrage.py")
    shutil.copy2(SRC / "app" / "ui" / "icone.ico", stage / "icone.ico")
    to = out / "MusicSorter-Installer.exe"
    size = sum(p.stat().st_size for p in stage.rglob("*") if p.is_file()) // 1024
    run("makensis", "-V2", "-INPUTCHARSET", "UTF8", f"-DVERSION={v}", f"-DV4={'.'.join((v.split('.') + ['0'] * 4)[:4])}", f"-DTAILLE={size}", f"-DSTAGE={stage}", f"-DSORTIE={to}", HERE / "installeur.nsi")
    return to


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--travail", default=str(Path.home() / ".cache" / "musicsorter-windows"))
    ap.add_argument("--sortie", default=str(SRC.parent / "sortie"))
    ap.add_argument("--maj", action="store_true", help="seulement la petite mise à jour")
    o = ap.parse_args()
    work, out = Path(o.travail), Path(o.sortie)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    program(work / "programme")
    print(update_file(work / "programme", out))
    if not o.maj:
        print(installer(work, out))
