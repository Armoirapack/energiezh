# Étude — Pilotage des volets roulants Velux

| Statut | Date | Suite |
|---|---|---|
| Étude terminée ; V1 réussi le 2026-12-09 ; V2 (pilotage manuel) déployé en 0.8.0 ; **toutes les décisions prises le 2026-12-10** (§9) | 2026-12-10 | **Étape 8 de la [feuille de route](../spec/000-vision.md#feuille-de-route) (0.8.0)**, avancée avant les prévisions à la demande de l'utilisateur |

## 1. Objectif

Faire piloter les volets roulants Velux par fluzh :

- **automatiquement** : protéger de la chaleur, de la pluie et des intempéries, capter le soleil l'hiver, fermer la nuit ;
- **manuellement**, depuis la page de Fluzh, **à la maison comme à distance**, par **tous les membres de la famille, pour tous les volets** (décidé le 2026-12-09).

Deux familles de règles guident les automatismes (revues avec l'utilisateur le 2026-12-10), activables séparément pour chaque volet :

- **le programme** : ouvertures et fermetures à heure fixe, selon le profil de la pièce (« normal » ou « chambre ») et le calendrier (§6, règles P1 à P3) ;
- **le climat** : météo du moment ou prévue (chaleur, pluie, grêle, orage, gel), pour protéger la maison et les Velux (§6, règles C1 à C4).

## 2. Installation concernée

| Élément | Détail |
|---|---|
| Volets | **8 volets roulants Velux solaires** : chaque volet a un panneau et une batterie, donc un nombre de mouvements à économiser |
| Fenêtres | Fenêtres de toit, toutes sur le pan **sud-est** du toit de la longère (faîtage orienté nord-est / sud-ouest, pan tourné vers un azimut d'environ **136°**, relevé sur le plan cadastral le 2026-12-10), **comme les panneaux photovoltaïques**, sous un **toit en ardoise** : une journée ensoleillée chauffe l'étage même vers 24 °C (constat de l'utilisateur, 2026-12-10) |
| Hub | **VELUX ACTIVE with NETATMO** (modèle NXG01E / 3LG E01 EU) : WiFi, radio io-homecontrol 868 MHz, **HomeKit** (passerelle). **Appairé à Fluzh depuis le 2026-12-09** (retiré de l'app Maison). Pas de compte Velux Active |
| Code d'appairage HomeKit | Sur l'étiquette du hub. **Ne jamais le recopier dans le dépôt** |
| Noms des volets | **Le hub ne transmet pas les noms** (chaque volet s'appelle « Roller Shutter »). La correspondance volet ↔ pièce a été faite au test V1, en ouvrant les volets un par un ; elle est gardée dans la configuration du Pi, pas dans le dépôt |
| Chambres des enfants | **Deux chambres, un Velux à volet roulant chacune** : règle d'usage particulière (§6 bis) |

Conséquences :

- **Le soleil frappe les Velux du lever jusqu'au début d'après-midi** (façade sud-est). En été, la chaleur entre surtout le matin.
- **La production de l'onduleur Deye mesure directement l'ensoleillement des Velux**, puisque les panneaux ont la même orientation. Pas de capteur à ajouter.
- Volets solaires : **limiter les mouvements**, surtout en hiver.

## 3. Exigences

| ID | Exigence |
|---|---|
| EX-1 | Ouvrir, fermer ou régler la position de chaque volet depuis la page de Fluzh, à la maison et à distance |
| EX-2 | Automatismes décrits au §6, **réglables depuis l'interface de Fluzh** (EX-11), sans modifier le code ni un fichier |
| EX-3 | **Ne jamais être indispensable** : si fluzh est arrêté, les volets restent pilotables par les **télécommandes** (vérifié le 2026-12-09 après la réinitialisation du hub). La famille n'utilise pas l'app Velux Active. On peut rendre le hub à l'app Maison sans réinitialisation (§7, retour arrière) |
| EX-4 | Respecter le pilotage manuel : un volet bougé à la main n'est pas contredit par le **programme** ; les **protections climat** passent quand même (§6, T1) |
| EX-5 | Économiser la batterie des volets solaires (quota de mouvements, §6) |
| EX-6 | Expliquer chaque décision : un journal indique ce qui a été fait, ou aurait été fait, et pourquoi |
| EX-7 | Sécurité : aucun pilotage possible sans authentification ; aucun port ouvert sur la box internet |
| EX-8 | **Usage par pièce** : chaque volet appartient à une pièce, et chaque pièce peut avoir son propre profil d'usage (§6 bis), **réglable depuis l'interface** (EX-11) |
| EX-9 | **Profil « chambre »** (précisé le 2026-12-10) : les jours sans école (week-end, jours fériés, vacances scolaires de la zone B), le volet ne s'ouvre automatiquement **qu'à partir de midi** (heure réglable, §6, P2). Les protections climat et la fermeture du soir s'appliquent normalement, et on peut toujours l'ouvrir à la main ou depuis Fluzh. Les jours d'école, règle normale. Au départ, les chambres de Gaspar et de Selma ont ce profil. **On peut le donner ou le retirer à tout moment à n'importe quel volet** depuis Fluzh, par exemple au bureau ou à la salle vidéo quand ils servent de chambre d'amis ; le changement s'applique dès la décision suivante |
| EX-11 | **Réglages depuis l'interface** (décidé le 2026-12-10) : tous les réglages d'usage se font dans Fluzh, sans toucher au code ni à un fichier. Volets : heures, décalages, seuils, façade au soleil, quota, profils des pièces, noms des volets, mode conseil ou actif. Alertes : heures calmes, seuil de surplus, notification de démarrage. **Toute personne autorisée à entrer dans Fluzh peut les modifier**. Chaque réglage a une valeur par défaut, chaque valeur est contrôlée (bornes) avant d'être enregistrée, et chaque modification est journalisée (qui, quand, avant, après). Les réglages sont gardés sur le Pi, dans la base, et inclus dans la sauvegarde nocturne. Restent dans le fichier du Pi, pour la sécurité : adresses autorisées, Cloudflare, adresse de l'onduleur, clés et appairage |
| EX-10 | **Calendrier** : Fluzh connaît les week-ends, les jours fériés (calculés sur le Pi, Pâques et Pentecôte comprises) et les vacances scolaires de la zone B (calendrier officiel de l'Éducation nationale, gardé en cache sur le Pi). Si le calendrier est inconnu, il se comporte comme un jour sans école : pas d'ouverture automatique des chambres avant midi |
| EX-12 | **Programme et climat, volet par volet** (revu le 2026-12-10) : chaque volet a deux interrupteurs, modifiables à tout moment depuis Fluzh : **Programme** (règles P1 à P3) et **Climat** (règles C2 à C4). Les deux activés : automatique complet. Programme seul : horaires sans tenir compte de la météo. Climat seul : Fluzh ne bouge le volet que pour le protéger, puis le remet comme il était. Les deux désactivés : **manuel complet**, Fluzh ne bouge jamais ce volet de lui-même. L'état des interrupteurs est visible sur la page « Volets ». Le gel (C1) s'applique toujours : il ne fait qu'empêcher un mouvement automatique |
| EX-13 | **Capteurs locaux, en option** (demandé le 2026-12-10) : Fluzh doit pouvoir utiliser, s'ils sont ajoutés un jour, des capteurs de **pluie**, d'**ensoleillement** et de **température** installés à la maison (§4 bis). Un capteur présent et à jour passe avant la météo en ligne ; s'il ne répond plus, Fluzh revient à la météo en ligne et le signale. Sans capteur, tout fonctionne avec la météo en ligne et la production des panneaux. **Aucun achat sans l'accord de l'utilisateur** |

## 4. Options d'intégration

| Option | Principe | Avantages | Inconvénients |
|---|---|---|---|
| **A. HomeKit local** ✅ **retenue** | fluzh devient le contrôleur HomeKit du hub (bibliothèque Python `aiohomekit`, utilisée par Home Assistant) | Gratuit, local, sans cloud. (Les capteurs du hub ne sont pas exposés en HomeKit : constaté en V1) | Le hub doit être **retiré de l'app Maison d'Apple** (un seul contrôleur HomeKit). Siri et l'app Maison ne pilotent plus les volets |
| B. Interface VELUX KLF 200 (repli) | Boîtier Velux officiel avec interface locale (`pyvlx`) | Officiel, stable ; l'app Maison est conservée | 150 à 200 € ; un boîtier de plus à associer aux moteurs |
| C. Cloud Velux / Netatmo ❌ | Interface en ligne du fabricant | Rien à installer | Non officielle, peut cesser de fonctionner ; dépend d'Internet |

**Décision : option A**, acceptée par l'utilisateur et **confirmée par le test V1 du 2026-12-09** ([ADR 0010](../adr/0010-velux-homekit-local.md)) : le pilotage manuel passe par fluzh. L'option B reste le repli si l'appairage se révélait instable. Une évolution possible : fluzh se présente lui-même comme un appareil HomeKit (`HAP-python`), pour rendre les volets à l'app Maison et à Siri.

## 4 bis. Capteurs locaux (option, EX-13)

Le hub Velux n'expose aucun capteur (constaté en V1). Aujourd'hui, Fluzh s'appuie donc sur la **météo en ligne** (Open-Meteo, mise à jour tous les quarts d'heure) et sur la **production des panneaux** (même orientation que les Velux), qui mesure déjà le soleil réel.

Des capteurs installés à la maison rendraient les règles plus réactives et plus justes :

| Capteur | Apport | Règles concernées |
|---|---|---|
| **Pluie** (sur le toit ou près d'un Velux) | Fermeture dès les premières gouttes d'une averse, sans attendre la prévision | C3, et C1 (pluie avant gel) |
| **Ensoleillement** (luminosité extérieure) | Soleil réel sur la façade, même quand les panneaux sont à l'ombre ou bridés | C4 |
| **Température** (extérieure, et à l'étage sous l'ardoise) | Chaleur réelle à la maison ; à l'étage, mesure de l'effet recherché | C4, C1 |

Principes :

- Fluzh lit les capteurs par un **port « Capteurs »** (comme les sources Linky et Deye), avec un adaptateur par technologie : station météo en WiFi, capteurs Zigbee, ou capteurs HomeKit. Le choix du matériel se fera au moment de l'achat, selon ce qui se lit **en local, sans cloud**.
- Chaque capteur se déclare dans les réglages (EX-11) : type, emplacement, et règles qu'il alimente.
- Un capteur à jour passe avant la météo en ligne. S'il ne répond plus (au-delà de 15 minutes, réglable), Fluzh revient à la météo en ligne, le note dans le journal et envoie une alerte.
- Les règles ne changent pas : seule la source de la mesure change. Les specs V3 et V4 prévoient donc la source « capteur » dès le départ, même sans capteur installé.

## 5. Architecture cible

```
  iPhone (maison ou ailleurs) ── fluzh.fr (Cloudflare Access) ──► Fluzh (Raspberry Pi)
                                                 │
        ┌────────────────────────────────────────┼─────────────────────────┐
        │ Sources                                │ Décision                │ Action
        │ - production Deye (soleil réel)        │ moteur de règles        │ port « Volets » (Cover)
        │ - météo Open-Meteo (prévisions,        │ (§6) + quota            │  └ adaptateur HomeKit
        │   pluie, grêle, neige, température)    │ + journal des décisions │      (aiohomekit)
        │ - capteurs locaux, en option (§4 bis)  │                         │
        │ - position du soleil (calcul local)    │                         │        │
        │                                        │                         │        ▼
        └────────────────────────────────────────┴─────────────────────────┘   Hub VELUX ACTIVE
                                                                                   │ io-homecontrol
  Télécommandes (secours) ───────────────────────────────────────────────────►  8 volets
```

- **Nouveau port** `Cover` (dans `ports/`) : lister les volets, lire leur position, demander une position (0-100 %), être prévenu des mouvements.
- **Adaptateur HomeKit** (dans `adapters/velux/`) : implémente `Cover`. Un **simulateur de volets** permet de développer et de tester sans matériel, comme le simulateur TIC.
- **Position du soleil** : calculée localement (azimut et hauteur), à partir des coordonnées de la maison.
- **Moteur de règles** : celui de l'étape 3 de la feuille de route, réutilisé.
- **Page web** : une section « Volets » (boutons, position, automatisme actif ou en pause, dernière décision et sa raison).
- **Accès à distance** : par fluzh.fr, avec l'identité vérifiée par l'application ([spec 005](../spec/005-acces-familial.md), à faire **avant** de permettre le pilotage à distance). Droits : toute personne autorisée à entrer dans Fluzh pilote tous les volets (décidé le 2026-12-09).

## 6. Règles d'automatisme (revues le 2026-12-10)

### Réglages de chaque volet

| Réglage | Choix | Effet |
|---|---|---|
| **Profil** | normal / chambre | Heure d'ouverture du matin (P1 ou P2) |
| **Programme** | activé / désactivé | Ouverture du matin, fermeture du soir (P1 à P3) |
| **Climat** | activé / désactivé | Protections contre la grêle, la pluie et la chaleur (C2 à C4) |

| Programme | Climat | Comportement |
|---|---|---|
| ✅ | ✅ | **Automatique complet** |
| ✅ | ❌ | **Horaires seuls**, quel que soit le temps |
| ❌ | ✅ | **Protection seule** : fermeture pour la grêle, la pluie ou la chaleur, puis retour à la position d'avant |
| ❌ | ❌ | **Manuel complet** : aucun mouvement automatique |

### Famille « Programme » (P)

| # | Quand | Action |
|---|---|---|
| **P1** | Matin, profil normal, ou profil chambre un jour d'école | **Ouvrir** au lever du soleil, pas avant **7 h 30** |
| **P2** | Matin, profil chambre, **jour sans école** (samedi, dimanche, jour férié, vacances de la zone B) | **Ouvrir à midi** |
| **P3** | Soir, tous les profils | **Fermer 15 min après le coucher du soleil** |

### Famille « Climat » (C)

| # | Quand | Action |
|---|---|---|
| **C1 — Gel ou neige** | Neige, ou gel après des précipitations | **Aucun mouvement automatique** jusqu'au dégel : un volet pris dans la glace peut abîmer son moteur. S'applique à tous les volets, même si le climat est désactivé |
| **C2 — Grêle ou orage** | Orage ou grêle en cours ou prévus dans les 3 h | **Fermer** ; rouvrir après l'épisode |
| **C3 — Pluie moyenne ou forte** | Pluie moyenne ou forte en cours, ou prévue dans l'heure | **Fermer**, pour protéger les vitrages et les joints (certains Velux sont anciens) ; rouvrir **1 h après la fin de la pluie**. La pluie faible ou la bruine ne déclenchent rien |
| **C4 — Chaleur** | Journée prévue à **24 °C ou plus** et **ensoleillée** | **Fermer, même si quelqu'un a ouvert le volet**, tant que le soleil frappe la façade ; rouvrir quand elle passe à l'ombre |

**Rouvrir**, pour C2 à C4 : remettre le volet là où il devrait être. Avec le programme activé, c'est la position prévue à ce moment de la journée ; sans programme, c'est la position d'avant la fermeture. La nuit, le volet reste fermé.

**Réouverture à la main pendant une protection** (C3, C4) : si quelqu'un rouvre un volet que Fluzh a fermé pour la pluie ou la chaleur, Fluzh respecte ce choix **1 heure** (réglable), puis referme si la condition dure. Fluzh ne « lutte » donc pas contre une personne, mais la protection reprend.

### Règles communes (T)

| # | Règle |
|---|---|
| **T1 — Respect de la main** | Un volet bougé à la main (télécommande ou Fluzh) n'est plus bougé **par le programme** jusqu'à la prochaine heure programmée. Les protections climat (C2 à C4) passent quand même |
| **T2 — Batterie** | Au plus N mouvements automatiques par volet et par jour. Les **fermetures de protection passent toujours** ; quand le quota est atteint, c'est la réouverture qui est supprimée, et le volet reste fermé |
| **T3 — Mode conseil ou actif** | Réglage général : en mode conseil, Fluzh note ce qu'il aurait fait sans rien bouger |
| **T4 — Calendrier inconnu** | Fluzh considère que c'est un jour sans école (ouverture des chambres à midi) |

### Ordre de priorité (la première règle qui s'applique décide)

1. **C1 gel** : bloque tout mouvement automatique
2. **C2 grêle ou orage** : ferme
3. **C3 pluie moyenne ou forte** : ferme
4. **C4 chaleur** : ferme, même après une ouverture à la main
5. **T1 main** : protège seulement contre le programme
6. **P1, P2, P3** : horaires

Exemple : un samedi chaud et ensoleillé, la chambre de Selma ne s'ouvre pas à midi ; elle s'ouvre quand la façade passe à l'ombre, puis se ferme le soir.

**Hiver** : P1 ouvre le matin pour profiter du soleil, et P3 ferme le soir pour isoler. Pas d'autre règle d'hiver (décidé le 2026-12-10).

### Paramètres (valeurs par défaut, toutes modifiables depuis Fluzh : EX-11)

| Paramètre | Valeur par défaut |
|---|---|
| Heure minimale d'ouverture le matin (P1) | **7 h 30** |
| Heure d'ouverture des chambres les jours sans école (P2) | **12 h 00** |
| Décalage de fermeture après le coucher du soleil (P3) | **+ 15 min** |
| Seuil de chaleur (C4 : température maximale prévue du jour) | **24 °C** (toit en ardoise) |
| Soleil sur la façade (C4) | **production des panneaux ≥ 1 200 W** en moyenne sur 15 min (décidé le 2026-12-10 ; panneaux au sol alignés sur la maison (136°), un arbre ombrage une partie d'entre eux certains matins d'été : en 0.12.0, jugement d'après le panneau le plus productif, spec 010) ; sans mesure (nuit, onduleur muet) : ensoleillement prévu ≥ 4 h dans la journée. Un capteur d'ensoleillement, s'il est installé, passe en premier |
| Façade au soleil (C4) | azimut du soleil entre **46° et 226°** (pan tourné vers 136° ± 90°), hauteur > 5° ; confirmé par la production des panneaux |
| Pluie moyenne ou forte (C3) | **≥ 2,5 mm/h** (limite habituelle entre pluie faible et modérée), ou averse annoncée moyenne ou forte |
| Délai de réouverture après la pluie (C3) | **1 h** sans pluie moyenne ou forte |
| Grêle ou orage (C2) | codes météo d'orage (avec ou sans grêle) prévus dans les 3 h |
| Gel (C1) | température ≤ 1 °C avec précipitations dans les 12 h précédentes, ou neige au sol |
| Respect d'une réouverture à la main pendant une protection | **1 h** |
| Quota de mouvements par volet (T2) | 6 par jour d'avril à septembre, 4 par jour d'octobre à mars |

**Sans capteur de pluie**, Fluzh s'appuie sur la météo en ligne, mise à jour tous les quarts d'heure : une averse soudaine peut être détectée avec quelques minutes de retard. Un capteur de pluie (§4 bis) supprime ce retard.

## 6 bis. Profils, interrupteurs et calendrier

Tout se règle **depuis l'interface de Fluzh** (EX-11), à tout moment, volet par volet : profil (« normal » ou « chambre »), interrupteurs Programme et Climat (EX-12). Pour le profil « chambre », on règle l'heure d'ouverture des jours sans école (midi par défaut) et on coche les jours concernés (week-end, jours fériés, vacances de la zone B).

Au départ : chambres de Gaspar et de Selma en profil « chambre », tous les autres volets en profil « normal », tous les volets avec Programme et Climat activés. Les noms des volets et les profils sont gardés sur le Pi, pas dans le dépôt ; les noms écrits aujourd'hui dans `fluzh.yaml` (spec 007) servent de valeurs de départ.

**Source du calendrier** : jeu de données « Calendrier scolaire » de data.education.gouv.fr (zone B), relu une fois par semaine et gardé en cache sur le Pi, pour fonctionner même sans Internet pendant plusieurs mois. Les vacances commencent le samedi après la fin des cours et s'achèvent le jour de la reprise (au matin, la règle normale s'applique).

### Mise en service

1. **Mode conseil** (1 à 2 semaines) : fluzh **écrit** dans le journal ce qu'il aurait fait, sans bouger les volets. On ajuste les paramètres.
2. **Mode actif** : fluzh agit. Le mode conseil reste disponible à tout moment.

## 7. Risques et résultats du test de connexion (V1, 2026-12-09)

| Point | Pourquoi c'est important | Résultat du test V1 | Conséquence |
|---|---|---|---|
| Les 8 volets sont-ils visibles individuellement en HomeKit ? | Pilotage par pièce | ✅ **Oui** : 8 volets roulants distincts, chacun avec son numéro de série | Pilotage volet par volet |
| Les noms sont-ils transmis ? | Affichage | ❌ **Non** : tous s'appellent « Roller Shutter » | Correspondance numéro de série → nom dans la configuration du Pi (faite en V1) |
| Position réelle et commande | Pilotage, affichage, règle T1 | ✅ Position réelle, position voulue (0 à 100 %) et état du mouvement, lisibles et pilotables. Les caractéristiques annoncent des notifications en direct | Les mouvements par télécommande seront vérifiés en V2 (VLX-11) |
| Niveau de batterie des volets | Quota adapté à la batterie | ❌ **Non exposé** | Quota fixe (§6) |
| Capteurs du hub (température, humidité, CO₂, pluie) | Règles climat | ❌ **Non exposés** | Météo en ligne (Open-Meteo) pour C1 à C4, capteurs locaux en option (§4 bis) |
| Fiabilité de la radio | Commandes fiables | ⚠️ Une lecture a échoué une fois (« impossible de communiquer ») juste après un mouvement ; la lecture suivante, 10 s plus tard, a réussi | Nouvelles tentatives avant de signaler une erreur (VLX-04) |
| Joindre le hub depuis Docker | Pas de changement réseau | ✅ Fluzh joint le hub depuis le réseau Docker habituel, avec l'adresse mémorisée à l'appairage | **Réserver l'adresse IP du hub dans la box** (bail fixe) |
| Stabilité de l'appairage HomeKit sur plusieurs jours | Fiabilité | À observer pendant V2 | Reconnexion automatique ; sinon option B |
| Programmes existants dans l'app Velux Active ou l'app Maison | Conflit avec les règles de Fluzh | ✅ Aucun : le hub n'est plus dans l'app Maison et il n'y a pas de compte Velux Active | — |
| Retour arrière | Pouvoir rendre le hub à l'app Maison | Possible : Fluzh retire son appairage (VLX-08), puis on ajoute le hub dans l'app Maison avec le code de l'étiquette | Aucune réinitialisation nécessaire |

Leçons de l'appairage (pour le [guide de déploiement](../deploiement-raspberry.md)) :

- **Réinitialiser HomeKit** : maintenir le **bouton rond ⚙** du hub jusqu'au clignotement rouge, relâcher, puis un appui bref pour confirmer. Ne pas utiliser le petit trou (clé de sécurité io-homecontrol). La réinitialisation efface le WiFi et l'appairage, garde les volets et les télécommandes, et **change l'identifiant HomeKit du hub**.
- Après une réinitialisation, l'app Maison redonne le WiFi au hub ; on retire ensuite le hub de l'app Maison avant d'appairer Fluzh.
- La commande `pair` de `aiohomekitctl` 4.0.1 écrit un fichier vide : l'appairage de Fluzh enregistre et relit les clés avant d'annoncer la réussite (VLX-08).

## 8. Découpage proposé

Prérequis : historique (0.2) et moteur de règles (0.4), déjà livrés. La météo (Open-Meteo : température maximale, ensoleillement, pluie, orage, grêle, neige) et le calendrier scolaire sont ajoutés dans cette étape ; les prévisions (étape 9) les réutiliseront.

| Étape | Contenu | Résultat |
|---|---|---|
| **V1 — Test de connexion** ✅ | Retirer le hub de l'app Maison ; appairer fluzh ; lister les volets ; lire positions, batterie, capteurs ; bouger **un** volet ; répondre aux questions du §7 | **Fait le 2026-12-09** : faisabilité confirmée, 7 volets sur 8 bougés et identifiés (le 8e déduit) |
| **V2 — Pilotage manuel** | Port `Cover`, adaptateur HomeKit, simulateur, section « Volets » de la page (tous les volets pour tout le monde) : [spec 007](../spec/007-volets-pilotage-manuel.md) | Pilotage manuel local et à distance |
| **V3 — Réglages puis mode conseil** ([spec 008](../spec/008-reglages.md), 0.9.0 ; [spec 009](../spec/009-volets-mode-conseil.md), 0.10.0) | Page **« Réglages »** (EX-11 : volets et alertes), position du soleil, météo (avec la source « capteur » prévue : EX-13), calendrier (week-ends, jours fériés, vacances zone B), profils et interrupteurs Programme et Climat, règles P1 à P3, C1 à C4, T1 à T4, journal des décisions | Décisions observées sans risque, réglages ajustés depuis Fluzh |
| **V4 — Mode actif** | Activation, réglages issus de V3 | Automatismes en service |

Chaque étape aura sa spec (`docs/spec/`) avec des critères d'acceptation numérotés, et ses tests, selon la méthode du projet.

## 9. Décisions

1. **Règles revues avec l'utilisateur le 2026-12-10** (§6) : deux familles, Programme (P1 à P3) et Climat (C1 à C4), activables séparément pour chaque volet (EX-12). Elles remplacent les règles R1 à R8 de la première version de l'étude.
2. **Pluie** : la pluie faible ne déclenche rien ; la **pluie moyenne ou forte ferme les volets** (C3) pour protéger les Velux, dont certains sont anciens ; réouverture 1 h après la fin.
3. **Chaleur** : **forte priorité** ; à partir de 24 °C par journée ensoleillée (toit en ardoise), Fluzh ferme même un volet ouvert à la main (C4). Une réouverture à la main pendant la protection est respectée 1 h.
4. **Horaires** : ouverture pas avant 7 h 30 (P1), fermeture 15 min après le coucher du soleil (P3).
5. **Profil « chambre »** : ouverture à midi les jours sans école (P2) ; au départ pour les chambres de Gaspar et de Selma, et attribuable à tout moment à n'importe quel volet (bureau, salle vidéo en chambre d'amis).
6. **Jours fériés** : comptent comme des jours sans école (2026-12-09).
7. **Gel** (C1) : s'applique à tous les volets, même avec le climat désactivé.
8. **Hiver** : pas d'autre règle que P1 et P3.
9. **Droits** : tout le monde pilote tous les volets (2026-12-09) et modifie les réglages (2026-12-10).
10. **Réglages** : tous les réglages d'usage (volets et alertes) se font depuis l'interface (EX-11).
11. **Capteurs** : pluie, ensoleillement et température pourront être ajoutés (EX-13, §4 bis) ; Fluzh est conçu pour les utiliser, aucun achat sans accord.
