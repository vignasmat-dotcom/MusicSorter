"""Configuration, chemins et réglages persistants de MusicSorter."""
from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_NAME = "MusicSorter"
VERSION = "8.1.0"
SETTINGS_VERSION = 10
ACCENT = "#1f93ff"                      # bleu des voyants, couleur de départ
CUE_KINDS = ("intro", "break", "build", "drop", "outro")   # voir core/structure.py

# Dossier du programme (là où se trouvent genres.json, musicsorter.py, ...)
APP_DIR = Path(__file__).resolve().parent.parent

AUDIO_EXTENSIONS = {
    ".mp3", ".flac", ".ogg", ".oga", ".opus",
    ".m4a", ".mp4", ".wav", ".aif", ".aiff",
}

# Dossiers spéciaux créés dans la destination
DUPLICATES_DIR = "_Doublons"
DOUBTS_DIR = "À vérifier"            # styles (ou artistes) pas assez sûrs, si le réglage est coché
PLAYLISTS_DIR = "_Playlists"
ARCHIVES_DIR = "_Archives"             # morceaux mis de côté : gardés, mais plus dans la bibliothèque
STEMS_DIR = "_Séparés"                # voix, batterie, basse et mélodie des morceaux séparés
MIX_DIR = "_Mix"                       # tes mix : ceux d'AutoMix, et ceux enregistrés sur les platines
META_DIR = ".musicsorter"
ASIDE = (DUPLICATES_DIR + "/", ARCHIVES_DIR + "/")      # rangés à côté : ils ne comptent plus dans la bibliothèque


_made: dict[str, float] = {}


def data_dir() -> Path:
    """Dossier de données utilisateur (cache, réglages)."""
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or Path.home()
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    d = Path(base) / APP_NAME
    now = time.monotonic()
    if now - _made.get(str(d), -60.0) > 5:                 # (demandé des milliers de fois : on ne vérifie pas à chaque fois)
        d.mkdir(parents=True, exist_ok=True)
        _made[str(d)] = now
    return d


# Modèles de rangement prêts à l'emploi.
#   {champ}       -> remplacé par la valeur (ou une valeur par défaut si absente)
#   [ ... ]       -> bloc optionnel : supprimé si un des champs qu'il contient est vide
#   {champ:02}    -> nombre complété avec des zéros (01, 02, ...)
#   "/"           -> séparateur de dossiers
TEMPLATES = {
    "Style / Artiste - Titre":
        "{style}/[{artist} - ]{title}",
    "Style / Camelot - Artiste - Titre":
        "{style}/[{camelot} - ][{artist} - ]{title}",
    "Style / Artiste / Album / Piste - Titre":
        "{style}/{albumartist}/[{year} - ]{album}/[{discnumber}-][{tracknumber:02} - ]{title}",
    "Style / Tonalité Camelot / Artiste - Titre":
        "{style}/{camelot}[ - {key}]/[{artist} - ]{title}",
    "Style / Énergie / Artiste - Titre":
        "{style}/[Énergie {energy:02}]/[{artist} - ]{title}",
    "DJ : Camelot / Tranche de BPM / Artiste - Titre":
        "{camelot}[ - {key}]/{bpm_range}/[{artist} - ]{title}[ ({bpm} BPM)]",
    "Couleur rekordbox / Style / Artiste - Titre":
        "{color}/{style}/[{artist} - ]{title}",
    "Décennie / Style / Artiste - Titre":
        "{decade}/{style}/[{artist} - ]{title}",
    "Lettre / Artiste / Album / Titre":
        "{initial}/{albumartist}/{album}/[{tracknumber:02} - ]{title}",
}
DEFAULT_TEMPLATE = TEMPLATES["Style / Artiste - Titre"]

# Rangement simple : un dossier par style ou par artiste, avec au besoin un second niveau
SORT_BY = ("style", "artist", "custom")
SORT_LEVELS = {                      # second niveau de dossiers
    "": "",
    "artist": "{main_artist}",
    "style": "{style}",
    "version": "{version}",
    "camelot": "{camelot}",
    "energy": "[Énergie {energy:02}]",
    "mood": "[{mood}]",
    "voice": "[{voice}]",
    "bpm": "{bpm_range}",
    "decade": "{decade}",
    "album": "[{album}]",
    "label": "[{label}]",
}
NAME_FORMATS = {                     # nom des fichiers
    "artist_title": "[{artist} - ]{title}",
    "title": "{title}",
    "title_artist": "{title}[ - {artist}]",
    "camelot_artist_title": "[{camelot} - ][{artist} - ]{title}",
    "bpm_artist_title": "[{bpm} - ][{artist} - ]{title}",
    "camelot_bpm_artist_title": "[{camelot} - ][{bpm} - ][{artist} - ]{title}",
}
OTHER_ARTISTS = "Autres artistes"    # artistes avec trop peu de morceaux pour avoir leur dossier


def build_template(sort_by: str, sort_then: str = "", name_format: str = "artist_title", custom: str = "") -> str:
    """Modèle de rangement complet d'après les choix simples."""
    name = NAME_FORMATS.get(name_format) or NAME_FORMATS["artist_title"]
    if sort_by == "custom" and custom:
        return custom
    first = "{main_artist}" if sort_by == "artist" else "{style}"
    then = SORT_LEVELS.get(sort_then, "")
    return "/".join(x for x in (first, then if then != first else "", name) if x)

TEMPLATE_FIELDS = {
    "style": "Style musical (Tech House, Hard Techno, Rap FR...)",
    "genre_raw": "Style d'origine (tel que trouvé)",
    "artist": "Artiste(s)",
    "main_artist": "Artiste principal (sans les invités)",
    "albumartist": "Artiste de l'album",
    "album": "Album",
    "title": "Titre",
    "year": "Année",
    "decade": "Décennie (Années 1990...)",
    "tracknumber": "Numéro de piste",
    "discnumber": "Numéro de disque (si plusieurs)",
    "key": "Tonalité (Am, F#...)",
    "key_fr": "Tonalité en français (La mineur...)",
    "camelot": "Code Camelot (8A, 11B...)",
    "bpm": "Tempo (BPM)",
    "bpm_range": "Tranche de tempo (120-129 BPM)",
    "initial": "Première lettre de l'artiste",
    "label": "Label",
    "energy": "Énergie 1-10 (approximative)",
    "mood": "Ambiance (Joyeux, Sombre, Agressif, Planant)",
    "voice": "Voix (Chanté, Un peu de voix, Instrumental)",
    "color": "Couleur rekordbox",
    "rating": "Note (étoiles)",
    "remixer": "Remixeur",
    "mix": "Nom du mix (Extended Mix...)",
    "version": "Version : Original, Extended, Radio Edit, Remix, Mashup, Live…",
    "ext": "Extension du fichier",
}


NEW_STYLES = (("Hardstyle", ("Rawstyle", "Jumpstyle")), ("Hardcore", ("Uptempo", "Frenchcore")),
              ("House", ("Retro House",)), ("Trance", ("Dream House", "Acid Trance")), ("Techno", ("Rave",)), ("Rawstyle", ("Early Hardstyle",)),
              ("Jumpstyle", ("Tekstyle",)), ("Eurodance", ("Italodance", "Lento Violento")), ("Tech House", ("Latin Tech",)), ("Frenchcore", ("Tekno", "Hardtek")))


def insert_new_styles(order: list) -> list:
    order = list(order or [])
    if not order:
        return order
    for anchor, news in NEW_STYLES:
        if anchor == "Hardcore" and anchor not in order and "Hardstyle" in order:
            last = max(order.index(x) for x in ("Hardstyle", "Rawstyle", "Jumpstyle") if x in order)
            order.insert(last + 1, "Hardcore")
        if anchor not in order:
            continue
        at = order.index(anchor)
        for n in news:
            if n not in order:
                at += 1
                order.insert(at, n)
            else:
                at = max(at, order.index(n))
    return order


@dataclass
class Settings:
    source_dir: str = ""
    dest_dir: str = ""
    recursive: bool = True

    # Identification et métadonnées en ligne
    online_lookup: bool = True
    use_deezer: bool = True
    use_itunes: bool = True
    use_youtube: bool = True            # bootlegs, mashups, vieux titres
    use_audius: bool = True
    use_spotify: bool = True            # onglet Résultats, avec ta clé
    spotify_id: str = ""
    spotify_secret: str = ""
    use_musicbrainz: bool = True
    check_sound: bool = True            # compare le son de tes fichiers aux extraits des sites
    acoustid_key: str = ""
    audd_token: str = ""
    lastfm_key: str = ""
    contact_email: str = ""
    use_discogs: bool = True
    discogs_token: str = ""
    itunes_country: str = "US"
    overwrite_tags: bool = False        # remplacer album/année/... existants par ceux trouvés
    prefer_online_genre: bool = False   # le style trouvé en ligne prime sur celui du fichier
    guess_style_bpm: bool = False       # deviner le style d'un morceau « Électro » d'après son BPM
    style_by_ear: bool = True           # reconnaître au son les styles qu'internet ne connaît pas
    stems_format: str = "flac"          # pistes séparées : flac (parfait) ou mp3 (plus léger)
    stems_kinds: list = field(default_factory=lambda: ["voix", "instrumental", "batterie", "basse", "melodie"])       # celles qu'on garde
    find_voice: bool = True             # chercher où ça chante, en arrière-plan après l'analyse
    strip_ads: bool = True              # enlever la pub des packs (album, logo, liens)
    doubts_apart: bool = True           # un style pas sûr va dans « À vérifier », pas dans un mauvais dossier
    deep_search: bool = True            # recherche approfondie quand le style est inconnu ou vague
    clean_titles: bool = True           # retirer "(Official Video)", "[HD]", ...

    # Pochettes
    fetch_covers: bool = True
    replace_existing_cover: bool = True  # la pochette trouvée remplace celle du fichier
    embed_cover_on_analysis: bool = True # « Analyser » met déjà la pochette dans le fichier
    cover_size: int = 1000
    save_folder_cover: bool = False
    folder_cover_name: str = "folder.jpg"

    # Analyse audio
    audio_analysis: bool = True
    reanalyze: bool = False             # recalculer même si la tonalité/BPM existent déjà
    auto_cues: bool = True              # repères automatiques (Intro, Break, Montée, Drop, Outro)
    cue_kinds: list = field(default_factory=lambda: list(CUE_KINDS))   # types de repères affichés/exportés
    cue_hot: bool = True                # aussi en hot cues A-H dans rekordbox (en plus des memory cues)
    cue_loops: bool = True              # boucles prêtes à l'intro et à l'outro (rekordbox)
    cue_loop_beats: int = 16            # longueur de ces boucles, en temps
    rb_grid: bool = False               # grille de tempo (1er temps des mesures) dans rekordbox.xml
    convert_videos: bool = False        # convertir les vidéos en MP3 dès l'analyse
    mp3_bitrate: int = 320
    learn_corrections: bool = True      # retenir les styles corrigés à la main

    # Apparence
    lang: str = "fr"                    # langue de l'interface : fr | en | nl
    theme_mode: str = "light"           # light : plein jour | dark : nuit
    skin: str = "couleur"               # ambiance : couleur (celle de la pochette) | cabine | studio | nuit | neon | vinyle | rouge
    tint: str = ""                      # « couleur » : toujours la même (#rrggbb) au lieu de suivre la pochette
    accent: str = ACCENT
    backdrop: str = ""                  # ta photo en fond : signature de l'image gardée dans les réglages ("" : aucune)
    backdrop_blur: int = 35             # flou de 0 à 100
    backdrop_dim: int = 62              # assombrir (ou éclaircir, en clair), de 0 à 95
    touch_mode: str = "auto"            # gros boutons pour le doigt : auto | on | off
    view_mode: str = "list"             # list | covers
    group_by_style: bool = True         # liste groupée par style ou par artiste (en-têtes repliables)
    anim_mode: str = "auto"             # animations : auto | full | lite | off (auto : allégées si le PC ne suit pas)
    ui_scale: int = 100                 # taille de l'interface (%)

    # Ordre des styles choisi par l'utilisateur (tri du tableau, playlists rekordbox…)
    style_order: list = field(default_factory=list)

    # Générateur de set
    set_minutes: int = 60
    set_curve: str = "montée"
    set_source: str = "both"            # table | library | both

    version_first: str = "Extended"     # quand un titre existe en plusieurs versions : celle qui passe devant

    # Étoiles et étiquettes
    user_labels: list = field(default_factory=lambda: ["ouverture", "warm-up", "peak time", "after", "fin de set",
                                                       "vocal", "classique", "test"])
    labels_in_comment: bool = True      # étiquettes ajoutées au commentaire (visibles dans rekordbox)
    notes_in_comment: bool = False      # tes notes aussi

    # Mix
    mix_bars: int = 16                  # longueur des transitions (mesures)
    mix_bass_swap: bool = True          # échange des basses au milieu de la transition
    mix_level: bool = True              # même volume ressenti pour tous les morceaux du mix
    mix_voices: bool = True             # éviter que deux voix chantent en même temps pendant une transition
    mix_play_bars: int = 64             # AutoMix : durée de passage de chaque morceau (0 = en entier)

    # Qui joue près de chez toi
    concert_town: list = field(default_factory=list)      # [nom, région, pays, latitude, longitude]
    concert_km: int = 60
    ticketmaster_key: str = ""          # clé gratuite de developer.ticketmaster.com

    # Nouveautés et synchro
    news_auto: bool = False             # chercher les nouveautés au démarrage
    maj_auto: bool = True               # préparer les mises à jour toutes seules (elles s'installent au redémarrage)
    news_days: int = 60                 # sorties des N derniers jours
    follow_labels: list = field(default_factory=list)     # labels suivis
    sync_dir: str = ""                  # dossier partagé entre tes PC (OneDrive, Google Drive, clé USB…)
    pc_name: str = ""                   # nom de ce PC dans la synchro

    # Sauvegarde sur un autre disque
    backup_dir: str = ""                # dossier choisi ("" : pas de sauvegarde)
    backup_id: str = ""                 # numéro de la sauvegarde : retrouvée même si le disque change de lettre
    backup_auto: bool = True            # toute seule, quand le disque est branché
    backup_days: int = 1                # au plus une fois tous les N jours
    backup_stems: bool = False          # aussi les pistes séparées (elles se refont)

    # Ampoules WiZ
    wiz_key: str = ""                   # clé locale exportée par l'appli WiZ (ampoules récentes seulement)

    # Écriture et rangement
    write_tags: bool = True
    organize: bool = True
    mode: str = "copy"                  # "copy" ou "move"
    sort_by: str = "style"              # style | artist | custom (modèle « template »)
    sort_then: str = ""                 # second niveau de dossiers (voir SORT_LEVELS)
    name_format: str = "artist_title"   # nom des fichiers (voir NAME_FORMATS)
    artist_min: int = 1                 # un artiste a son dossier à partir de N morceaux
    template: str = DEFAULT_TEMPLATE    # modèle personnalisé (sort_by = custom)
    detect_duplicates: bool = True
    make_playlists: bool = False         # playlists .m3u8 (rekordbox.xml a déjà les siennes)
    unknown_genre: str = "Inconnu"
    version_folders: bool = False       # sous-dossiers Extended / Remix / Mashup… dans chaque style
    version_plain: str = ""             # morceaux sans version : "" = dossier du style, sinon ce sous-dossier

    # Mashups
    mashup_max_pct: float = 4.0         # écart de tempo maximum entre les deux morceaux (%)
    mashup_same_style: bool = False
    mashup_bass: str = "a"              # a | b | both : basses gardées dans l'aperçu
    mashup_source: str = "both"

    # Mini-lecteur
    mini_geometry: str = ""
    mini_on_minimize: bool = False      # ouvrir le mini-lecteur quand la fenêtre est réduite

    # rekordbox (AlphaTheta)
    rb_xml: str = ""                    # collection exportée par rekordbox (Fichier > Exporter la collection au format xml)
    rb_use_data: bool = False           # reprendre BPM, tonalité, couleurs, notes, cues de rekordbox
    rb_export: bool = False             # créer rekordbox.xml (collection + playlists) après chaque rangement
    rb_key_notation: str = "auto"       # auto | classic (Am) | camelot (8A)
    compute_energy: bool = True
    color_mode: str = "energy"          # none | energy | genre
    replace_colors: bool = False        # remplacer les couleurs déjà choisies dans rekordbox
    comment_mode: str = "none"          # none | camelot_energy | camelot_bpm_energy | camelot_energy_mood

    workers: int = 0                    # 0 = automatique (selon le nombre de cœurs du processeur)
    settings_version: int = SETTINGS_VERSION
    watch_interval: int = 15            # secondes entre deux vérifications du dossier surveillé

    # ------------------------------------------------------------------
    @classmethod
    def path(cls) -> Path:
        return data_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        try:
            data = json.loads(cls.path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return s
        known = {f.name: f.type for f in fields(cls)}
        for k, v in data.items():
            if k in known:
                default = getattr(s, k)
                if isinstance(default, list):
                    if not isinstance(v, list):
                        continue
                    v = [str(x) for x in v if isinstance(x, str) and x.strip()]
                elif isinstance(default, bool):
                    v = bool(v)
                elif isinstance(default, int):
                    try:
                        v = int(v)
                    except (TypeError, ValueError):
                        continue
                elif isinstance(default, float):
                    try:
                        v = float(v)
                    except (TypeError, ValueError):
                        continue
                elif isinstance(default, str) and not isinstance(v, str):
                    continue
                setattr(s, k, v)
        if s.mode not in ("copy", "move"):
            s.mode = "copy"
        if int(data.get("settings_version", 1) or 1) < 3:
            # v3 : un dossier par style, pochettes internet qui remplacent l'existante
            s.template = DEFAULT_TEMPLATE
            s.replace_existing_cover = True
            s.fetch_covers = True
            s.prefer_online_genre = False
            s.save_folder_cover = False
            s.make_playlists = False
        if int(data.get("settings_version", 1) or 1) < 4:
            # v4 : « Ranger » écrit toujours les attributs et les pochettes ; plus d'onglet rekordbox
            s.write_tags = True
            s.fetch_covers = True
            s.replace_existing_cover = True
            s.deep_search = True
            s.rb_export = False
            s.rb_use_data = False
        if int(data.get("settings_version", 1) or 1) < 5:
            s.embed_cover_on_analysis = True
        if int(data.get("settings_version", 1) or 1) < 7 and s.workers == 4:
            s.workers = 0                       # v7 : l'ancien réglage par défaut devient « automatique »
        if int(data.get("settings_version", 1) or 1) < 6:
            # v6 : Rawstyle, Jumpstyle, Uptempo et Frenchcore deviennent des styles à part : ils
            # prennent place juste après Hardstyle / Hardcore dans l'ordre choisi
            s.style_order = insert_new_styles(s.style_order)
        if int(data.get("settings_version", 1) or 1) < 8:
            # v8 (MusicSorter 6) : « ranger par style ou par artiste » remplace la liste de modèles
            s.sort_by, s.sort_then, s.name_format = simple_sort(s.template, s.version_folders)
        if int(data.get("settings_version", 1) or 1) < 9:
            # v9 (6.3) : thème noir « platine ». L'orange d'avant devient le bleu, une couleur choisie reste
            if s.accent.lower() == "#ff7a1a":
                s.accent = ACCENT
            if data.get("animations") is False:
                s.anim_mode = "off"
            s.theme_mode = "dark"                # le nouveau look est pensé en noir ; le fond clair reste à un clic
        if int(data.get("settings_version", 1) or 1) < 10:
            # v10 (MusicSorter 8) : le style « Couleur », en plein jour. Les ambiances d'avant restent dans Réglages › Apparence
            s.skin, s.theme_mode, s.tint = "couleur", "light", ""
        if s.anim_mode not in ("auto", "full", "lite", "off"):
            s.anim_mode = "auto"
        if s.sort_by not in SORT_BY:
            s.sort_by = "style"
        if s.sort_then not in SORT_LEVELS:
            s.sort_then = ""
        if s.name_format not in NAME_FORMATS:
            s.name_format = "artist_title"
        s.cue_kinds = [k for k in s.cue_kinds if k in CUE_KINDS]
        if s.cue_loop_beats not in (4, 8, 16, 32):
            s.cue_loop_beats = 16
        s.settings_version = SETTINGS_VERSION
        return s

    @property
    def full_template(self) -> str:
        """Modèle de rangement réellement utilisé."""
        return build_template(self.sort_by, self.sort_then, self.name_format, self.template)

    @property
    def use_version_folders(self) -> bool:
        """Sous-dossiers de version des anciens réglages : seulement avec un modèle personnalisé."""
        return self.version_folders and self.sort_by == "custom"

    def save(self) -> None:
        try:                                      # écrit à côté puis remplace : jamais de fichier à moitié écrit
            p = self.path()
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, p)
        except OSError:
            pass

    def copy(self) -> "Settings":
        return Settings(**{k: (list(v) if isinstance(v, list) else v) for k, v in asdict(self).items()})


def simple_sort(template: str, version_folders: bool = False) -> tuple[str, str, str]:
    """Ancien modèle -> (ranger par, puis par, nom des fichiers). Un modèle inhabituel reste
    « personnalisé »."""
    parts = [p for p in (template or DEFAULT_TEMPLATE).split("/")]
    names = {v: k for k, v in NAME_FORMATS.items()}
    if len(parts) in (2, 3) and parts[-1] in names and parts[0] in ("{style}", "{genre}", "{artist}", "{albumartist}"):
        by = "style" if parts[0] in ("{style}", "{genre}") else "artist"
        mid = {"{camelot}": "camelot", "[Énergie {energy:02}]": "energy", "{artist}": "artist", "{albumartist}": "artist",
               "{style}": "style", "{genre}": "style", "{version}": "version", "{bpm_range}": "bpm", "{decade}": "decade",
               "{camelot}[ - {key}]": "camelot"}
        if len(parts) == 2:
            return by, "version" if version_folders else "", names[parts[-1]]
        if parts[1] in mid and not version_folders:
            return by, mid[parts[1]], names[parts[-1]]
    return "custom", "", "artist_title"
