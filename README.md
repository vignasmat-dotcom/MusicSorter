# MusicSorter 8

Écoute ta musique, trouve son style, sa tonalité, son tempo et sa pochette, puis range tout :
**un dossier par style ou un dossier par artiste**, au choix. Et une fois rangée, tu peux la mixer.

## Installer (Windows 10 ou 11)

1. Double-clique sur **MusicSorter-Installer.exe**. Il ne demande pas les droits d'administrateur.
2. Windows affiche sans doute « Windows a protégé votre ordinateur », parce que le programme n'est pas signé
   (une signature se paie chaque année) : **Informations complémentaires**, puis **Exécuter quand même**.
3. MusicSorter est dans le menu Démarrer. Python n'est plus nécessaire.

Tu avais la version en dossier ? Ferme-la d'abord. Tes réglages, corrections, travaux et ta bibliothèque sont repris tout seuls,
et l'ancien dossier peut être effacé. Pour désinstaller : Paramètres de Windows › Applications. Ta musique n'est jamais touchée.

La version en dossier marche toujours : « Lancer MusicSorter (Windows) », ou `./lancer.sh` sur Linux et macOS.

## Mises à jour

- **Avec un fichier** : double-clique sur le fichier `.msmaj` reçu (ou Réglages › Mises à jour › Ouvrir…). MusicSorter montre ce qui
  change, puis redémarre avec ton travail en place.
- **Toutes seules** : chaque MusicSorter installé (à partir de la 6.7.1) regarde ici, dans le dossier `maj`, au démarrage puis toutes
  les 4 heures. Il prépare la nouvelle version à côté et affiche un bouton « Mise à jour ».
- Rien n'est remplacé pendant que tu travailles : la nouvelle version s'installe à côté de l'ancienne. Si elle ne démarre pas, celle
  d'avant revient toute seule. Réglages › Mises à jour permet aussi de revenir en arrière.
- Un fichier abîmé, plus ancien ou qui n'est pas une mise à jour de MusicSorter est refusé.

## S'en servir

La page **Trier** a trois grandes touches en haut : ce que tu tries, comment c'est rangé, et où ça va. Clique dessus pour les changer.
Le gros bouton à droite fait le reste.

1. **Analyser** : rien ne bouge. La liste s'affiche tout de suite et se remplit pendant l'écoute.
2. Vérifie si tu veux : clique un morceau pour voir ses infos, les **autres résultats** trouvés en ligne, ou avec quoi il se mixe.
   La vue **Dossiers** montre tout ce qui va se passer : glisse un morceau d'un dossier à l'autre, son style suit.
3. **Ranger**. Tout peut être annulé.

Un style pas assez sûr ? Le morceau va dans le dossier **À vérifier** au lieu d'un mauvais dossier, avec la raison écrite.
Un clic sur ✓ pour confirmer (ou un autre style), et il part à sa place. Ça se désactive dans Réglages › Rangement.

| Page | À quoi elle sert |
| --- | --- |
| **Accueil** | Le morceau en cours en grand, ce qui t'attend (à ranger, à vérifier, nouvelles sorties, ton dernier mix…) et tes derniers arrivés. |
| **Musique** | Ta bibliothèque en bacs à disques : par style, par artiste (avec sa fiche), année par année, en liste, en playlists. Filtres BPM, clé, énergie, ambiance, voix, étoiles, étiquettes, notes. Groupée « par version », elle met ensemble l'Original, l'Extended et les remixes d'un titre : le cœur choisit ta préférée. « Dossiers par… » change le rangement de tout ce qui est déjà rangé. |
| **Platines** | Deux platines et une console pour mixer en direct, à la souris, au clavier ou avec un contrôleur (DDJ-FLX4, autres DDJ, Hercules…). |
| **Mixer** | *Mix* : compose un set tout seul ou à la main, chaque transition calée sur les temps, réglable, à écouter et à enregistrer en MP3. *Tonalités* : la roue des clés. *Mashups* : deux morceaux joués ensemble. |
| **Nouveautés** | Les sorties de tes artistes et des labels que tu suis, et les classements par style. Tout s'écoute (30 secondes). |
| **Outils** | Mode soirée, ampoules, ton année, pochettes maison, c'est quoi ce morceau, tracklist d'un mix, importer une playlist, jamais écoutés, tri éclair, sauvegarde, doublons (même sous un autre nom), vraie qualité, pub des packs, versions longues, blancs et fins coupées, ce qui te manque, voix et ambiance, noms de fichiers, vidéos en MP3, rekordbox, rangement automatique, synchro entre PC, statistiques, historique. |
| **Réglages** | Peu de choses, tout s'applique tout de suite. |

### Arrêter et reprendre plus tard

Tu n'as rien à faire : la liste, tes corrections, tes vérifications et ce qui reste à écouter sont écrits au fur et à mesure
(la pastille **Travail enregistré** en haut le dit). Ferme quand tu veux, tu retrouves tout au prochain lancement.

- **Analyse arrêtée ou coupée** : « Reprendre l'analyse » n'écoute que ce qui manque. Tu peux déjà ranger ce qui est prêt : les morceaux pas finis attendent.
- **Plusieurs listes en route** : *À trier › Travaux enregistrés…* pour passer de l'une à l'autre, les renommer ou les effacer. Les 15 derniers
  travaux sont gardés, ceux qui ne sont pas finis en priorité.
- **Disque débranché, dossier déplacé** : la liste reste là et tu peux continuer à vérifier. Quand le dossier revient, tout repart, même si le disque
  a changé de lettre. S'il a été déplacé, clique sur « Où est-il ? ». La bibliothèque reste visible aussi, d'après une copie de sa base.
- **Fichiers changés entre-temps** : renommés ou déplacés dans le dossier, ils sont retrouvés ; modifiés, ils sont réécoutés (sauf si tu les as corrigés) ;
  disparus, ils restent en gris ; nouveaux, MusicSorter propose de les ajouter.
- **Coupure pendant le rangement** (courant, disque plein ou arraché) : un morceau n'apparaît dans la bibliothèque qu'une fois complet, et
  « Ranger » continue où il en était, sans doublon. En mode déplacer vers un autre disque, l'original ne part qu'après.

Ces travaux sont dans le dossier des réglages, jamais dans ta musique.

### Tri éclair

Pour trier beaucoup de morceaux sans réfléchir longtemps : chacun part directement sur son drop, et tu réponds d'une touche.

| Touche | Ce qu'elle fait |
|---|---|
| → | Garder |
| ← | Mettre de côté |
| ↑ | Coup de cœur : cinq étoiles |
| ↓ | Plus tard |
| A Z E R T… | Changer le style (les dix styles les plus utiles, un par lettre) |
| Retour arrière, ou Ctrl+Z | Revenir en arrière |

À la souris ou au doigt, glisse la carte à droite ou à gauche. Tu choisis par quoi commencer : ce qui attend dans « Trier », les derniers
arrivés, les jamais écoutés, les styles pas sûrs, un style, ou toute la bibliothèque. Ce que tu mets de côté ne bouge pas pendant le
tri : à la fin, un bouton l'archive d'un coup, et ça s'annule. C'est dans Outils, sur l'éclair de « Trier », et au clic droit sur une
sélection.

### La platine

Double-clique un morceau : il joue en bas, avec sa forme d'onde en trois couleurs (graves en bleu, médiums en orange, aigus en blanc).

- **CUE** marche comme sur une platine : en pause, il pose le repère ou l'écoute tant que tu appuies ; en lecture, il y revient.
- Clique sur le **petit plateau** pour tout agrandir : grande forme d'onde qui défile, plateau à tourner à la souris, sauts de 4 ou
  16 temps, et un pad par repère (A à H). Un pad vide pose un repère à cet endroit.
- À droite de l'onde, les **pistes séparées** : coupe la voix, la batterie, la basse ou la mélodie en direct (touches V, B, N
  et virgule), clic droit pour n'en écouter qu'une.
- **Couleur** : tout le logiciel prend la couleur de la pochette qui joue, et chaque platine celle de son morceau. Le bouton **Nuit**, en haut,
  le passe en sombre, et **Plein jour** le ramène.
- Réglages › Apparence : garder une couleur pour de bon, ou choisir une ambiance fixe (Cabine, Studio, Bleu nuit, Néon, Vinyle, Rouge club, Clair),
  **ta photo en fond** (une copie est gardée avec les réglages, l'original n'est pas touché), la taille, les animations et le **mode tactile**.
  Au doigt : un toucher choisit, deux écoutent, le doigt posé ouvre le menu.

### Les deux platines

Page **Platines** (F7). Glisse un morceau sur une platine, ou double-clique : il part sur celle qui est libre. **Va avec la 1 / la 2** ne garde
dans la liste que ce qui s'enchaîne bien.

- **SYNC** cale le tempo et les temps, et les garde calés. Sans SYNC, la barre entre les deux ondes montre l'écart. Clique sur le BPM pour en
  taper un. La tonalité ne bouge pas quand tu changes le tempo (petite note avec un cadenas).
- **Pads** : repères (clic droit : déplacer, supprimer), boucles, sauts, pistes séparées, deux séries d'effets à tenir, tonalité, sons.
- **Smart**, à côté du crossfader : un seul geste pour la transition. Il échange les basses, passe d'un tempo à l'autre et finit en écho.
- **Son** : la sortie des enceintes et celle du **casque**. Trois façons : la prise casque d'une table (voies 3 et 4), une autre sortie du PC, ou un
  câble en Y (enceintes à gauche, casque à droite, en mono). Le bouton casque de chaque voie dit ce que tu préécoutes.
- Les platines continuent quand tu changes de page : elles restent en bas de l'écran.
- **Deuxième écran** : le bouton à côté des réglages met les platines dans leur propre fenêtre. La bibliothèque, le son et le contrôleur restent reliés.

| Touche (page Platines) | Effet |
| --- | --- |
| Espace, C, S, L | lecture, CUE (tenu : écoute), synchro, boucle |
| Tab | passer d'une platine à l'autre |
| 1 à 8 (avec Maj : effacer) | les pads |
| ← → | pousser ou retenir ; avec Maj, sauter de 16 temps |
| ↑ ↓, Entrée | choisir un morceau, le charger |

### Enregistrer ton mix, et « Mes sets »

Le bouton **REC**, en haut des platines, enregistre tout ce qui sort : les deux platines, les effets et les sons. Il attend le
premier son pour démarrer, oublie le silence de la fin, et s'arrête tout seul après cinq minutes sans rien. Le son est pris avant
le volume général : baisser la musique dans la pièce ne change pas le fichier. Clique de nouveau dessus pour voir la tracklist se
remplir, puis **Terminer**.

Le mix arrive en MP3 320 dans le dossier `_Mix` de ta bibliothèque, avec sa tracklist minutée : dans le MP3 (chapitres) et dans un
fichier texte à côté, prête à coller sous une vidéo YouTube ou un morceau SoundCloud. Il s'écrit pendant que tu joues : si le PC
s'éteint en plein set, le logiciel le récupère au lancement suivant.

**Mes sets** (l'horloge en haut des platines, ou Outils) garde tout ce que tu as joué, avec l'heure, même sans enregistrer. Un
morceau y entre après 20 secondes dans les enceintes ; une demi-heure sans jouer finit le set. Tu peux réécouter un mix à partir
de n'importe quel morceau, le renommer (le fichier suit), copier la tracklist ou en faire une playlist. Dans la liste des platines,
ce que tu as déjà passé s'efface un peu, et « Pas encore joués » le cache. Rien ne sort de ton PC.

### Ton contrôleur

Branche-le en USB et ferme rekordbox : un contrôleur ne parle qu'à un logiciel à la fois. Rien à installer.

- **DDJ-FLX4** : tout est prêt. Plateaux, pads (avec SHIFT), faders, égaliseurs, CFX, SMART FADER, BEAT FX, molette, LOAD, voyants et niveaux. Le son sort de
  la table, enceintes et casque. La liste complète est dans la fenêtre du contrôleur, en haut de la page.
- **DDJ-FLX2, DDJ-400, DDJ-200, Hercules Inpulse 200 et 300, Starlight** : reconnus aussi. Les autres DDJ ont l'essentiel.
- **N'importe quel autre contrôleur MIDI** : « Apprendre les boutons », et tu appuies sur chacun quand il te le demande. Marche aussi pour changer un bouton
  d'un modèle connu.
- **Pas de son dans le casque de la table ?** Windows la traite parfois comme une sortie simple. Page Platines › Son › « Ouvrir le panneau
  Son » : clic droit sur la table, Configurer les haut-parleurs, Quadriphonique.
- Table débranchée en plein mix : la musique passe par le PC, et y retourne quand tu la rebranches.

### Entraîne ton oreille

Outils › Entraîne ton oreille. MusicSorter pioche dans ta musique et cache les chiffres et les ondes. À la fin de chaque essai, tu vois l'écart exact en
millièmes de seconde, ton score, et tu peux comparer ton calage avec le bon.

- **Cale les temps**, **Trouve le tempo**, **Comme sur des vinyles** : trois niveaux pour caler sans SYNC. Flèches gauche et droite pour retenir ou pousser,
  haut et bas pour le tempo, Espace quand c'est calé. Le plateau et le fader de ton contrôleur marchent aussi.
- **Quel tempo ?** : tape le rythme, donne le BPM. **Plus haut, plus bas ?** : le même passage, décalé de deux demi-tons à un quart de ton.

### Pour la fête

- **Mode soirée** (touche **F11**, ou la boule à facettes à droite du lecteur) : plein écran, pochette géante, vinyle ou spectre, faisceaux
  calés sur les temps, compte à rebours avant le drop et morceau suivant. À la fin de la liste, il enchaîne avec un morceau qui va bien
  (ça se coupe dans ses réglages). Le 31 décembre, il compte aussi jusqu'à minuit. Échap pour sortir.
- **Ampoules WiZ** (Outils › Ampoules au rythme) : MusicSorter les trouve sur ton Wi-Fi et leur parle directement, sans compte ni internet.
  Une couleur par temps dans les drops, tamisé dans les breaks, jamais plus de trois changements par seconde. À la fin, elles reviennent
  comme avant. Avec une enceinte Bluetooth, règle le « décalage ». Les prises WiZ ne sont jamais touchées. Certaines ampoules au logiciel
  très récent demandent la clé de ta maison : exporte-la depuis l'appli WiZ, puis choisis le fichier dans la fenêtre des ampoules.
- **Ton année** (Outils) : huit images en format story avec tes styles, tes artistes, ton tempo et ton morceau de l'année. « Enregistrer les
  images » les met dans ton dossier Images.
- **Pochettes maison** (Outils, ou clic droit › Fabriquer une pochette) : quatre modèles dessinés à partir de l'onde et du style du morceau.

### Qui joue près de chez toi

Outils › Qui joue près de chez toi, ou « Concerts » en haut des Nouveautés. Donne ta ville et une distance (30 à 200 km) : tu vois les concerts, soirées et
festivals des prochains mois, tes artistes en premier. Eux, il les cherche jusqu'à 300 km.

- Les dates viennent de **Ticketmaster**. Il te faut ta clé, gratuite : crée un compte sur developer.ticketmaster.com, ouvre « My Apps » et copie la
  « Consumer Key » dans MusicSorter. Elle reste sur ton PC, ne part ni dans la synchro ni dans la sauvegarde, et ne s'affiche plus.
- Les salles et les clubs qui vendent leurs places ailleurs n'y sont pas. Un clic sur un artiste ouvre ses dates sur Songkick, dans ton navigateur : ça
  marche aussi sans clé.

### C'est quoi ce morceau ?

Le micro à côté de la recherche de la page Musique, ou Outils. Appuie sur le disque et laisse jouer : quatre secondes suffisent souvent,
vingt-deux au plus. Choisis **le micro** ou **le son du PC** (Windows te demande quel écran partager : prends l'écran entier, et coche la
case « audio »).

- Il cherche d'abord dans **ta musique**, sur ton PC, sans rien envoyer, même si le morceau passe un peu plus vite ou dans du bruit.
  « Écouter d'ici » le reprend là où il en était.
- S'il n'y est pas, il le demande à **AudD**, avec ta clé (Réglages › Internet) : 12 secondes de son, un essai de ta clé.
- Il dit « peut-être » quand il hésite, et rien quand il ne sait pas. « Ce que tu as entendu » garde la liste, avec où trouver ce qui te manque.
- Le micro ne s'ouvre que pendant l'écoute, et rien n'est enregistré. La première fois, MusicSorter apprend à reconnaître tes morceaux :
  ça se fait derrière, une seule fois par morceau.

### Tracklist d'un mix

Outils › Tracklist d'un mix. Lâche un mix, un set ou une vidéo : il retrouve les morceaux que tu as, et leur minute, même joués plus vite
ou enchaînés longtemps. Un set filmé au téléphone marche aussi, avec un peu moins de certitude.

- Ce qu'il ne reconnaît pas reste un **passage sans nom** : écoute-le et écris son nom, ou cherche-le en ligne avec ta clé AudD. Le nombre
  d'essais est annoncé avant.
- Une erreur ? « Ce n'est pas ce morceau » l'enlève. « Le faire commencer ici » déplace son début pendant que tu écoutes.
- Copie la tracklist (prête pour YouTube ou SoundCloud), enregistre-la en texte ou en feuille CUE, ou fais-en une playlist.

### La fiche d'un artiste

Clique sur son nom dans le panneau d'un morceau ou sur l'accueil, ouvre-le dans Musique › Artistes, ou clic droit › Dans le même esprit › « Voir l'artiste ».
Tout est au même endroit : ce que tu as de lui (aussi quand il est invité ou qu'il remixe), **ce qui te manque** parmi ses titres les plus
écoutés avec un extrait de chacun, ses sorties, ses concerts et les artistes dans le même esprit.

- Les titres, les photos et les sorties viennent de Deezer. Les dates viennent de Ticketmaster, avec la même clé gratuite que « Qui joue
  près de chez toi » ; sans clé, un lien ouvre sa page Songkick dans ton navigateur.
- La radio part de lui d'un clic. Sans internet, tu vois ce que tu as de lui.

### Ta musique au fil du temps

Musique › **Années**. Une frise de 1990 (ou plus tôt, si tu as plus ancien) à aujourd'hui : chaque année est une colonne de pochettes,
d'autant plus haute que tu en as. Clique une année, glisse de l'une à l'autre, tourne la molette ou prends les flèches. Une décennie se
choisit aussi, en dessous. La recherche marche sur la frise : tape un nom pour voir ses années.

- **Voyager dans le temps** joue du plus ancien au plus récent à partir de là, tes mieux notés d'abord. La frise avance avec la musique.
- L'année est celle du fichier ou celle trouvée en ligne : une réédition peut porter la date de sa réédition.

### La radio sans fin

Le bouton **Radio** du lecteur, de l'accueil ou de la fiche d'un artiste, ou clic droit › « Lancer la radio ». Ta musique s'enchaîne par
ressemblance et ne s'arrête plus.

- Chaque morceau ressemble à celui du départ et à celui qui joue, et se mixe avec lui (tempo, tonalité). Elle évite deux remixes du même
  titre et le même artiste trois fois de suite.
- L'enchaînement est calé sur les temps : 16 ou 32 temps, les basses échangées, puis le tempo revient doucement à celui du morceau.
- Clique sur la pastille pour voir la suite, en enlever un, ou arrêter. Lancer autre chose à la main l'arrête aussi.

### Tes notes sur un morceau

« Marche bien après Tsunami. » Panneau du morceau › **+ note** (ou clic droit). Tu l'écris une fois : elle revient sur l'onde de la platine quand
tu charges ce morceau, et s'allume si l'autre platine joue celui dont elle parle. « Va avec la 1 / la 2 » le met alors en premier.

- Les titres de ta musique qu'elle cite deviennent des boutons. La recherche la lit, et le filtre « Avec une note » les réunit.
- Elle suit le morceau s'il change de nom, et tes autres PC avec la synchro. Réglages › rekordbox : l'ajouter aussi au commentaire du fichier.

### Même kick

Clic droit › Dans le même esprit › « Même kick… », ou « les mêmes » à côté du kick dans le panneau. MusicSorter compare la grosse caisse des drops (attaque, note,
longueur, grain) et montre ceux de ta musique qui tapent pareil, de une à cinq barres. Chacun part sur son drop, pour comparer à l'oreille.

- La première fois, il écoute ceux qu'il ne connaît pas encore (quelques-uns par seconde) ; la liste se remplit pendant ce temps.
- Essayé sur 43 vrais morceaux, le kick d'un drop retrouve celui de l'autre drop du même morceau huit fois sur dix. C'est une aide : ton oreille décide.

### Dans le même genre

Clic droit › Dans le même esprit, ou le bouton dans « Se mixe avec ». Deux listes : ceux **que tu n'as pas**, et ceux de **ta musique** qui lui
ressemblent.

- Deezer donne les noms (artistes voisins, radio de l'artiste, playlists du style), mais c'est le son qui décide : MusicSorter écoute
  30 secondes de chacun, sur ton PC, et les compare à ton morceau. De une à cinq barres.
- Le tempo et la tonalité sont entendus sur l'extrait. « Se mixe bien » : même tempo à 6 % près, et tonalités compatibles.
- Jusqu'à 60 extraits sont écoutés (environ 30 Mo la première fois), puis retenus un mois. Sans internet, la liste de ta musique marche
  quand même.

### Classements par style

Nouveautés › Classements. Choisis un style : les 100 titres qui tournent en ce moment. « Il me manque » ne garde que ceux que tu n'as pas,
avec où les trouver.

- Aucun site ne publie un classement pour chaque style. MusicSorter le fait donc lui-même, avec les playlists publiques de Deezer dont le
  titre annonce ce style : un titre monte s'il revient dans plusieurs d'entre elles, s'il y est arrivé récemment et s'il est beaucoup
  écouté. C'est une bonne idée de ce qui tourne, pas un classement officiel.
- Il est refait au plus une fois par jour. Les flèches comparent avec celui d'il y a quelques jours.

### Suivre un label

Nouveautés › Labels, ou « suivre » à côté du label dans le panneau d'un morceau. Ses sorties des derniers mois arrivent, même d'artistes que
tu ne connais pas, avec celles déjà annoncées. 30 labels au plus.

- Deezer n'a pas de page par label : MusicSorter part de ses morceaux et de ses artistes, puis vérifie le label écrit sur chaque album. La
  première sortie d'un artiste tout nouveau peut donc lui échapper.
- La première fois peut prendre une minute, ensuite quelques secondes. Il regarde tout seul quand tu ouvres l'onglet, au plus toutes les
  12 heures.

### Ta collection

- **Importer une playlist** (Outils) : un lien Deezer, une liste de titres collée, ou un fichier CSV, TXT, M3U ou export de rekordbox. Tu vois ce
  que tu as, ce que tu as dans une autre version et ce qui te manque, avec un extrait et où le trouver. La liste reste, et se remplit quand un
  morceau arrive. Spotify, Apple Music et les autres ne laissent pas lire une playlist sans compte : exporte-la en CSV d'abord.
- **Tous les remixes** (clic droit › Dans le même esprit) : les versions qui existent sur Deezer et Apple Music, et celles que tu n'as pas.
- **Jamais écoutés** (Outils) : MusicSorter compte tes écoutes depuis la 7.2 (30 secondes suffisent), et reprend celles de rekordbox si tu as lié ta
  collection. « Écouter les drops à la suite » les passe en revue. **Archiver** met un morceau dans `_Archives`, sans l'effacer.
- **De A à Z** : la barre de lettres à droite des artistes et des listes triées par artiste ou par titre.

### Sauvegarde sur un autre disque

Outils › Sauvegarde : choisis un disque externe ou une clé. MusicSorter y copie ta bibliothèque (de vrais fichiers, lisibles sans lui), ses repères,
tes étoiles, tes playlists et tes réglages, sans tes clés.

- Il ne copie que ce qui a changé, et relit chaque copie avant de lui donner son nom. Un morceau rangé ailleurs est seulement déplacé.
- Une fois par jour au plus, toute seule, dès que le disque est branché, même s'il a changé de lettre.
- Un fichier remplacé ou effacé reste 30 jours dans « Anciens ». Si beaucoup de morceaux disparaissent d'un coup, il garde tout et te demande.
- « Vérifier » relit toute la sauvegarde. « Remettre ce qui manque » rapporte ce qui n'est plus chez toi, sans jamais remplacer un fichier présent.

### Extended maison

Un radio edit démarre sur la voix et finit en fondu : impossible à caler. Clic droit › Atelier › « Extended maison… » lui fabrique une intro et
une outro de 16, 32 ou 64 temps, **avec sa propre batterie**. Outils › Versions longues la propose aussi pour tes morceaux qui n'ont pas
d'Extended en ligne.

- MusicSorter cherche les mesures où la batterie est la plus seule, l'isole, puis construit : le kick, les charleys, toute la batterie, un vide
  sur le dernier temps, et le morceau part pile sur le « 1 ». L'outro fait le chemin inverse.
- Tu écoutes l'arrivée et la sortie, tu changes la longueur ou le passage, et tu l'ajoutes : c'est un nouveau fichier, l'original ne bouge pas.
  Repères, grille, passages chantés, étoiles et étiquettes suivent.
- Avec les pistes séparées (ou le module de séparation installé), c'est sa vraie batterie. Sinon elle est isolée au mieux : un peu de mélodie
  peut rester, tends l'oreille. Un morceau au tempo qui bouge, ou sans kick régulier, est refusé, et il te dit pourquoi.

### Réparer un morceau

Clic droit › Atelier › « Réparer le son… » écoute tout le fichier et dit ce qui ne va pas : crêtes coupées (saturation), craquements, basses
qui s'annulent en mono, un côté trop faible, onde décalée. Tu choisis, il répare une **copie**, et tu compares avant, après, et « ce qui a changé »,
au même volume.

- « Garder la version réparée » la met à la place du morceau, avec ses repères et ses infos ; l'original va dans `_Archives`, et ça s'annule.
- Une saturation très forte ou un vieux MP3 très compressé ne redeviennent pas neufs : il redessine ce qui manque, il n'invente pas le reste.

### Test club

Est-ce que ça sonnera sur un gros système ? Clic droit › Atelier › « Écouter comme en club… », ou « En club » dans le panneau d'un morceau.
Neuf points : basses (force, et ce qu'elles perdent en mono), volume, pointes, saturation, aigus, équilibre, le reste en mono, et la vraie
qualité du fichier. Verdict : **prêt**, **à surveiller** ou **ça coince**, avec l'explication.

- « Comme en club », « En mono », « Les basses seules » : tu entends ce que la salle entendra, au même volume.
- Outils › **Test club** passe toute ta musique (une seconde par morceau environ, une seule fois) et sort ce qu'il faut réparer ou remplacer.
- C'est une mesure et une simulation : la salle, son réglage et son limiteur comptent aussi.

### L'égaliseur de ton casque

Le bouton casque, à côté du volume, ou Réglages › Son. Choisis ton modèle parmi plus de 6 000, et le son est corrigé pour lui. Les plus connus
(HD 25, HDJ, ATH-M50x…) sont livrés avec le logiciel ; les autres sont cherchés une fois en ligne.

- « Avec / Sans » compare au même volume. Un curseur règle la force de la correction.
- Ton modèle n'existe pas ? Règle-le à l'oreille avec cinq curseurs, ou ouvre un fichier de correction (Equalizer APO, AutoEq).
- Sur les platines, la correction va **seulement dans la sortie casque** : les enceintes et l'enregistrement ne changent pas. En mode soirée,
  elle se coupe. Une vidéo YouTube ne peut pas être corrigée.

### Séparer voix et instruments

Clic droit › Atelier › « Séparer voix et instruments… », ou le bouton de la platine agrandie. Tu obtiens cinq fichiers : voix,
instrumental, batterie, basse et mélodie, en FLAC ou en MP3 320, dans le dossier `_Séparés` de ta bibliothèque. Ton morceau ne change pas.

- La première fois, un module de 332 Mo se télécharge (une seule fois, contrôlé avant d'être gardé). Ensuite, tout se passe sur ton PC.
- Le calcul passe par la carte graphique si elle va plus vite, sinon par le processeur. Compte de quelques secondes à quelques minutes.
- Tu peux en demander plusieurs à la suite et continuer à travailler. Le module s'efface dans Réglages › Avancé.

### Tonalité, tempo et repères

- La **tonalité** vient d'un réseau de neurones de Deezer Research. Un simple contour, sans fond, signale une tonalité peu sûre. Si ton fichier en
  annonce une autre, une pastille orange le montre : le panneau propose de prendre celle que j'entends, et Outils › **Tonalités** les
  passe toutes en revue. Rien ne change sans ton accord.
- La **grille** est calée au millième sur l'attaque de la grosse caisse. Quand le premier temps de la mesure n'est pas évident, un second
  réseau (« Beat This! », université de Linz) réécoute le morceau en arrière-plan et tranche.
- Le **kick** est mesuré dans les drops : rond, punchy ou saturé. Il sert dans les filtres, les règles et les playlists intelligentes.
- Outils › **Réécouter ma bibliothèque** applique tout ça à ce qui est déjà rangé. Les fichiers et tes repères à la main ne bougent pas.

### En anglais ou en néerlandais

Réglages › Apparence › **Langue** : français, English, Nederlands. Au tout premier lancement, MusicSorter prend la langue de Windows s'il la parle.

- Les noms des dossiers et des styles ne changent pas : ta bibliothèque, rekordbox et tes autres PC s'y retrouvent. Les titres et les artistes non plus.
- Chaque PC garde sa langue. Il reste en français : l'installateur, et le journal technique en partie.
- Une phrase mal traduite ? Tout est dans `app/ui/langues/en.json` et `nl.json`. `outils/langues.py` range les traductions et dit ce qui manque.

### Ce qui joue, dans Windows

Titre, artiste, album et pochette sont transmis à Windows. Ils s'affichent avec le volume et sur l'écran de verrouillage, et dans les logiciels
qui lisent ces infos, comme les fonds d'écran **Wallpaper Engine** à « intégration multimédia » (à activer dans ses réglages, onglet Général).
Pendant un mix, c'est le morceau du moment qui est annoncé. Les touches multimédias du clavier commandent le lecteur.

### Mes règles

Réglages › Mes règles, ou clic droit sur un morceau › « Faire une règle… ». Une règle se lit comme une phrase :
*label Drumcode → Techno*, *150 BPM et plus → Hard Techno*, *dossier « mariage » → Soirées › Mariage*, *moins de 2 minutes → ne pas ranger*.

- Elles passent avant ce que MusicSorter devine, jamais avant un style que tu as choisi toi-même.
- La première qui convient gagne : glisse-les pour changer l'ordre.
- Elles valent pour les prochains rangements. Un bouton les applique aussi à ce qui est déjà rangé (annulable).

### Recherche en ligne

MusicSorter demande d'abord à Deezer, Apple Music et MusicBrainz. Ce qu'ils ne connaissent pas (bootlegs, mashups, packs, vieux jumpstyle…)
est ensuite cherché en arrière-plan sur **YouTube** et **Audius**, sans compte à créer. Compte environ une minute de plus pour 100 titres introuvables.

- Clique un morceau › **Résultats** : tous les sites ensemble, un filtre par site, et une case pour chercher avec tes propres mots.
- Écoute un résultat **en entier** sur la platine du bas, la même que pour tes morceaux : forme d'onde, CUE, avancer, reculer, résultat
  précédent ou suivant, et « C'est lui » sans la quitter. Le bouton **A/B** passe de ton fichier au résultat, au même endroit du morceau.
  Échap ferme. Les Nouveautés et les Versions longues passent par la même platine.
- **Réanalyser** (dans les résultats, ou clic droit sur une sélection) refait tout : son, nom, style, pochette. Il demande avant de toucher à tes corrections.
  Deezer et Apple Music ne donnent que 30 secondes : le morceau complet vient du lecteur officiel de YouTube, qui reste visible dans un
  coin. S'il n'y est pas, l'extrait prend le relais. Le bouton **Entier / Extrait** de la barre garde ton choix.
- Déjà rangé ? Musique › À vérifier › **Chercher plus loin**, ou clic droit sur une sélection. Un style précis ne change pas :
  seuls les styles inconnus ou trop vagues bougent, le reste est complété. C'est annulable dans l'historique.
- **Fuvi Clan** et les autres pools de DJ demandent ton compte et interdisent la recherche automatique : « Ouvrir ailleurs » copie le nom et ouvre leur site.
  Le style et le BPM que Fuvi Clan écrit dans ses fichiers sont lus d'office.
- **Spotify** : clique sur « + Spotify » dans les résultats (ou Réglages › Internet) et suis les trois étapes. Spotify réserve cette clé
  aux comptes Premium. Il interdit de copier ses infos : ses résultats sont à part, rien n'est enregistré, et « C'est lui » prend
  les infos du même morceau sur Deezer ou Apple Music. Il ne sert pas pendant l'analyse, seulement quand tu ouvres les résultats.
- YouTube n'offre pas d'accès officiel pour ça. S'il refuse, MusicSorter attend un quart d'heure et continue avec les autres sites.
- Rien n'est téléchargé depuis YouTube : une vidéo s'écoute dans son lecteur officiel, dans un coin de la fenêtre.
- YouTube et Audius se coupent dans Réglages.

### La musique reconnue au son

Deux morceaux peuvent avoir le même titre. MusicSorter compare donc le son de ton fichier à l'extrait de 30 secondes que donnent Deezer,
Apple Music et Audius, avec la technique de Shazam : les points les plus forts du son, à leur place. Un résultat au même son passe devant,
un homonyme est écarté, même si le BPM a été un peu changé (± 6 %). Tout se passe sur ton PC, et ça se coupe dans Réglages › Internet.

- Un fichier sans nom (« Piste 01 ») peut être reconnu avec une clé **AcoustID** (gratuite) ou **AudD** (un essai de 300 recherches, payant
  ensuite). AudD ne sert que si AcoustID ne trouve pas, 100 fois au plus par analyse, et reçoit 12 secondes du morceau.
- Shazam lui-même n'est pas ouvert aux logiciels Windows. En cas de doute, fais écouter le morceau à ton téléphone et tape le nom dans les résultats.
- Un remix pirate ou un mashup n'a souvent d'extrait nulle part : il reste reconnu par son nom, comme avant.

### Styles reconnus au son


Quand internet ne connaît pas un morceau, MusicSorter l'écoute et le compare à ce que tu as déjà rangé. S'il est assez sûr,
il propose le style avec son pourcentage ; sinon il reste « Inconnu », avec les styles les plus ressemblants à choisir d'un clic.
Plus ta bibliothèque est grande, mieux ça marche : sa fiabilité, mesurée sur ta musique, s'affiche dans Réglages › Styles et étiquettes.
Il n'apprend jamais de ses propres suppositions, seulement de tes styles confirmés.

La liste compte plus de 700 styles. Chacun se trouve aussi par ses autres noms : tape « gabber » pour Hardcore, « donk » pour Scouse House.

### Voix et ambiance

Juste après l'analyse, MusicSorter cherche en arrière-plan **où ça chante** : c'est le trait rose sur la forme d'onde. Chaque morceau
est « Chanté », « Un peu de voix » ou « Instrumental », et le Mixer décale ses transitions pour ne pas superposer deux voix.
Pour ce qui est déjà rangé : Outils › Voix et ambiance › Écouter. Mesuré sur des morceaux jamais entendus, c'est juste 9 fois sur 10 ;
un synthé qui imite une voix peut le tromper.

L'**ambiance** (joyeux, sombre, agressif, planant) est une estimation, faite avec le son, la tonalité, l'énergie et le tempo.
Clique dessus pour la corriger : ton choix reste, et les morceaux qui sonnent pareil suivent. Voix et ambiance servent dans les filtres,
les playlists, tes règles, et même comme sous-dossiers (« rangés par style puis ambiance »).

### Blancs et fins coupées, ce qui te manque

Outils › Blancs et fins coupées trouve les silences au début et les morceaux arrêtés net (téléchargement interrompu), et compare avec la
durée en ligne. Outils › Ce qui te manque dit quelle tonalité et quel tempo chercher pour toujours pouvoir enchaîner.

### Pub des packs

« Trance Top Chart - By… », logos et adresses de sites sont remplacés par le vrai album et la vraie pochette pendant l'analyse
(ou effacés si rien n'est trouvé). Pour ce qui est déjà rangé : Outils › Pub des packs, tu vérifies avant que ce soit écrit.

### Versions longues

Outils › Versions longues compare tes morceaux courts avec ce qui existe en ligne, et montre les Extended avec un extrait
de 30 secondes et les liens des magasins. MusicSorter ne télécharge rien. Pour ceux qui n'en ont pas, il peut t'en fabriquer une.

### Playlists intelligentes

Donne des conditions (« Tech House, 124 à 128 BPM, 4 étoiles et plus ») : la playlist se remplit et se met à jour toute seule.
Elles sont aussi dans `_Playlists` et dans rekordbox. Raccourci : mets des filtres dans la bibliothèque, puis « En faire une playlist ».

### rekordbox

Outils › rekordbox crée `rekordbox.xml` (collection, playlists, repères, couleurs, étoiles) avec le mode d'emploi pour l'importer.
Après avoir changé le rangement, réimporte ce fichier : les chemins ont changé.

Un MP3 commence par un petit silence que chaque logiciel compte à sa façon. MusicSorter en tient compte depuis la 7.7 : avant, ses repères
pouvaient tomber 25 à 51 millièmes trop tôt dans rekordbox, selon le fichier. Si tu avais déjà importé `rekordbox.xml`, refais l'export
et réimporte-le.

### Serato, Traktor et VirtualDJ

Outils › **Serato, Traktor, VirtualDJ** envoie ta bibliothèque avec tes repères, et une liste par style, par playlist intelligente et par
set enregistré. Ferme d'abord Serato ou VirtualDJ : ils remettent leurs listes d'avant en se fermant.

- **Serato** : des caisses « MusicSorter » dans `_Serato_`. Les repères et les boucles vont dans les fichiers MP3, AIFF et FLAC, là où
  Serato les lit ; le son ne change pas. Les WAV, M4A et OGG arrivent sans repères.
- **VirtualDJ** : des listes « MusicSorter » dans « My Lists ». Il lit les mêmes repères dans les fichiers (réglage `getCuesFromTags`).
- **Traktor** : un dossier `_Traktor` dans ta bibliothèque, avec `MusicSorter.nml` (toute la collection) et un fichier par playlist, à
  importer depuis Traktor.

Un fichier qui a déjà des repères, posés dans Serato ou par Mixed In Key avant d'arriver chez toi, n'est pas touché. Tu peux demander
à mettre les tiens à la place : les anciens sont gardés, et « Retirer les repères » les remet. Tes autres caisses et tes autres listes ne
bougent jamais.

### Convertir en MP3

Outils › **FLAC et WAV en MP3** convertit toute ta bibliothèque, un style, une sélection (clic droit) ou un dossier au choix, en 320, 256 ou
192 kbps, avec les infos, la pochette, les repères et les étoiles.

- **Dans un dossier à part** : une copie pour une clé USB ou une voiture. Relance-la quand tu veux : ce qui est déjà là n'est pas refait.
- **À la place** : les MP3 remplacent les originaux dans ta bibliothèque, et les originaux partent dans `_Archives`. Rien n'est effacé, et
  « Historique » remet tout comme avant. La place n'est gagnée que le jour où tu vides `_Archives`.

### Synchro entre tes PC

Outils › Synchro : choisis le même dossier partagé (OneDrive, Google Drive, clé USB…) sur chaque PC. Étoiles, étiquettes, ambiances,
corrections de style, playlists, règles et réglages voyagent. La musique et tes clés d'accès restent sur chaque PC.

## Raccourcis

| Touche | Effet |
| --- | --- |
| Espace | lecture / pause (aussi pour un extrait) |
| C | CUE |
| ← → (avec Maj : 30 s) | reculer / avancer de 5 s |
| 1 à 8 | aller à un repère |
| V, B, N, virgule | couper la voix, la batterie, la basse ou la mélodie d'un morceau séparé (avec Maj : l'écouter seule) |
| ↑ ↓, Entrée | choisir un morceau, l'écouter |
| Maj + 1 à 5 | étoiles |
| E | étiquettes |
| F2 | modifier |
| Suppr | ne pas ranger |
| Ctrl + F | chercher |
| Ctrl + S | enregistrer le travail tout de suite (il l'est déjà tout seul) |
| Ctrl + Z | annuler la dernière action |
| F1, F3 à F9 | changer de page (F9 : l'accueil) |

Clic droit sur un morceau : toutes les actions. Clic droit sur la forme d'onde : poser un repère.

## Bon à savoir

- Si la fenêtre ne peut pas s'ouvrir sur ton PC, MusicSorter s'ouvre tout seul dans une fenêtre Edge ou Chrome.
- Rien n'est jamais effacé : les doublons vont dans `_Doublons`, et l'historique permet de revenir en arrière.
- Annuler un rangement n'efface jamais ton seul exemplaire : si l'original a disparu, la copie rangée reste.
- Un morceau déjà écouté n'est pas réécouté, même renommé ou déplacé.
- Pendant une analyse, MusicSorter laisse la priorité aux autres logiciels et garde un ou deux cœurs du processeur libres.
- Sur un PC un peu juste, les animations s'allègent toutes seules. Tu peux aussi le décider : Réglages › Apparence › Animations.
- MusicSorter marche sur ton PC : seuls le titre et l'artiste sont envoyés à Deezer, Apple, MusicBrainz, YouTube et Audius (et Spotify,
  Discogs ou Last.fm si tu ajoutes une clé) pour trouver les infos, et le nom du style, du label ou de l'artiste pour un classement, un label suivi ou une fiche. AcoustID reçoit une empreinte, AudD 12 secondes de son, et seulement avec ta clé. Le micro
  ne s'ouvre que dans « C'est quoi ce morceau ? », le temps que tu appuies.
- Un souci ? Outils › Journal, ou le fichier `erreurs.log` dans le dossier des réglages.
- Tes réglages sont dans `%APPDATA%\MusicSorter` (Réglages › Avancé › Dossier des réglages).

## Ligne de commande

```
python musicsorter.py trier ./entrants ./bibliotheque --par artiste
python musicsorter.py --help
```

Polices : Anybody et Hanken Grotesk (licence libre OFL, voir `app/ui/fonts/LICENCES.txt`).
Reconnaissance au son : réseau Discogs-EffNet du Music Technology Group, Universitat Pompeu Fabra (usage non commercial,
voir `core/oreille-LICENCE.txt`). Sans le fichier `core/oreille.npz`, tout le reste marche (sans style au son, voix ni ambiance précise).
Tonalité : réseau S-KEY de Deezer Research ; premier temps : réseau Beat This! de l'université Johannes Kepler de Linz ; séparation :
HT Demucs de Meta AI et ONNX Runtime de Microsoft, téléchargés à la demande (tous sous licence MIT, voir `core/*-LICENCE.txt`).
Corrections de casques : projet AutoEq de Jaakko Pasanen (licence MIT, voir `core/casques-LICENCE.txt`), d'après les mesures d'oratory1990, crinacle,
Rtings et d'autres.
Codes des contrôleurs DJ : relevés dans des sources publiques (listes MIDI des fabricants et correspondances du projet libre Mixxx) ; MusicSorter n'est lié à
aucun fabricant.
Empreintes AcoustID : `bin/fpcalc.exe` de Chromaprint 1.5.1, non modifié (LGPL, voir `bin/LICENCE-fpcalc.txt`).

## Fabriquer l'installateur et publier

Depuis Linux, avec `uv`, `pip`, `mingw-w64` et `nsis` :

    python3 outils/windows/construire.py --travail build --sortie sortie          # l'installateur et le fichier .msmaj
    python3 outils/windows/construire.py --maj --travail build --sortie sortie    # le .msmaj seul (quelques secondes)
    python3 outils/publier.py --depot ../depot                                     # le code et la version pour tous, dans le dépôt GitHub

Une nouvelle version : changer `VERSION` dans `core/config.py`, écrire ce qui change dans `app/nouveautes.json`, passer les tests.
`outils/windows/moteur.txt` décrit Python et ses bibliothèques : s'il change, augmenter le numéro du moteur (tout le monde recevra
alors l'installateur complet au lieu du petit fichier).
