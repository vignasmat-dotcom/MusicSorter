"""Représentation d'un morceau et de tous ses attributs."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import keys

# Statuts affichés dans l'interface
ST_PENDING = "En attente"
ST_WORKING = "Analyse…"
ST_READY = "Prêt"
ST_DUPLICATE = "Doublon"
ST_DUP_DONE = "Doublon isolé"
ST_ERROR = "Erreur"
ST_DONE = "Rangé"
ST_SKIPPED = "Ignoré"
ST_UNCHANGED = "Déjà en place"
ST_VIDEO = "Vidéo"


@dataclass
class Track:
    path: Path
    uid: int = 0
    size: int = 0
    mtime: float = 0.0

    # Infos techniques
    duration: float = 0.0          # secondes
    bitrate: int = 0               # kbit/s
    sample_rate: int = 0
    lossless: bool = False
    codec: str = ""

    # Métadonnées
    title: str = ""
    artist: str = ""
    albumartist: str = ""
    main_artist: str = ""          # artiste principal (dossiers par artiste) ; vide = déduit du crédit
    album: str = ""
    genre: str = ""                # genre final (regroupé)
    genre_raw: str = ""            # genre d'origine trouvé
    year: str = ""
    tracknumber: int = 0
    tracktotal: int = 0
    discnumber: int = 0
    disctotal: int = 0
    bpm: float = 0.0
    key: str = ""                  # notation courte : Am, F#, Bbm...
    isrc: str = ""
    label: str = ""

    # Attributs rekordbox (AlphaTheta)
    energy: int = 0                # 1..10 (approximatif, style Mixed In Key)
    color: str = ""                # couleur rekordbox : Rose, Rouge, Orange, Jaune, Vert, Turquoise, Bleu, Violet
    rating: int = 0                # note 0..5 étoiles
    comment: str = ""
    remixer: str = ""
    mix: str = ""                  # « Extended Mix », « Fisher Remix »...
    composer: str = ""
    grouping: str = ""
    rb: dict = field(default_factory=dict)   # données rekordbox conservées : grille, cues, date d'ajout...
    is_video: bool = False         # fichier vidéo (à convertir en MP3 avant d'être rangé)
    cues: list = field(default_factory=list)   # repères automatiques [{"name": "Drop", "pos": 61.2}]
    quality_info: dict = field(default_factory=dict)   # vraie qualité (voir core/quality.py)
    loudness: float = 0.0          # volume ressenti (dB), pour enchaîner sans saut de volume
    sound: str = ""                # allure du son, pour reconnaître les copies (voir core/samesound.py)
    doubt: str = ""                    # pourquoi ce morceau est à vérifier ("" : rien à redire)
    folder: str = ""                   # dossier choisi à la main pour ce morceau (« Soirées/Mariage »)
    ear: str = ""                  # portrait du son, pour reconnaître le style (voir core/oreille.py)
    key_heard: str = ""            # tonalité entendue et certitude, « Am:0.93 » (voir core/tonalite.py)
    kick: int = 0                  # grosse caisse, de 1 (ronde) à 100 (saturée) ; 0 : pas mesurée (voir core/kick.py)
    thud: str = ""                 # portrait de sa grosse caisse, pour trouver les mêmes (« - » : rien à décrire ; voir core/kick.py)
    club: str = ""                 # mesure « en club » : basses en mono, volume, crêtes… (« - » : illisible ; voir core/club.py)
    stems: str = ""                # dossier de ses pistes séparées (voir core/separation.py)
    voice: str = ""                # passages chantés, compacts ("" : pas encore écouté ; voir core/voix.py)
    mood: str = ""                 # ambiance : Joyeux, Sombre, Agressif ou Planant (voir core/ambiance.py)
    labels: list = field(default_factory=list)     # étiquettes perso (« ouverture », « peak time »…)
    rb_color: str = ""             # couleur déjà définie dans rekordbox
    color_locked: bool = False     # couleur choisie à la main
    comment_locked: bool = False

    # Pochette
    has_cover: bool = False        # le fichier contient déjà une pochette
    cover_file: str = ""           # pochette (JPEG) à intégrer, dans le cache
    cover_source: str = ""

    # Suivi
    sources: list[str] = field(default_factory=list)
    from_filename: set[str] = field(default_factory=set)
    existing: dict = field(default_factory=dict)   # valeurs présentes dans le fichier au départ
    match_score: float = 0.0
    key_confidence: float = 0.0
    status: str = ST_PENDING
    error: str = ""
    dest: Path | None = None
    duplicate_of: str = ""
    excluded: bool = False
    edited: bool = False

    # ------------------------------------------------------------------
    @property
    def ext(self) -> str:
        return self.path.suffix.lower()

    @property
    def camelot(self) -> str:
        p = keys.parse(self.key)
        return keys.camelot(*p) if p else ""

    @property
    def key_fr(self) -> str:
        p = keys.parse(self.key)
        return keys.name_fr(*p) if p else ""

    @property
    def quality(self) -> float:
        """Score de qualité pour départager deux doublons (la vraie qualité si elle est connue)."""
        from .quality import score
        return score(self.quality_info, 10000 + self.sample_rate / 100 if self.lossless else float(self.bitrate))

    @property
    def display_name(self) -> str:
        if self.artist and self.title:
            return f"{self.artist} - {self.title}"
        return self.title or self.path.stem

    def add_source(self, name: str) -> None:
        if name not in self.sources:
            self.sources.append(name)

    @property
    def rating_str(self) -> str:
        return "★" * self.rating if self.rating else ""

    @property
    def cues_summary(self) -> str:
        marks = (self.rb or {}).get("marks") or []
        hot = sum(1 for m in marks if str(m.get("Num", "-1")) not in ("-1", ""))
        mem = len(marks) - hot
        parts = []
        if hot:
            parts.append(f"{hot} hot cue(s)")
        if mem:
            parts.append(f"{mem} memory cue(s)")
        if (self.rb or {}).get("tempo"):
            parts.append("grille de tempo")
        return ", ".join(parts)

    def duration_str(self) -> str:
        d = int(round(self.duration))
        return f"{d // 60}:{d % 60:02d}" if d else ""
