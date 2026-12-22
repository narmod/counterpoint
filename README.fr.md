# Counterpoint

**Toutes les facettes de l'info.** Counterpoint est un lecteur d'actualités à héberger chez soi. Il met côte à côte
les grands médias et les médias indépendants : on voit qui parle d'un sujet, avec quels mots, et qui se tait.

*[English version](README.md)* · Version actuelle : **0.20.2** · Licence AGPL-3.0

## Ce que fait l'application

- **Résumé** : l'actualité du jour (ou des derniers jours) résumée sans IA, l'essentiel puis thème par thème, imprimable.
- **Archives** : tous les titres gardés des mois (12 par défaut) après l'effacement des articles, avec recherche
  plein texte, courbe semaine par semaine et premier média à en avoir parlé.
- **Explorer** : tendances (sujets qui montent et qui retombent), personnalités et la façon dont chaque camp en
  parle, les mots qui fâchent, l'agenda des dates à venir citées dans l'actu, votre régime d'info, et chaque sujet
  partageable en image. Angles morts, Coulisses et Archives y sont aussi regroupés.
- **L'Essentiel** : une une de journal avec les sujets traités par le plus de médias.
- **Comparer** : chaque sujet s'ouvre sur deux colonnes, grands médias d'un côté, indépendants de l'autre,
  plus une colonne *« Vu du pays concerné »* avec la presse du pays dont on parle.
- **En bref, sans IA** : les phrases les plus représentatives de tous les articles, les noms et chiffres sur
  lesquels tout le monde s'accorde, et les mots que chaque camp emploie plus que l'autre.
- **Note d'indépendance financière** : qui paie chaque rédaction (détail plus bas). Elle mesure l'argent, pas la vérité.
  Tri et filtre des articles par note, et étoiles de confiance personnelles pour chaque média.
- **Angles morts** : les sujets traités par un seul camp, ce dont parlent les grands médias sans aucun
  indépendant, et l'inverse.
- **Coulisses** : copies de dépêches (le même texte, mot pour mot, dans plusieurs médias), titres modifiés après
  publication avec toutes les versions, et statistiques de chaque média (thèmes, sujets ignorés, mots, rapidité).
- **Autour de moi, département, région, pays, monde** : les articles locaux sont placés sur la carte grâce à la
  liste officielle des communes, avec un rayon autour de chez vous.
- **Thèmes** : politique, géopolitique, économie, santé, technologie, sciences, environnement, société, sport, culture…
- **155 médias, un fichier par pays**, activables d'un clic ; collez l'adresse de n'importe quel site et
  Counterpoint trouve son flux RSS.
- **Mode lecture** : le texte complet dans l'appli quand l'article est en accès libre, sinon son début et le lien.
  Les articles étrangers sont traduits.
- **Enquête** : un sujet cherché le plus largement possible (articles collectés, Google Actualités de plusieurs
  pays, presse mondiale GDELT, Wikipédia, autres moteurs via SearXNG, recherche sur le site de chaque média, réseaux ouverts rangés à part
  comme non vérifiés), gardé comme dossier.
- **Articles retirés** : les articles supprimés ou dépubliés après coup, avec leur copie dans l'Internet Archive.
- **Veille et sujets suivis** : alertes par mots-clés et sujets suivis sur plusieurs semaines, avec notifications.
- **Sports** : résultats, calendrier et classements (foot, rugby, basket, F1, tennis…) et vos équipes.
- **IA facultative** : analyse d'un sujet, synthèse d'enquête et brief du jour, avec le moteur de votre choix
  (Mistral, Claude, ChatGPT, Gemini, service compatible, ou Ollama en local). Désactivée par défaut.
- **Application installable** sur téléphone et ordinateur, avec lecture hors ligne. Sur téléphone, cinq onglets en bas
  (Une, Résumé, Explorer, Enquête, Plus) et les filtres dans un bouton ; sur ordinateur, le bandeau du journal avec un
  menu court, « Plus ▾ » et deux menus de filtres.
- **Multilingue** : français et anglais ; ajouter une langue, c'est traduire un fichier JSON.

Dans ses listes, Counterpoint n'affiche que les titres et de courts extraits, avec toujours le lien vers l'article original.

## Installation

Counterpoint tient dans une image Docker, `ghcr.io/narmod/counterpoint:latest` (amd64 et arm64), qui écoute
sur le port **8780** et garde tout dans **`/data`**. Placez `/data` dans un dossier sauvegardé.

### Essai rapide (n'importe quel ordinateur avec Docker)

```bash
docker run -d --name counterpoint -p 8780:8780 -v counterpoint-data:/data ghcr.io/narmod/counterpoint:latest
```

Ouvrez http://localhost:8780 puis **Réglages** (votre pays, votre commune, le rayon).
Le premier relevé de tous les flux prend une à deux minutes.

### Sur un NAS (QNAP, Synology, Unraid…) avec Docker Compose

1. Créez un dossier pour les données, par exemple `/share/Container/counterpoint` sur un QNAP.
2. **QNAP Container Station** : *Applications › Créer*, nom `counterpoint`, collez
   [`docker-compose.yml`](docker-compose.yml), *Valider*, *Créer*.
   **Synology Container Manager** : *Projet › Créer*, même fichier (chemin des données par ex. `/volume1/docker/counterpoint`).
   **Ailleurs** : `docker compose up -d` à côté du fichier.
3. Ouvrez `http://<votre-nas>:8780`.

Le fichier lance aussi **LibreTranslate** (traduction libre qui tourne chez vous). Au premier démarrage, il
télécharge les modèles de langue (2 à 3 Go, 10 à 30 minutes). Pas besoin de traduction ? Supprimez le bloc
`libretranslate` et choisissez un autre moteur, ou aucun, dans *Admin › Traduction*.

Pour protéger la page Admin, renseignez `COUNTERPOINT_ADMIN_PASSWORD` dans le fichier. Sans mot de passe,
toute personne qui accède à l'appli peut modifier ses réglages : acceptable à la maison, pas sur internet.

### Mises à jour

- **À la main** : récupérez la nouvelle image et recréez le conteneur (`docker compose pull && docker compose up -d`,
  ou *Recreate* dans Container Station). Les données restent dans `/data`.
- **Automatiquement** : [`deploy/auto-update.yml`](deploy/auto-update.yml) est une petite seconde application
  (`docker:cli`) qui vérifie chaque heure s'il existe une nouvelle image et recrée seulement le conteneur
  `counterpoint`. Elle a besoin du socket Docker ; gardez sa copie du compose identique à la vôtre.
  Arrêtez-la ou supprimez-la pour revenir aux mises à jour manuelles.

### Sur le téléphone (application installable)

Ouvrez Counterpoint dans le navigateur du téléphone, puis :

- **iPhone / iPad** : Safari › *Partager* › *Sur l'écran d'accueil*.
- **Android** : Chrome › menu ⋮ › *Installer l'application* (ou *Ajouter à l'écran d'accueil*).
- **Ordinateur** : icône d'installation dans la barre d'adresse (Chrome, Edge).

L'appli s'ouvre alors en plein écran, avec des raccourcis vers Dernières, Veille, Sauvegardés et Sports.

La **lecture hors ligne** (pages déjà ouvertes, articles sauvegardés, et *Réglages › Préparer la lecture hors ligne*)
demande une adresse **HTTPS** : les navigateurs ne l'autorisent que sur une adresse sécurisée. En `http://`
à la maison, l'icône sur l'écran d'accueil marche, mais il faut le réseau. Pour avoir le HTTPS : un proxy
inverse avec certificat (Caddy, Nginx Proxy Manager, Traefik), ou `tailscale serve` (qui donne aussi l'accès
hors de chez soi).

### Dans Home Assistant (accès à distance, un profil par personne)

L'app **Counterpoint** du dépôt [narmod/hassio-addons](https://github.com/narmod/hassio-addons/tree/main/counterpoint)
est une petite passerelle : Counterpoint continue de tourner sur le NAS, et Home Assistant l'affiche dans sa barre
latérale pour **tous ses utilisateurs**.

- On y accède **à distance** et en **HTTPS** par le même chemin que Home Assistant (Nabu Casa ou autre), y compris
  dans l'appli Home Assistant du téléphone. Pas d'autre mot de passe : c'est la connexion Home Assistant.
- Home Assistant dit à Counterpoint qui est connecté : chacun a **son profil** (favoris, régime d'info, étoiles de
  confiance, alertes, sujets suivis). Les sources, les réglages et les enquêtes restent communs.
- Ouvert directement sur le réseau local (`http://…:8780`), Counterpoint utilise le profil « Réseau local », qui garde
  tout ce qui existait avant. *Admin › Profils* permet de le copier vers un compte Home Assistant.
- Ces en-têtes ne sont pas un mot de passe : sur le réseau local, quelqu'un pourrait se faire passer pour un autre
  profil. L'administration garde son propre mot de passe (*Admin › Sauvegarde*).
- Dans Home Assistant, pas de lecture hors ligne ni d'icône séparée : on passe par l'appli Home Assistant.

### Sans Docker

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e .[dev]
COUNTERPOINT_DATA=./data counterpoint      # http://localhost:8780
pytest -q
```

### Variables d'environnement

| Variable | Par défaut | Rôle |
| --- | --- | --- |
| `COUNTERPOINT_DATA` | `/data` dans l'image | base, réglages, données de référence en cache |
| `COUNTERPOINT_ADMIN_PASSWORD` | vide | mot de passe de la page Admin |
| `PORT` / `HOST` | `8780` / `0.0.0.0` | écoute du serveur web |
| `TZ` | UTC | fuseau horaire des dates et du brief |
| `LOG_LEVEL` | `INFO` | journaux |

Les clés d'API (traduction, IA) ne passent jamais par des variables : collez-les dans la page Admin. Elles
restent dans la base, ne sont plus jamais affichées et sont exclues des exports de configuration.

## Utilisation

- **Admin** (`#/admin`) : tout se règle sans toucher aux fichiers. Fiche de chaque média (camp, portée, région,
  paywall, flux avec bouton de test, propriétaires, financement et aides à la presse avec sources), réglages
  avancés (relevé toutes les 20 min, conservation 7 jours, regroupement en sujets), barème de la note,
  traduction, IA, notifications, sauvegarde et restauration de la configuration. Le catalogue d'origine n'est
  jamais modifié ; « Revenir à la fiche d'origine » annule une modification.
- **Pays** : un fichier par pays dans `counterpoint/data/sources/`. Le réglage *Mon pays* définit l'onglet
  national, la presse « étrangère » des enquêtes et les médias activés par défaut.
- **Enquête** (`#/investigate`) : recherche large sur la période choisie (articles collectés, Google Actualités,
  GDELT, Wikipédia, autres moteurs via un service [SearXNG](https://docs.searxng.org/) libre et sans journal installé
  à côté de Counterpoint : Bing, DuckDuckGo, Qwant, Mojeek, Brave…, et la recherche du site de chaque média activé
  quand il répond en flux, indépendants en premier, et les réseaux ouverts sans compte, dans une colonne à part
  « Réseaux (non vérifié) » : Mastodon, Bluesky, Lemmy, Reddit, Hacker News, PeerTube), doublons retirés. Pour ménager
  le NAS : une seule enquête à la fois (les autres attendent leur tour), 8 connexions partagées, 800 résultats au plus
  (dont 150 messages des réseaux), médias connus en priorité. Au-delà de 250 résultats, l'appli propose de relancer
  plus ciblé : un mot à ajouter (les noms les plus cités) ou les semaines les plus actives, titres étrangers
  traduits, chronologie, colonnes grands médias / indépendants / étrangers, noms les plus cités, export Markdown ou CSV.
- **Traduction** : *Admin › Traduction* : LibreTranslate (par défaut, libre, local), DeepL ou Microsoft (votre clé),
  Google Traduction (sans clé, non officiel) ou aucune. Les traductions sont gardées en base.
- **Veille** (`#/watch`) : recherches par mots-clés vérifiées après chaque relevé. Les alertes 🔔 envoient une
  notification via un sujet [ntfy](https://ntfy.sh) ou un webhook JSON (Home Assistant, n8n…), réglés dans
  *Admin › Notifications*.
- **Sujets suivis** : *Suivre ce sujet* le garde des jours et des semaines ; sa page (`#/story/<id>`) montre la
  chronologie jour par jour, les nouveaux noms, les médias qui continuent ou ont arrêté d'en parler, et un récit IA facultatif.
- **Explorer** (`#/explore`) regroupe les pages d'analyse, toutes calculées sans IA :
  - *Les médias* (`#/media`, aussi dans le menu Plus) : le banc d'essai de tous les médias du catalogue, en un
    tableau triable et filtrable (recherche, type, pays, médias suivis ou tous) : pays, type, portée, propriétaire final
    et sa nature, financement, accès payant, note d'indépendance, vos étoiles, puis ce qui est mesuré sur la période
    (articles, part de textes propres, textes repris par d'autres, crédits d'agence, délai médian, part des sujets
    couverts, titres modifiés, articles retirés). Export CSV. La fiche d'un média (`#/source/<id>`) montre en plus la
    chaîne de propriété complète et le calcul de la note.
  - *Tendances* (`#/trends`) : articles par heure pour chaque sujet sur 24 h, les sujets en hausse (3 dernières
    heures comparées aux 9 précédentes), en baisse et les plus couverts.
  - *Personnalités* (`#/people`) : les noms repérés dans les titres et résumés sur 48 h, avec la part grands médias /
    indépendants. Chaque nom a sa fiche (`#/person/<nom>`) : mentions semaine par semaine dans les archives, les mots
    de chaque camp à son sujet, les noms souvent cités avec lui, les sujets en cours et les derniers articles.
  - *Les mots qui fâchent* (`#/words`) : les mots qu'un camp emploie nettement plus que l'autre sur 7 jours, puis sujet par sujet.
  - *Agenda de l'actu* (`#/agenda`) : les dates à venir citées dans les articles de la semaine (dates françaises et
    anglaises), avec leur phrase, par jour, classées vote, justice, réunion, mobilisation, lancement ou échéance.
    Repérées automatiquement : à vérifier.
  - *Mon régime d'info* (`#/diet`) : les articles ouverts depuis Counterpoint sur 7 à 365 jours : part grands médias /
    indépendants, médias, thèmes, note d'indépendance moyenne, et une alerte avec des sujets de l'autre camp quand
    80 % des lectures viennent d'un seul côté. Les lectures restent dans la base de votre serveur et s'effacent d'un clic.
  - *Partager en image* : sur chaque sujet, une image 1080×1350 avec le titre, la barre d'équilibre et les titres des
    deux colonnes, à partager depuis le téléphone ou à télécharger.
  - *Articles retirés* (`#/removed`) : chaque article est revérifié environ 6 h, 1 jour et 3 jours après sa sortie.
    Il compte comme retiré si sa page répond 404 / 410, 451 (raison juridique) ou renvoie vers l'accueil, deux fois
    à au moins une heure d'écart ; les sites qui refusent les robots ne comptent pas. Titre et résumé sont gardés,
    avec la copie de l'Internet Archive s'il y en a une, et la carte de l'article porte la mention « Retiré du site ».
  - Angles morts, Coulisses et Archives s'ouvrent aussi depuis Explorer.
- **Angles morts** (`#/blindspots`) : les sujets couverts par au moins deux grands médias et aucun indépendant,
  et l'inverse. Un média compte une fois même s'il publie plusieurs articles. Les filtres de zone et de thème
  s'appliquent, et le nombre minimum de médias se règle.
- **Coulisses** (`#/behind`), trois onglets calculés sans IA : *Copies de dépêches* (articles de médias différents
  dont le texte est en grande partie identique, le premier publié en tête, crédits AFP, Reuters…), *Titres modifiés*
  (l'ancienne version est gardée quand un flux renvoie un article connu avec un autre titre ou résumé) et
  *Médias comparés* (tableau triable). Chaque média a sa fiche (`#/source/<id>`, depuis la liste des Sources ou la
  fenêtre de la note) : thèmes comparés aux autres, grands sujets ignorés, ses mots, heures de publication, titres modifiés.
  Ces indications suivent les articles partout dans l'appli (« copie de … », « repris par n médias », dépêche AFP,
  « Titre modifié », nom du média cliquable), et les filtres de zone et de thème s'appliquent aussi aux Coulisses.
- **Résumé** (`#/summary`) : les 24 dernières heures (ou la fenêtre des sujets) : les cinq sujets à retenir avec leurs
  deux phrases les plus représentatives et les noms cités par tous, l'actualité autour de chez vous, puis les autres
  sujets thème par thème avec la part grands médias / indépendants. Sans IA ; si l'IA est activée, son brief s'affiche en haut.
- **Archives** (`#/archive`) : titre, début du résumé, lien, date et thèmes de chaque article gardés `archive_months`
  mois (12 par défaut, *Admin › Réglages avancés*, environ 1 Mo par jour), avec un index plein texte. Mots,
  "expression exacte", -mot exclu, filtres de dates, de camp et de média, courbe par semaine. Chaque sujet a un lien
  vers ses archives.
- **Sports** (`#/sports`) : résultats et calendrier de la semaine, classements et fiches d'équipe des principales
  ligues, à partir des données publiques d'ESPN (sans clé). Choisissez vos équipes pour les voir en premier.
  Des rubriques filtrent la page : *Tout*, *Mes équipes*, *En direct*, *Résultats*, *À venir*, *Classements*, puis
  par sport, par compétition et par nom d'équipe (les choix restent pendant la visite). Les matchs de vos équipes
  sont surlignés.
- **Rubriques** : sous le menu, une bande de rubriques comme dans un journal (À la une, Politique, Santé, Sport…).
  Sur L'essentiel, Dernières infos et Résumé, on passe à la rubrique suivante d'un balayage sur le téléphone, avec
  les flèches ← → du clavier, ou avec les boutons en bas de page. La rubrique Sport renvoie aussi vers la page Sports.
- **IA** : *Admin › IA*, choisissez un moteur et collez une clé ; *Lister les modèles* montre ceux que votre clé
  permet. L'IA rédige à la demande l'analyse d'un sujet, la synthèse d'une enquête, le récit d'un sujet suivi
  et le brief du jour. Les réponses sont gardées en base.

## La note d'indépendance financière

1. Recettes : quand un média publie ses comptes, chaque euro est pondéré selon qui l'a versé
   (lecteurs 1,0, petits dons 0,95, fondations 0,6, publicité 0,35, État 0,25, subventions du propriétaire 0,1).
   Sinon, une base selon le modèle économique (financé par les lecteurs 85, mixte 55, publicité 40, service public 35).
2. Propriétaires : les propriétaires ultimes sont trouvés en remontant la chaîne d'actionnaires dans les données
   [« Médias français, qui possède quoi ? »](https://github.com/mdiplo/Medias_francais). Le plus gros actionnaire
   à 25 % ou plus est considéré comme le contrôlant. Milliardaire −30, entreprise −15, État −10, coopérative −8,
   particulier −5, association 0, au prorata de la part détenue.
3. Médias hors de France : quand les données du Monde diplomatique ne couvrent pas un média, ses propriétaires
   viennent de [Wikidata](https://www.wikidata.org) (propriétaire, maison mère, puis un niveau au-dessus), signalés
   « à vérifier ». Chaque média est vérifié au plus une fois tous les 30 jours, par lots de 15, 5 s entre deux lots.
4. Médias publics et d'État : le [State Media Monitor 2026](https://statemediamonitor.com) (CC BY 4.0, 649 médias
   dans le monde) classe chaque média public selon son indépendance réelle vis-à-vis du gouvernement :
   contrôlé par l'État −25, capturé −20 à −15, indépendant +5 à +10. Barème réglable dans Admin › Barème.
5. Aides publiques à la presse : −1 point par million d'euros, jusqu'à −10.

Chaque fiche média ajoute des liens « Pour aller plus loin » selon le pays : Euromedia Ownership Monitor,
Media Pluralism Monitor (UE), Media Ownership Monitor de RSF (une vingtaine de pays).

### Des requêtes sobres

- Flux : 8 à la fois au plus, 2 par site, 1 s entre deux requêtes au même site, requêtes conditionnelles (ETag).
  Un flux qui ne publie rien est relu de moins en moins souvent (jusqu'à 6 cycles d'attente). Un site qui
  refuse (403, 429, 503) est mis en pause 30 min, puis 1 h, 2 h… jusqu'à 24 h, en respectant Retry-After.
- GDELT : une seule file pour toute l'appli, une requête toutes les 6,5 s (plus après un refus, 4 essais),
  période découpée en tranches de 15 jours (6 au plus) et réponses gardées 6 h en mémoire.
- Enquêtes : une recherche identique lancée il y a moins de 6 h est réutilisée, avec un bouton « Relancer quand même ».
- Regroupement en sujets : un index des mots limite les comparaisons aux sujets qui partagent des mots. Quelques secondes pour 2 000 articles, au lieu de plus d'une heure avant la 0.20.1.
- Pages : réponses compressées (gzip), seules les cartes affichées sont enrichies, et les calculs lourds (copies de dépêches, fiches des médias) sont préparés après chaque rafraîchissement plutôt qu'au premier affichage.

Les notes marquées ≈ sont des estimations en attendant des chiffres publiés. Une erreur ? Ouvrez un ticket avec un lien vers la source.

## Licence

AGPL-3.0. Données de propriété © Le Monde diplomatique & Acrimed ; communes © Etalab (Licence Ouverte) ;
sports : données publiques d'ESPN.
