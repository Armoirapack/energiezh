# Journal des modifications

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versions [SemVer](https://semver.org/lang/fr/).

## [Non publié]

## [0.14.0] - 2026-12-11

### Ajouté
- **Pluie dans l'heure de Météo-France (spec 011)** : la règle de pluie des volets (C3) peut s'appuyer sur la prévision immédiate de Météo-France, par pas de 5 minutes, avant Open-Meteo ; repli automatique sur Open-Meteo si elle a plus de 20 minutes, noté dans le journal. Ligne « pluie dans l'heure » et frise de 12 cases sur l'accueil, API `GET /api/rain/nowcast`. Connexion à Météo-France (étape 2) : API PIAF du portail des API, un point de grille et une requête par pas de 5 minutes (+5 à +85 minutes, au plus 19 requêtes toutes les 5 minutes), réponse lue en texte, sans nouvelle bibliothèque. La clé est lue dans le fichier `meteofrance.key` du dossier des données (voir le guide de déploiement, §17) ; sans ce fichier, rien ne change. Rappel sur l'accueil un mois avant l'expiration de la clé.

## [0.13.0] - 2026-12-11

### Ajouté
- **Volets en mode actif, volet par volet (spec 012)** : le mode « Actif » devient disponible dans la page « Réglages », et chaque volet a un nouvel interrupteur **« Automatique »**, éteint au départ. En mode actif, seuls les volets automatiques s'ouvrent et se ferment seuls, avec exactement les décisions du mode conseil ; les autres restent en conseil. Repasser en « Conseil » arrête tout dans la minute.
- Les mouvements commandés par Fluzh ne sont pas pris pour des mouvements à la main ; un mouvement à la main garde la priorité (programme suspendu jusqu'à la prochaine heure prévue).
- Hub qui ne répond pas : note dans le journal, alerte sur les téléphones (au plus une par volet et par heure), 3 nouvelles tentatives puis abandon jusqu'à la décision suivante.
- Accueil : mention « auto » et dernière action faite par Fluzh (« Ouvert par Fluzh à 8 h 55 ») ; le journal distingue « fait par Fluzh » et « conseil ».

### Modifié
- Feuille de route : pluie dans l'heure de Météo-France (spec 011) en pause, prévue en 0.14.0 ; prévision de la consommation renumérotée spec 013 (0.15.0).

## [0.12.0] - 2026-12-10

### Ajouté
- **Prévision de la production solaire (spec 010)** : rayonnement sur le plan des panneaux et température relus chaque heure auprès d'Open-Meteo (gardés dans la base), modèle physique simple plafonné à la puissance de l'onduleur, corrigé chaque jour heure par heure par la production réelle des 30 derniers jours (ombre de l'arbre le matin en été comprise).
- Page **« Prévisions »** (`/previsions`) : les 4 jours à venir (kWh, euros, meilleur créneau de 3 heures), la courbe heure par heure du jour choisi, la comparaison entre la prévision de la veille et la production réelle, l'écart moyen sur 30 jours, et la production de chaque panneau pour voir passer les ombres. Note « panneaux couverts ou onduleur arrêté ? » quand la production reste nulle malgré le soleil prévu.
- La prévision du lendemain est gardée chaque soir à 20 h (2 ans) pour la comparaison.
- **Bilans en euros** : tarifs datés (date de début, prix du kWh TTC, libellé) dans la page « Réglages », une ligne par changement de fournisseur ou d'offre ; chaque kWh est compté au prix de son jour. Coût de l'électricité achetée et économie grâce aux panneaux, en fourchette tant que l'injection n'est pas mesurée.
- Page « Historique » : bouton **kWh / €** pour tous les bilans et graphiques, retenu sur l'appareil.
- Réglages des panneaux : puissance crête, inclinaison, orientation, puissance maximale de l'onduleur.
- API : `GET /api/forecast/production`, `GET /api/forecast/comparison?date=`, `GET /api/forecast/panels?date=` ; `/api/stats` donne aussi les montants en euros.

### Modifié
- Mode conseil des volets : le plein soleil se juge sur le panneau le plus productif (multiplié par le nombre de panneaux) ; un panneau à l'ombre ne fait plus croire à un ciel couvert.

### Corrigé
- Journal : « Notification envoyée » n'apparaît plus quand aucun appareil n'est abonné ; le message indique le nombre d'appareils atteints.

### Technique
- Actions GitHub mises à jour vers leurs versions sur Node 24 (Node 20 n'est plus maintenu).

## [0.10.0] - 2026-12-10

### Ajouté
- **Volets en mode conseil (spec 009)** : chaque minute, Fluzh décide pour chaque volet ce qu'il ferait (ouvrir, fermer, attendre), d'après les règles revues de l'étude (programme P1 à P3, climat C1 à C4, règles communes T1, T2, T4), **sans bouger aucun volet**. Chaque décision qui change est notée avec sa règle et sa raison.
- Calculs locaux : position du soleil, lever et coucher (à moins d'une minute des éphémérides), jours fériés (Pâques comprise).
- Météo Open-Meteo relue toutes les 15 minutes (pluie au quart d'heure, orage, neige, température, ensoleillement), gardée dans la base ; au-delà de 3 heures sans mise à jour, les règles climat s'arrêtent, le journal le signale et une alerte part.
- Vacances de la zone B lues chaque semaine sur data.education.gouv.fr et gardées dans la base ; calendrier inconnu : jour compté sans école (T4), signalé.
- **Ensoleillement mesuré par les panneaux** (même pan que les Velux) : la production moyenne sur 15 minutes dit si le soleil frappe la façade (règle de chaleur C4), seuil réglable (1 200 W par défaut) ; sans mesure, la prévision prend le relais.
- Port « Capteurs » (pluie, ensoleillement, température) : une mesure locale récente passe avant la prévision. Aucun capteur réel encore.
- Page **« Journal des volets »** (`/volets/journal`) par jour et par volet, avec les mouvements faits à la main ; sur l'accueil, chaque volet montre son conseil et sa prochaine action prévue. API `GET /api/covers/decisions?date=&cover=`.
- Configuration : section `location` (coordonnées de la maison) dans `fluzh.yaml` ; sans elle, le mode conseil reste éteint et le pilotage manuel continue.

## [0.9.0] - 2026-12-10

### Ajouté
- **Page « Réglages » (spec 008, ADR 0011)** : tous les réglages d'usage se font depuis Fluzh, par toute personne autorisée, sans fichier ni redémarrage. Chaque valeur est contrôlée par le Pi, peut revenir à sa valeur par défaut, et chaque changement est noté dans un historique (qui, quand, avant, après), gardé 2 ans.
- Volets : nom affiché, profil (normal ou chambre), interrupteurs Programme et Climat, volet par volet ; la page d'accueil les montre. Réglages des horaires, du climat et de la batterie, utilisés par le mode conseil à venir (0.10.0).
- Alertes : heures calmes, seuil de surplus et notification de démarrage réglables à chaud.
- API : `GET` et `PUT /api/settings`, `PUT /api/covers/{id}/settings`, `GET /api/settings/history`.

### Modifié
- Les valeurs `notifications` et `velux.volets` de `fluzh.yaml` deviennent des valeurs de départ : une fois changées depuis la page, la page l'emporte.

## [0.8.0] - 2026-12-09

### Ajouté
- **Pilotage des volets Velux depuis Fluzh (spec 007, ADR 0010)**, à la maison comme à distance : section « Volets » avec la position de chaque volet en direct, boutons Ouvrir et Fermer, réglage par pas de 10 % et « Tout fermer ». Fluzh ne bouge jamais un volet de lui-même.
- Connexion locale au hub VELUX ACTIVE en HomeKit (bibliothèque `aiohomekit`), sans cloud ni changement réseau : notifications en direct, relecture toutes les 5 minutes, reconnexion automatique, 3 essais avant de signaler un échec.
- `fluzh velux-pair` (code saisi sans écho, clés en 600, relues avant d'annoncer la réussite) et `fluzh velux-unpair`.
- API : `GET /api/covers`, `PUT /api/covers/{id}`, `POST /api/covers/close-all` (authentification exigée, commandes d'un autre site refusées). Chaque commande est journalisée avec l'adresse de la personne.
- Simulateur de 8 volets (`velux.mode: simulator`) pour développer sans matériel.

## [0.7.0] - 2026-12-09

### Ajouté
- **Alertes sur le téléphone par notifications web (spec 006, ADR 0009)**, sans application à installer : bouton « Activer les alertes » dans Fluzh ouvert depuis l'écran d'accueil. Le contenu est chiffré de bout en bout (RFC 8291) et les clés VAPID restent sur le Pi.
- Les alertes sont **désactivées par défaut** : chacun les active lui-même, appareil par appareil.
- `fluzh push-keys` crée les clés une fois, sans jamais les remplacer. `fluzh notify-test` envoie un essai à tous les appareils abonnés.
- API : `GET /api/push/key`, `POST` et `DELETE /api/push/subscriptions`. Seuls les services d'envoi d'Apple, Google, Mozilla et Microsoft sont acceptés.

### Retiré
- **ntfy** : adaptateur, section `notifications.ntfy` et documentation (WPN-10). Il n'avait jamais été configuré.

## [0.6.0] - 2026-12-09

### Ajouté
- **Accès familial (spec 005)** : avec `auth.mode: cloudflare_access`, Fluzh vérifie le jeton Cloudflare Access de chaque requête et de chaque WebSocket (signature, audience, émetteur, expiration), et l'adresse mail avec sa propre liste. Sans jeton valide : 403.
- Adresse de la personne connectée et lien « Se déconnecter » dans l'en-tête des pages (`/api/me`).
- En-têtes de sécurité et interdiction du cache sur toutes les réponses.
- Conteneur `cloudflared` (tunnel sortant vers fluzh.fr) dans `deploy/docker-compose.yml`.

### Modifié
- Plus aucun port publié sur le Pi : Fluzh n'est plus joignable directement depuis le WiFi.
- `scripts/deploy.py` lit `/health` dans le conteneur, garde le jeton du tunnel dans `.env` et refuse de déployer sans lui.

## [0.5.0] - 2026-12-08

### Modifié
- **Le projet s'appelle désormais Fluzh** (ADR 0007) : flux, flouze et breton. Le renommage est net, sans rétrocompatibilité : paquet et commande `fluzh`, configuration `fluzh.yaml`, variables `FLUZH_*`, base `fluzh.sqlite`, sauvegardes `fluzh-AAAA-MM-JJ.sqlite.gz` vers le dossier Drive `fluzh-sauvegardes`, image `ghcr.io/<propriétaire>/fluzh`, conteneur et dossier `fluzh` sur le Pi. La migration du Pi est décrite dans `docs/migration-fluzh.md`.
- Nouvelles ADR 0008 (accès familial par fluzh.fr) et 0009 (notifications web), nouvelles specs 005 et 006, feuille de route revue.

## [0.4.0] - 2026-12-08

### Ajouté
- **Notifications sur le téléphone (spec 004)**, par l'app ntfy :
  - **surplus solaire** : injection mesurée, ou, sans mesure d'injection, soutirage nul pendant que les panneaux produisent ;
  - **Linky muet** ;
  - **onduleur muet en pleine journée** ;
  - **sauvegarde en retard**, sur le Pi ou sur Google Drive ;
  - **démarrage d'energiezh**.
- **Moteur anti-harcèlement** : délai avant d'alerter, fin d'alerte, intervalle minimum, message « tout est rentré dans l'ordre », heures calmes de 22 h à 7 h. Ce qui est encore d'actualité est envoyé au réveil.
- `energiezh notify-test` : notification d'essai.
- Le script de copie sur Google Drive note chaque envoi réussi (`.drive-ok`), pour l'alerte de sauvegarde.
- Guide de déploiement, § 11.

## [0.3.1] - 2026-12-08

### Ajouté
- **Sauvegarde nocturne de l'historique** (HIS-07) : à 3 h 15, copie cohérente et compressée de la base dans `data/backups`, les 2 plus récentes gardées. L'enregistrement continue pendant la copie.
- **Copie sur Google Drive** (HIS-08) : script et minuterie systemd pour le Pi (`deploy/sauvegarde/`), avec rclone. 7 copies gardées. Procédures d'installation et de restauration : guide de déploiement, § 10.
- Configuration : `storage.backup_enabled`, `backup_dir`, `backup_hour`, `backup_keep`.

## [0.3.0] - 2026-12-08

### Ajouté
- **Accès depuis l'extérieur (spec 003)** par Tailscale : energiezh est accessible depuis l'iPhone partout, en HTTPS, sans rien ouvrir sur la box (ADR 0006, guide de déploiement § 9).
- **Installable sur l'écran d'accueil** : manifeste, icône (soleil, maison et éclair) et ouverture en plein écran sur iPhone.

### Modifié
- Feuille de route : l'accès distant devient l'étape 3, les alertes passent en 4 et les prévisions en 5.

## [0.2.1] - 2026-12-08

Fin de l'étape 2 (historique) : les pages.

### Ajouté
- **Page Historique** (`/historique`, spec 002 PAG), avec trois vues :
  - **Jour** : courbes de puissance au pas de 5 minutes ;
  - **Mois** : colonnes par jour ;
  - **Année** : colonnes par mois.
- Pour chaque période : production, soutirage, injection, consommation de la maison et taux d'autoproduction. Le survol (ou le doigt) affiche les valeurs, et un clic sur une colonne ouvre son détail. Chaque graphique a aussi une vue en tableau.
- Menu « Temps réel / Historique » en haut des pages.
- Chaque grandeur a désormais sa couleur, identique sur toutes les pages : bleu pour le soutirage, orange pour la production, turquoise pour l'injection. La palette est validée pour les daltoniens.
- `scripts/demo_history.py` : base d'historique simulée, pour le développement.

## [0.2.0] - 2026-12-08

Début de l'étape 2 (historique) : les données s'enregistrent et les bilans sont disponibles par l'API. Les pages et graphiques arrivent en 0.2.x.

### Ajouté
- **Historique (spec 002)** : enregistrement en SQLite (`/data/energiezh.sqlite` dans Docker). Les puissances sont gardées minute par minute (moyenne, min, max), et les index relevés chaque quart d'heure.
- Contrôle des index : une valeur qui recule ou qui avance trop vite est écartée. Après 20 rejets de suite, elle devient la nouvelle référence (compteur remplacé).
- Bilans par jour, mois et année en heure locale, changements d'heure compris : soutirage, injection, production, autoconsommation, consommation de la maison et taux. Ils sont calculés à partir des index, donc exacts même s'il manque des données.
- API `GET /api/stats` et `GET /api/history` (documentation sur `/docs`).
- Configuration : `timezone` (Europe/Paris par défaut) et section `storage` (`enabled`, `path`, `sample_retention_days`).

## [0.1.1] - 2026-12-08

### Corrigé
- Carte « Injection » : le message « Linky en mode historique » devient « Non transmise par le Linky (réglage Enedis) », juste aussi en mode standard sans paramétrage producteur.
- `tic-dump` : message plus précis quand `SINSTI` est absent.

### Ajouté
- Commande de déploiement `uv run scripts/deploy.py [--version X.Y.Z]` : met à jour le Raspberry Pi avec l'image GHCR et vérifie `/health`.
- `docker-compose.yml` prêt pour le PiTInfo (`/dev/ttyAMA0`), journaux limités à 30 Mo, heure locale.

## [0.1.0] - 2026-12-08

Première version : affichage en temps réel du Linky et de l'onduleur Deye, en service sur le Raspberry Pi.

### Corrigé
- Windows : ajout de la dépendance `tzdata` (base des fuseaux horaires absente du système, détecté par la CI).
- Port série du Raspberry Pi : réouverture automatique quand il reste bloqué sur des octets nuls après un changement de vitesse (`tic-dump` en mode `auto` échouait une fois sur trois environ).

### Ajouté
- Détection automatique du mode TIC (`mode: auto`), y compris la bascule historique → standard en cours de fonctionnement.
- Affichage adapté au mode historique : injection « n/d », bandeau « Vous ne tirez rien du réseau » quand le soutirage est nul avec de la production.
- **Temps réel (spec 001)** : page web mise à jour en direct par WebSocket. Elle affiche le soutirage, l'injection, la production solaire et la consommation estimée de la maison, avec une alerte verte quand on injecte.
- Source Linky : décodage TIC des modes standard et historique (sommes de contrôle vérifiées), lecture sur port série avec reconnexion automatique, simulateur de compteur.
- Source onduleur Deye : lecture locale par le protocole Solarman V5 ; état « veille » la nuit.
- Commande `energiezh tic-dump` : diagnostic de la liaison TIC (mode détecté, injection, taux d'erreur), enregistrement de trames anonymisées.
- Guide de déploiement pour Raspberry Pi 3 B+ avec PiTInfo.
- API `GET /api/live`, bus d'événements interne, état de chaque source (ok / veille / erreur).
- Socle du projet : structure ports et adaptateurs, configuration YAML validée, endpoint `/health`.
- Outillage : uv, ruff, mypy strict, pytest avec couverture, pre-commit.
- CI GitHub Actions (Linux, macOS, Windows) et construction de l'image Docker arm64.
- Workflow de release : image multi-architecture publiée sur GHCR et release GitHub.
- Specs 000 (vision) et 001 (temps réel Linky + Deye), ADR 0001 à 0004.

[Non publié]: https://github.com/Armoirapack/fluzh/compare/v0.7.0...HEAD
[0.7.0]: https://github.com/Armoirapack/fluzh/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/Armoirapack/fluzh/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/Armoirapack/fluzh/compare/v0.4.0...v0.5.0
[0.1.1]: https://github.com/Armoirapack/fluzh/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/Armoirapack/fluzh/releases/tag/v0.1.0
