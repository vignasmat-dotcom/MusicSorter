"""Démarrage de MusicSorter installé : choisit la version à lancer et revient à la précédente si la nouvelle plante.

    MusicSorter.exe               ce lanceur (ne change presque jamais)
    moteur\\                       Python et ses composants
    versions\\6.7.0\\               une version complète du programme (maj.json est écrit en dernier : sans lui, elle est incomplète)

Une mise à jour ajoute un dossier dans versions\\ : rien de ce qui tourne n'est remplacé."""
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
VERSIONS = os.path.join(ROOT, "versions")


def number(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4])


def read(p):
    try:
        with open(p, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def write(p, text):
    try:
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
    except OSError:
        pass


def candidates():
    """Versions complètes, la plus récente d'abord ; celles qui ont planté ou que tu as refusées passent après."""
    try:
        names = [n for n in os.listdir(VERSIONS) if re.fullmatch(r"\d+(\.\d+){1,3}", n)]
    except OSError:
        return []
    good = [n for n in names if os.path.exists(os.path.join(VERSIONS, n, "maj.json")) and os.path.exists(os.path.join(VERSIONS, n, "musicsorter.py"))]
    return sorted(good, key=lambda n: (not os.path.exists(os.path.join(VERSIONS, n, "refusee")), number(n)), reverse=True)


def box(text):
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, text, "MusicSorter", 0x10010)


def wait_for(pid):
    """Attend que la fenêtre d'avant soit vraiment fermée (elle enregistre son travail)."""
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x00100000, False, int(pid))
    if h:
        k.WaitForSingleObject(ctypes.c_void_p(h), 30000)
        k.CloseHandle(ctypes.c_void_p(h))


def choose(count=True):
    todo = candidates()
    for i, n in enumerate(todo):
        d = os.path.join(VERSIONS, n)
        if os.path.exists(os.path.join(d, "ok")) or i == len(todo) - 1:
            return n, d
        tries = int(read(os.path.join(d, "essais")) or 0)
        if tries >= 2:                                   # deux démarrages sans jamais afficher sa page : on reprend la version d'avant
            write(os.path.join(d, "refusee"), "ne démarre pas")
            continue
        if count:
            write(os.path.join(d, "essais"), str(tries + 1))
        return n, d
    return "", ""


def main():
    args = sys.argv[1:]
    if len(args) >= 2 and args[0] == "--apres":
        wait_for(args[1])
        args = args[2:]
    if sys.stdout is None:                               # programme à fenêtre : pas de console
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    name, d = choose(count=args[:1] != ["--quitter"])
    if not name:
        box("MusicSorter est incomplet.\n\nRéinstalle-le avec MusicSorter-Installer.exe. Ta musique, tes réglages et ta bibliothèque ne sont pas touchés.")
        return 1
    os.environ["MUSICSORTER_RACINE"] = ROOT
    os.environ["MUSICSORTER_PYTHON"] = os.path.join(ROOT, "moteur", "python.exe")
    if os.path.exists(os.path.join(d, "ok")):
        os.environ.pop("MUSICSORTER_ESSAI", None)
    else:
        os.environ["MUSICSORTER_ESSAI"] = "1"            # jamais affichée jusqu'ici : si elle plante, on revient en arrière
    sys.argv = [os.path.join(d, "musicsorter.py"), *args]
    sys.path.insert(0, d)
    import runpy
    try:
        runpy.run_path(sys.argv[0], run_name="__main__")
    except SystemExit as e:
        if e.code in (None, 0) or os.path.exists(os.path.join(d, "ok")):
            return e.code if isinstance(e.code, int) else 0
        return again(name, d, args, f"code {e.code}")
    except Exception as e:                               # noqa: BLE001
        import traceback
        write(os.path.join(ROOT, "demarrage.log"), time.strftime("%Y-%m-%d %H:%M:%S ") + name + "\n" + traceback.format_exc())
        if os.path.exists(os.path.join(d, "ok")):        # elle marchait : ce n'est pas la faute de la mise à jour
            box(f"MusicSorter n'a pas pu démarrer :\n\n{type(e).__name__} : {e}\n\nLe détail est dans :\n{os.path.join(ROOT, 'demarrage.log')}")
            return 1
        return again(name, d, args, str(e))
    return 0


def again(name, d, args, why):
    """Une version jamais vérifiée ne démarre pas : on la met de côté et on relance celle d'avant."""
    write(os.path.join(d, "refusee"), why)
    if len([n for n in candidates() if not os.path.exists(os.path.join(VERSIONS, n, "refusee"))]) == 0:
        box(f"MusicSorter {name} n'a pas pu démarrer :\n\n{why}")
        return 1
    import subprocess
    subprocess.Popen([os.path.join(ROOT, "MusicSorter.exe"), "--apres", str(os.getpid()), *args], close_fds=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
