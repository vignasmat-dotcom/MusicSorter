"""Change le rangement d'une bibliothèque déjà faite : de « par style » à « par artiste » (ou
l'inverse), ou après un changement de modèle. Les fichiers sont déplacés sur le même disque (donc
presque instantané), tout est noté dans l'historique et annulable."""
from __future__ import annotations

import shutil
from pathlib import Path

from .config import DUPLICATES_DIR, Settings
from .library import Journal, Library
from .model import Track
from . import genres, regles
from . import files
from .organizer import _unique, artist_folders, render, ruled


def preview(root: Path, s: Settings) -> list[tuple[Track, Path]]:
    """Déplacements à faire : [(morceau, nouveau chemin)]. Ne touche à rien."""
    root = Path(root)
    lib = Library(root)
    tracks = [t for t in lib.tracks() if DUPLICATES_DIR not in t.path.relative_to(root).parts[:1]]
    template = s.full_template
    if "{main_artist}" in template:
        rows = lib.existing_for_duplicates()
        top = template.startswith("{main_artist}")
        artist_folders(tracks, None, rows, s.unknown_genre, s.artist_min if top else 1)
    reserved: set[str] = set()
    there = files.Listing()
    moves = []
    targets = []
    rules = [r for r in regles.load_all() if r["then"] == "folder"]
    from .pipeline import doubt_of
    mapper = genres.GenreMapper()
    for t in tracks:
        t.doubt = doubt_of(t, s, mapper)                  # « À vérifier », si c'est réglé ainsi
        if rules:                                         # tes règles de dossier restent valables
            t._ruled = regles.decide(t, rules)
        target = root / ruled(t, render(template, t, s.unknown_genre, s.use_version_folders, s.version_plain))
        if str(target) == str(t.path):
            reserved.add(str(target).lower())
        else:
            targets.append((t, target))
    for t, target in targets:
        new = _unique(target, reserved, t.path, there)
        if str(new) != str(t.path):                       # (« Titre (2) » : le nom sans numéro est toujours pris, il reste où il est)
            moves.append((t, new))
    return moves


def apply(root: Path, s: Settings, moves: list[tuple[Track, Path]], log=print, progress=lambda *a: None,
          stop=None, on_move=lambda t, new: None) -> int:
    root = Path(root)
    lib = Library(root)
    journal = Journal(lib, kind="reorganiser")
    n, parents = 0, set()
    total = len(moves)
    progress(0, total, "Réorganisation")
    from .pipeline import _running
    _running(root, journal)                                      # (coupure de courant : on saura où on en était)
    with lib.batch():
        for i, (t, new) in enumerate(moves, 1):
            if stop is not None and stop.is_set():
                log("Réorganisation interrompue : ce qui est déjà déplacé reste en place (annulable).")
                break
            old = t.path
            if str(old) == str(new):
                continue
            try:
                new.parent.mkdir(parents=True, exist_ok=True)
                if str(old).lower() == str(new).lower() and str(old) != str(new):    # seule la casse change
                    tmp = old.with_name(old.name + ".tmp-ms")
                    old.rename(tmp)
                    tmp.rename(new)
                else:
                    if new.exists():
                        new = _unique(new, set(), old)
                    shutil.move(str(old), str(new))
            except OSError as e:
                log(f"⚠ {old.name} : {e}")
                continue
            journal.record("move", old, new)
            lib.move_entry(old, new)
            t.path = t.dest = new
            parents.add(old.parent)
            n += 1
            on_move(t, new)
            if i % 10 == 0 or i == total:
                progress(i, total, "Réorganisation")
    _running(root, None)
    for d in sorted(parents, key=lambda p: -len(p.parts)):       # dossiers devenus vides
        p = d
        while p != root and root in p.parents:
            try:
                for junk in ("folder.jpg", "Thumbs.db", "desktop.ini"):
                    f = p / junk
                    if f.exists() and len(list(p.iterdir())) == 1 and junk != "folder.jpg":
                        f.unlink()
                p.rmdir()
            except OSError:
                break
            p = p.parent
    try:
        lib.smart_playlists()
        if s.make_playlists:
            lib.make_playlists()
        if s.rb_export or (root / "rekordbox.xml").exists():
            from .pipeline import export_rekordbox
            export_rekordbox(root, s, log)
    except Exception as e:
        log(f"⚠ Playlists : {e}")
    log(f"✔ {n} morceau(x) déplacé(s). C'est annulable dans l'historique.")
    return n
