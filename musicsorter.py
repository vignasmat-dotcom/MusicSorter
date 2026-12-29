"""MusicSorter — point d'entrée.

  python musicsorter.py            -> l'application
  python musicsorter.py --help     -> ligne de commande
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Plusieurs morceaux sont écoutés en même temps : chaque calcul n'utilise qu'un cœur. Sinon ils se marchent
# dessus (16 morceaux × 16 fils sur un gros PC) et tout l'ordinateur rame. À fixer avant de charger numpy.
for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")

if sys.version_info < (3, 9):
    sys.exit("MusicSorter nécessite Python 3.9 ou plus récent.")


def _missing_modules():
    from importlib.util import find_spec                   # (sans les charger : démarrage plus rapide)
    return [pkg for mod, pkg in (("mutagen", "mutagen"), ("requests", "requests"), ("PIL", "Pillow"), ("numpy", "numpy"),
                                 ("soundfile", "soundfile")) if find_spec(mod) is None]


def _stop(text):
    """Arrêt expliqué : sous Windows il n'y a pas de console, donc une vraie boîte de message."""
    if sys.platform.startswith("win") and (sys.stderr is None or os.environ.get("MUSICSORTER_RACINE")):
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "MusicSorter", 0x10)
        sys.exit(1)
    sys.exit(text)


if __name__ == "__main__":
    missing = _missing_modules()
    if missing:
        _stop("Modules manquants : " + ", ".join(missing) + "\n\nSupprime le dossier « .venv » puis relance « Lancer MusicSorter (Windows) »."
              "\nOu bien :  python -m pip install -r requirements.txt")
    args = sys.argv[1:]
    modes = {"--app": "app", "--navigateur": "navigateur", "--serveur": "serveur"}
    if args and args[0] == "--quitter":
        from app.desktop import ask_quit
        sys.exit(ask_quit())
    update = next((a for a in args if a.lower().endswith(".msmaj")), "")      # double-clic sur une mise à jour
    if update:
        args = [a for a in args if a != update]
    if args and args[0] not in modes:
        import cli
        sys.exit(cli.main())
    port = int(args[1]) if len(args) > 1 and args[1].isdigit() else 0
    try:
        from app.desktop import main
        code = main(modes[args[0]] if args else "", port, update)
    except Exception as e:
        from core.errlog import log_error, path
        log_error("Démarrage", e)
        if os.environ.get("MUSICSORTER_ESSAI"):            # version toute neuve qui ne démarre pas : la précédente reprend sa place
            raise
        _stop(f"MusicSorter n'a pas pu démarrer :\n\n{type(e).__name__} : {e}\n\nLe détail est dans :\n{path()}")
    sys.exit(code)
