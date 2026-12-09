# Étude — Pilotage des volets roulants Velux

| Statut | Date | Suite |
|---|---|---|
| Étude terminée — décisions marquées « à valider » ; exigences d'usage ajoutées le 2026-12-09 | 2026-12-09 | **Étape 8 de la [feuille de route](../spec/000-vision.md#feuille-de-route) (0.8.0)**, avancée avant les prévisions à la demande de l'utilisateur |

## 1. Objectif

Faire piloter les volets roulants Velux par fluzh :

- **automatiquement** : protéger de la chaleur l'été, capter le soleil l'hiver, fermer la nuit, protéger des intempéries ;
- **manuellement**, depuis la page de Fluzh, **à la maison comme à distance**, par **tous les membres de la famille, pour tous les volets** (décidé le 2026-12-09).

Deux familles de critères guident les automatismes :

- **le climat** : chaleur, soleil, gel, grêle, orage (§6, règles R1 à R5) ;
- **le confort et l'usage de chaque pièce** : qui y dort, quels jours, à quelle heure on veut être réveillé par la lumière (§6 bis).

## 2. Installation concernée

| Élément | Détail |
|---|---|
| Volets | **8 volets roulants Velux solaires** : chaque volet a un panneau et une batterie, donc un nombre de mouvements à économiser |
| Fenêtres | Fenêtres de toit, toutes orientées **sud-est**, **comme les panneaux photovoltaïques** |
| Hub | **VELUX ACTIVE with NETATMO** (modèle NXG01E / 3LG E01 EU) : WiFi, radio io-homecontrol 868 MHz, **HomeKit** (passerelle). Actuellement appairé à l'app Maison d'Apple |
| Code d'appairage HomeKit | Sur l'étiquette du hub. **Ne jamais le recopier dans le dépôt** |
| Noms des volets | Ceux donnés dans l'app Velux Active ou l'app Maison. Fluzh les lira sur le hub au test de connexion (V1) ; la correspondance avec les pièces sera faite à ce moment-là, dans la configuration du Pi |
| Chambres des enfants | **Deux chambres, un Velux à volet roulant chacune** : règle d'usage particulière (§6 bis) |

Conséquences :

- **Le soleil frappe les Velux du lever jusqu'au début d'après-midi** (façade sud-est). En été, la chaleur entre surtout le matin.
- **La production de l'onduleur Deye mesure directement l'ensoleillement des Velux**, puisque les panneaux ont la même orientation. Pas de capteur à ajouter.
- Volets solaires : **limiter les mouvements**, surtout en hiver.

## 3. Exigences

| ID | Exigence |
|---|---|
| EX-1 | Ouvrir, fermer ou régler la position de chaque volet depuis la page de Fluzh, à la maison et à distance |
| EX-2 | Automatismes décrits au §6, réglables sans modifier le code |
| EX-3 | **Ne jamais être indispensable** : si fluzh est arrêté, les volets restent pilotables par l'app Velux Active (y compris à distance, via le cloud Velux) et par les télécommandes |
| EX-4 | Respecter le pilotage manuel : un volet bougé à la main n'est pas contredit (§6, R7) |
| EX-5 | Économiser la batterie des volets solaires (quota de mouvements, §6) |
| EX-6 | Expliquer chaque décision : un journal indique ce qui a été fait, ou aurait été fait, et pourquoi |
| EX-7 | Sécurité : aucun pilotage possible sans authentification ; aucun port ouvert sur la box internet |
| EX-8 | **Usage par pièce** : chaque volet appartient à une pièce, et chaque pièce peut avoir son propre profil d'usage (§6 bis), réglable dans la configuration sans modifier le code |
| EX-9 | **Chambres des enfants** : les volets des deux chambres ne s'ouvrent **jamais automatiquement le week-end, les jours fériés ni pendant les vacances scolaires de la zone B**. Fluzh peut toujours les **fermer** (soir, chaleur, grêle), et on peut toujours les ouvrir à la main ou depuis Fluzh. Les jours d'école, règle normale |
| EX-10 | **Calendrier** : Fluzh connaît les week-ends, les jours fériés (calculés sur le Pi, Pâques et Pentecôte comprises) et les vacances scolaires de la zone B (calendrier officiel de l'Éducation nationale, gardé en cache sur le Pi). Si le calendrier est inconnu, il se comporte comme un jour sans école : pas d'ouverture automatique des chambres concernées |

## 4. Options d'intégration

| Option | Principe | Avantages | Inconvénients |
|---|---|---|---|
| **A. HomeKit local** ✅ **retenue** | fluzh devient le contrôleur HomeKit du hub (bibliothèque Python `aiohomekit`, utilisée par Home Assistant) | Gratuit, local, sans cloud. Donne aussi accès aux capteurs du hub (température, humidité, CO₂) | Le hub doit être **retiré de l'app Maison d'Apple** (un seul contrôleur HomeKit). Siri et l'app Maison ne pilotent plus les volets |
| B. Interface VELUX KLF 200 (repli) | Boîtier Velux officiel avec interface locale (`pyvlx`) | Officiel, stable ; l'app Maison est conservée | 150 à 200 € ; un boîtier de plus à associer aux moteurs |
| C. Cloud Velux / Netatmo ❌ | Interface en ligne du fabricant | Rien à installer | Non officielle, peut cesser de fonctionner ; dépend d'Internet |

**Décision proposée : option A**, acceptée par l'utilisateur : le pilotage manuel passe par fluzh. **Repli : option B** si le test de connexion (§8, V1) échoue. Une évolution possible : fluzh se présente lui-même comme un appareil HomeKit (`HAP-python`), pour rendre les volets à l'app Maison et à Siri.

## 5. Architecture cible

```
  iPhone (maison ou ailleurs) ── fluzh.fr (Cloudflare Access) ──► Fluzh (Raspberry Pi)
                                                 │
        ┌────────────────────────────────────────┼─────────────────────────┐
        │ Sources                                │ Décision                │ Action
        │ - production Deye (soleil réel)        │ moteur de règles        │ port « Volets » (Cover)
        │ - météo Open-Meteo (prévisions,        │ (§6) + quota            │  └ adaptateur HomeKit
        │   pluie, grêle, neige, température)    │ + journal des décisions │      (aiohomekit)
        │ - position du soleil (calcul local)    │                         │        │
        │ - capteurs du hub (T°, humidité, CO₂)  │                         │        ▼
        └────────────────────────────────────────┴─────────────────────────┘   Hub VELUX ACTIVE
                                                                                   │ io-homecontrol
  App Velux Active (secours, cloud) ─────────────────────────────────────────►  8 volets
```

- **Nouveau port** `Cover` (dans `ports/`) : lister les volets, lire leur position, demander une position (0-100 %), être prévenu des mouvements.
- **Adaptateur HomeKit** (dans `adapters/velux/`) : implémente `Cover`. Un **simulateur de volets** permet de développer et de tester sans matériel, comme le simulateur TIC.
- **Position du soleil** : calculée localement (azimut et hauteur), à partir des coordonnées de la maison.
- **Moteur de règles** : celui de l'étape 3 de la feuille de route, réutilisé.
- **Page web** : une section « Volets » (boutons, position, automatisme actif ou en pause, dernière décision et sa raison).
- **Accès à distance** : par fluzh.fr, avec l'identité vérifiée par l'application ([spec 005](../spec/005-acces-familial.md), à faire **avant** de permettre le pilotage à distance). Droits : toute personne autorisée à entrer dans Fluzh pilote tous les volets (décidé le 2026-12-09).

## 6. Règles d'automatisme

Les règles sont évaluées par ordre de **priorité** : la première qui s'applique décide.

| Priorité | # | Situation | Action |
|---|---|---|---|
| 1 — Sécurité | R5 | **Neige, ou gel après précipitations** | **Aucun mouvement** jusqu'au dégel : un volet pris dans la glace peut abîmer son moteur |
| 2 — Protection | R4 | **Grêle ou orage prévus** | Fermer, ou rester fermé ; rouvrir après l'épisode |
| 3 — Respect de l'utilisateur | R7 | Volet bougé à la main (fluzh, app Velux, télécommande) | Ce volet n'est plus automatisé jusqu'à la prochaine échéance (soir ou matin) |
| 4 — Confort d'été | R3 | **Grosse chaleur prévue** | Ne pas ouvrir le matin (ou fermer) tant que le soleil frappe la façade ; ouvrir quand elle passe à l'ombre (début d'après-midi) |
| 5 — Rythme | R1 | **Soir** : coucher du soleil + décalage | **Fermer** (isolation, intimité) |
| 5 — Rythme | R2 | **Matin** : lever du soleil, pas avant l'heure minimale | **Ouvrir** |
| — | R6 | Pluie ordinaire | **À valider** : proposition = ne rien faire (le vitrage ne craint pas la pluie, et chaque mouvement use la batterie) |

**Ajout du 2026-12-09** : la règle R8 (§6 bis) se place en priorité 4 bis, entre le confort d'été (R3) et le rythme (R1, R2). Elle ne bloque que l'**ouverture** ; elle ne contredit jamais une fermeture de protection.

**Quota de batterie** : au plus N mouvements par volet et par jour. R1 et R2 sont toujours prioritaires sur le quota ; les mouvements de confort (R3) sautent en premier.

### Paramètres (valeurs proposées, à valider)

| Paramètre | Valeur proposée |
|---|---|
| Heure minimale d'ouverture le matin | 7 h 30 |
| Décalage de fermeture après le coucher du soleil | + 15 min |
| Seuil de « grosse chaleur » (température maximale prévue du jour) | 28 °C |
| Façade au soleil | azimut du soleil entre 45° et 225°, hauteur > 5° ; confirmé par la production Deye |
| Grêle ou orage | codes météo d'orage (avec ou sans grêle) prévus dans les 3 h |
| Gel | température ≤ 1 °C avec précipitations dans les 12 h précédentes, ou neige au sol |
| Quota de mouvements par volet | 6 par jour d'avril à septembre, 4 par jour d'octobre à mars |

## 6 bis. Confort et usage des pièces

| # | Pièces concernées | Situation | Action |
|---|---|---|---|
| R8 | Chambres de Gaspar et de Selma (profil « grasse matinée ») | **Samedi, dimanche, jour férié, ou jour de vacances scolaires de la zone B** | **Pas d'ouverture automatique** de la journée. Les fermetures (R1 soir, R3 chaleur, R4 grêle) restent permises. Le volet n'est rouvert qu'à la main, depuis Fluzh ou par la règle normale le prochain jour d'école |
| — | Autres pièces | Tous les jours | Règles du §6, sans profil particulier |

Les profils sont décrits dans la configuration du Pi, par exemple :

```yaml
velux:
  profils:
    grasse_matinee:
      pas_d_ouverture_auto: [week-end, jours_feries, vacances_zone_b]
  volets:
    "<nom du volet, chambre de Gaspar>": { piece: chambre_gaspar, profil: grasse_matinee }
    "<nom du volet, chambre de Selma>":  { piece: chambre_selma,  profil: grasse_matinee }
```

Les noms des volets et les prénoms restent dans la configuration du Pi, pas dans le dépôt.

**Source du calendrier** : jeu de données « Calendrier scolaire » de data.education.gouv.fr (zone B), relu une fois par semaine et gardé en cache sur le Pi, pour fonctionner même sans Internet pendant plusieurs mois. Les vacances commencent le samedi après la fin des cours et s'achèvent le jour de la reprise (au matin, la règle normale s'applique).

### Mise en service

1. **Mode conseil** (1 à 2 semaines) : fluzh **écrit** dans le journal ce qu'il aurait fait, sans bouger les volets. On ajuste les paramètres.
2. **Mode actif** : fluzh agit. Le mode conseil reste disponible à tout moment.

## 7. Risques et points à vérifier lors du test de connexion

| Point | Pourquoi c'est important | Si le résultat est mauvais |
|---|---|---|
| Les 8 volets sont-ils visibles individuellement en HomeKit ? | Pilotage par pièce | Pilotage par groupe ; sinon option B |
| La position réelle est-elle remontée, et les mouvements manuels signalés en direct ? | Règle R7, affichage | Relecture périodique des positions |
| Le niveau de batterie des volets est-il disponible ? | Quota adapté à la batterie | Quota fixe (§6) |
| Stabilité de l'appairage HomeKit sur plusieurs jours | Fiabilité | Reconnexion automatique ; sinon option B |
| **Programmes existants dans l'app Velux Active ou l'app Maison** | Conflit avec les règles de Fluzh | **Les désactiver** avant le mode actif |
| Retour arrière | Pouvoir rendre le hub à l'app Maison | Retirer l'appairage fluzh, puis réappairer dans l'app Maison avec le code de l'étiquette |

## 8. Découpage proposé

Prérequis : historique (0.2) et moteur de règles (0.4), déjà livrés. La météo (Open-Meteo : température maximale, orage, grêle, neige) et le calendrier scolaire sont ajoutés dans cette étape ; les prévisions (étape 9) les réutiliseront.

| Étape | Contenu | Résultat |
|---|---|---|
| **V1 — Test de connexion** | Retirer le hub de l'app Maison ; appairer fluzh ; lister les volets ; lire positions, batterie, capteurs ; bouger **un** volet ; répondre aux questions du §7 | Faisabilité confirmée (ou bascule vers l'option B) |
| **V2 — Pilotage manuel** | Port `Cover`, adaptateur HomeKit, simulateur, section « Volets » de la page (tous les volets pour tout le monde) | Pilotage manuel local et à distance |
| **V3 — Mode conseil** | Position du soleil, météo, calendrier (week-ends, vacances zone B), profils de pièce, règles R1 à R8, quota, journal des décisions | Décisions observées sans risque |
| **V4 — Mode actif** | Activation, réglages issus de V3 | Automatismes en service |

Chaque étape aura sa spec (`docs/spec/`) avec des critères d'acceptation numérotés, et ses tests, selon la méthode du projet.

## 9. Décisions en attente

1. **Pluie ordinaire** (R6) : ne rien faire (proposé), ou fermer.
2. **Valeurs des paramètres** du §6.
3. Règles particulières par pièce : **décidé le 2026-12-09** pour les chambres de Gaspar et de Selma (R8, EX-9). Autres pièces : aucune pour l'instant.
4. **Jours fériés** : **décidé le 2026-12-09**, ils comptent comme un week-end pour R8.
5. **Droits de pilotage** : **décidé le 2026-12-09**, tout le monde pilote tous les volets.
