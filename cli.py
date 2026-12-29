"""Utilisation en ligne de commande (pratique pour automatiser ou sur un serveur).

Exemples :
  python musicsorter.py trier ~/Téléchargements/Musique ~/Musique --simulation
  python musicsorter.py trier ./entrants ./bibliotheque --par artiste
  python musicsorter.py trier ./entrants ./bibliotheque --deplacer --modele "{genre}/{artist} - {title}"
  python musicsorter.py surveiller ./entrants ./bibliotheque
  python musicsorter.py annuler ./bibliotheque
  python musicsorter.py exporter ./bibliotheque bibliotheque.csv
  python musicsorter.py playlists ./bibliotheque
  python musicsorter.py trier ./en_vrac ./biblio --rekordbox-xml collection.xml --couleur energie
  python musicsorter.py rekordbox ./bibliotheque
"""
from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path

from core.config import TEMPLATES, Settings
from core.library import Library, undo_last
from core.model import ST_DUPLICATE, ST_ERROR
from core.pipeline import Pipeline, export_rekordbox, summary
from core.textutil import accord


_bar = [False]                                            # une barre est affichée, sans retour à la ligne


def _log(msg: str = "") -> None:
    """Un message ne se colle pas à la barre de progression : il prend sa place."""
    if _bar[0]:
        sys.stdout.write("\r" + " " * 64 + "\r")
        _bar[0] = False
    print(accord(str(msg)))


def _progress(done: int, total: int, phase: str) -> None:
    if not sys.stdout.isatty():                           # vers un fichier : la barre ne sert à rien
        return
    width = 30
    filled = int(width * done / max(1, total))
    sys.stdout.write(f"\r{phase:10s} [{'#' * filled}{'.' * (width - filled)}] {done}/{total}")
    sys.stdout.flush()
    _bar[0] = done < total
    if done >= total:
        sys.stdout.write("\n")


def _settings(args) -> Settings:
    s = Settings.load()
    s.source_dir = str(Path(args.source).expanduser())
    s.dest_dir = str(Path(args.destination).expanduser())
    if args.deplacer:
        s.mode = "move"
    if args.copier:
        s.mode = "copy"
    if args.par:
        s.sort_by = {"style": "style", "artiste": "artist"}[args.par]
    if args.modele:
        s.template, s.sort_by = TEMPLATES.get(args.modele, args.modele), "custom"
    if args.hors_ligne:
        s.online_lookup = False
    if args.sans_analyse:
        s.audio_analysis = False
    if args.sans_pochettes:
        s.fetch_covers = False
    if args.sans_tags:
        s.write_tags = False
    if args.sans_doublons:
        s.detect_duplicates = False
    if args.sans_playlists:
        s.make_playlists = False
    if args.recalculer:
        s.reanalyze = True
    if args.ecraser:
        s.overwrite_tags = True
    if args.cle_acoustid:
        s.acoustid_key = args.cle_acoustid
    if args.cle_lastfm:
        s.lastfm_key = args.cle_lastfm
    if args.paralleles:
        s.workers = args.paralleles
    if args.rekordbox_xml:
        s.rb_xml = str(Path(args.rekordbox_xml).expanduser())
        s.rb_use_data = True
    if args.sans_rekordbox:
        s.rb_export = False
    if args.couleur:
        s.color_mode = {"aucune": "none", "energie": "energy", "genre": "genre"}[args.couleur]
    if args.commentaire:
        s.comment_mode = {"aucun": "none", "camelot": "camelot_energy",
                          "camelot-bpm": "camelot_bpm_energy"}[args.commentaire]
    if args.tonalite:
        s.rb_key_notation = {"auto": "auto", "classique": "classic", "camelot": "camelot"}[args.tonalite]
    return s


def cmd_trier(args) -> int:
    s = _settings(args)
    p = Pipeline(s, log=_log, progress=_progress)
    paths = p.scan()
    _log(f"{len(paths)} fichier(s) audio trouvé(s) dans {s.source_dir}")
    tracks = p.analyze(paths)
    relocate = p.plan(tracks)
    print()
    for t in tracks:
        if t.status == ST_ERROR:
            print(f"  ✗ {t.path.name} : {t.error}")
            continue
        dest = t.dest
        try:
            dest = Path(t.dest).relative_to(s.dest_dir)
        except (ValueError, TypeError):
            pass
        tag = " [doublon]" if t.status == ST_DUPLICATE else ""
        info = " · ".join(x for x in (t.genre, t.key and f"{t.key} ({t.camelot})",
                                      t.bpm and f"{t.bpm:.0f} BPM",
                                      t.energy and f"énergie {t.energy}", t.color, t.rating_str,
                                      t.cues_summary) if x)
        print(f"  {t.path.name}\n      → {dest}{tag}\n        {info}")
    if args.simulation:
        print("\nSimulation : aucun fichier n'a été modifié.")
        return 0
    stats = p.apply(tracks, relocate)
    print(accord(summary(stats)))
    return 0


def cmd_surveiller(args) -> int:
    s = _settings(args)
    stop = threading.Event()
    p = Pipeline(s, log=_log, stop_event=stop)
    print("Ctrl+C pour arrêter.")
    try:
        p.watch()
    except KeyboardInterrupt:
        stop.set()
    return 0


def cmd_annuler(args) -> int:
    root = Path(args.destination).expanduser()
    undo_last(root)
    if (root / "rekordbox.xml").exists():
        export_rekordbox(root, Settings.load())
        print("rekordbox.xml mis à jour.")
    return 0


def cmd_rekordbox(args) -> int:
    s = Settings.load()
    if args.rekordbox_xml:
        s.rb_xml = str(Path(args.rekordbox_xml).expanduser())
    if args.tonalite:
        s.rb_key_notation = {"auto": "auto", "classique": "classic", "camelot": "camelot"}[args.tonalite]
    out, st = export_rekordbox(Path(args.destination).expanduser(), s)
    print(f"{out} : {st['morceaux']} morceaux, {st['playlists']} playlists.")
    from core.rekordbox import IMPORT_HELP
    print("\n" + IMPORT_HELP)
    return 0


def cmd_exporter(args) -> int:
    n = Library(Path(args.destination).expanduser()).export_csv(Path(args.fichier))
    _log(f"{n} morceau(x) exporté(s) dans {args.fichier}")
    return 0


def cmd_playlists(args) -> int:
    lib = Library(Path(args.destination).expanduser())
    lib.prune()
    _log(f"{lib.make_playlists()} playlist(s) générée(s).")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="musicsorter",
                                 description="Trie, complète et range automatiquement ta musique.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("source", help="dossier contenant la musique à trier")
        sp.add_argument("destination", help="dossier de la bibliothèque rangée")
        sp.add_argument("--deplacer", action="store_true", help="déplacer au lieu de copier")
        sp.add_argument("--copier", action="store_true", help="copier (par défaut)")
        sp.add_argument("--par", choices=("style", "artiste"), help="un dossier par style (par défaut) ou par artiste")
        sp.add_argument("--modele", help="modèle de dossiers ou nom d'un modèle prédéfini")
        sp.add_argument("--hors-ligne", action="store_true", help="ne pas chercher sur internet")
        sp.add_argument("--sans-analyse", action="store_true", help="ne pas calculer tonalité et BPM")
        sp.add_argument("--sans-pochettes", action="store_true")
        sp.add_argument("--sans-tags", action="store_true", help="ne pas écrire dans les fichiers")
        sp.add_argument("--sans-doublons", action="store_true")
        sp.add_argument("--sans-playlists", action="store_true")
        sp.add_argument("--recalculer", action="store_true", help="recalculer tonalité/BPM existants")
        sp.add_argument("--ecraser", action="store_true", help="remplacer les tags existants")
        sp.add_argument("--cle-acoustid")
        sp.add_argument("--cle-lastfm")
        sp.add_argument("--paralleles", type=int)
        sp.add_argument("--rekordbox-xml", help="collection exportée par rekordbox (BPM, tonalité, cues…)")
        sp.add_argument("--sans-rekordbox", action="store_true", help="ne pas créer rekordbox.xml")
        sp.add_argument("--couleur", choices=["aucune", "energie", "genre"], help="couleur rekordbox")
        sp.add_argument("--commentaire", choices=["aucun", "camelot", "camelot-bpm"],
                        help="commentaire façon Mixed In Key (8A - Energy 6)")
        sp.add_argument("--tonalite", choices=["auto", "classique", "camelot"],
                        help="notation des tonalités dans rekordbox")

    sp = sub.add_parser("trier", help="analyser et ranger un dossier")
    common(sp)
    sp.add_argument("--simulation", action="store_true", help="afficher le résultat sans rien modifier")
    sp.set_defaults(func=cmd_trier)

    sp = sub.add_parser("surveiller", help="ranger automatiquement les nouveaux fichiers")
    common(sp)
    sp.set_defaults(func=cmd_surveiller)

    sp = sub.add_parser("annuler", help="annuler le dernier rangement")
    sp.add_argument("destination")
    sp.set_defaults(func=cmd_annuler)

    sp = sub.add_parser("exporter", help="exporter la bibliothèque en CSV (Excel)")
    sp.add_argument("destination")
    sp.add_argument("fichier")
    sp.set_defaults(func=cmd_exporter)

    sp = sub.add_parser("rekordbox", help="créer rekordbox.xml (collection + playlists) à importer")
    sp.add_argument("destination")
    sp.add_argument("--rekordbox-xml", help="ta collection rekordbox (pour la notation des tonalités)")
    sp.add_argument("--tonalite", choices=["auto", "classique", "camelot"])
    sp.set_defaults(func=cmd_rekordbox)

    sp = sub.add_parser("playlists", help="régénérer les playlists")
    sp.add_argument("destination")
    sp.set_defaults(func=cmd_playlists)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
