# 011 — Pluie dans l'heure (prévision immédiate Météo-France)

| Statut | Mise à jour | Version cible |
|---|---|---|
| Acceptée, **en pause** (étape 1 réalisée) | 2026-12-11 | 0.14.0 |

Complète la règle de pluie C3 du [mode conseil des volets](009-volets-mode-conseil.md) après le [mode actif volet par volet](012-volets-mode-actif.md) (0.13.0). Prérequis : [spec 009](009-volets-mode-conseil.md) (coordonnées de la maison, météo Open-Meteo, règle C3), [spec 008](008-reglages.md) (réglages).

La prévision de la consommation, d'abord annoncée sous le numéro 011, devient la spec 013 (0.15.0).

## Point d'arrêt (pause du 2026-12-11)

Mise en pause à la demande de l'utilisateur : le **mode actif volet par volet** ([spec 012](012-volets-mode-actif.md), 0.13.0) passe d'abord. Où en est le travail :

- **Étape 1 réalisée** sur la branche Git `pluie-dans-l-heure` (non fusionnée, non poussée) : domaine `RainNowcast`, port `RainNowcastProvider`, service `core/nowcast.py` (lecture toutes les 5 minutes, attente croissante, validité 20 minutes, cache `pluie`), règle C3 (`_nowcast_rain` dans `core/rules.py`), note de repli dans le journal, API `GET /api/rain/nowcast`, ligne et frise sur l'accueil (`static/rain.js`), tests PLU-01, 02, 04 à 08 avec un faux fournisseur.
- **À la reprise** : remettre la branche à jour sur `main` (le mode actif touche aussi `core/advisor.py`), puis l'étape 0 (compte Météo-France de l'utilisateur, abonnement à l'API PIAF, clé rangée sur le Pi, essai sans afficher la clé), puis l'étape 2 (adaptateur, décodage du GRIB2, PLU-03 et PLU-09).
- Ce qu'on sait déjà de PIAF : paramètre `RR5MN` (mm en 5 minutes), niveau `SOL`, grille `FRANXL1S100` (0,01°), échéances 5 à 195 minutes, une prévision toutes les 5 minutes disponible 10 minutes après, GRIB2, Licence Ouverte, source « Météo-France », 100 requêtes par minute.
- Version cible repoussée de 0.13.0 à 0.14.0.

## Objectif

Savoir, **à 5 minutes près**, s'il va pleuvoir à la maison dans l'heure qui vient, comme la « pluie dans l'heure » de l'appli Météo-France, pour :

1. fermer un volet **juste avant** une averse, et non sur une prévision au quart d'heure qui rate souvent les averses courtes ;
2. ne pas fermer pour rien quand la prévision au quart d'heure annonce une pluie que le radar ne voit pas venir ;
3. montrer la pluie qui arrive sur la page d'accueil.

## Source : PIAF de Météo-France

Météo-France publie, sous **Licence Ouverte d'Etalab** et sans redevance, la prévision **PIAF** (« Prévision Immédiate Agrégée Fusionnée »), celle qui alimente la pluie dans l'heure :

- **lame d'eau** : les précipitations tombées au sol en 5 minutes, en millimètres (paramètre `RR5MN`, niveau `SOL`) ;
- **France métropolitaine**, grille de 0,01° (environ 1 km), grille `FRANXL1S100` ;
- **de 5 à 195 minutes** par pas de 5 minutes, une nouvelle prévision toutes les 5 minutes, disponible environ 10 minutes après son heure ;
- **fusion du radar et du modèle AROME-PI** : le radar extrapolé l'emporte pour les premières dizaines de minutes, le modèle ensuite (bascule entre 45 minutes et 1 h 30) ;
- **format GRIB2**, par le portail des API de Météo-France (portail-api.meteofrance.fr), **avec un compte gratuit** et une clé d'accès, 100 requêtes par minute au plus.

Points encore inconnus, à lever avec un vrai compte (étape 0 ci-dessous) :

- l'adresse exacte de l'API et ses paramètres ;
- s'il est possible de demander une petite zone autour de la maison, comme le permettent les autres API de modèles de Météo-France, ou s'il faut la carte de toute la France ;
- la forme de la clé : une clé simple, valable longtemps, ou un jeton à renouveler chaque heure ;
- la façon dont le GRIB2 est compressé, qui décide si Fluzh peut le lire lui-même ou s'il lui faut une bibliothèque externe.

### Pluie sur 5 minutes et seuil de la règle C3

`RR5MN` donne des millimètres **en 5 minutes** : multiplié par 12, il donne des **mm/h**, l'unité du seuil de la règle C3 (« pluie moyenne ou forte », 2,5 mm/h par défaut, réglable). Les mots affichés suivent ceux de Météo-France :

| mm/h | Affiché |
|---|---|
| moins de 0,1 | sec |
| de 0,1 à moins de 2,5 | pluie faible |
| de 2,5 à moins de 7,5 | pluie modérée |
| 7,5 et plus | pluie forte |

Le seuil « pluie modérée » suit le réglage de la règle C3.

## Parcours

1. Sur la page d'accueil, au-dessus des volets, une ligne : « Pas de pluie dans l'heure », ou « Pluie modérée à 14 h 25 (radar Météo-France) », avec une petite frise de 12 cases de 5 minutes, colorées selon l'intensité.
2. Quand la règle C3 ferme un volet à cause d'une averse vue par le radar, le journal des volets le dit : « pluie modérée prévue à 14 h 25 (radar Météo-France) ».
3. Si Météo-France ne répond plus, la ligne de l'accueil le signale et Fluzh revient à la prévision Open-Meteo, comme aujourd'hui.

## Ordre des sources pour la pluie

Pour la pluie de l'heure qui vient, la règle C3 prend la première source disponible :

1. **un capteur de pluie local** à jour (CSL-05, aucun aujourd'hui) ;
2. **PIAF**, si la dernière prévision reçue a moins de 20 minutes ;
3. **Open-Meteo** au quart d'heure (comportement actuel, CSL-04).

Au-delà de l'heure qui vient, et pour l'orage et la neige (C2, codes météo), Open-Meteo reste la seule source.

## Critères d'acceptation (PLU)

| ID | Critère |
|---|---|
| PLU-01 | **Clé d'accès** : la clé (ou les identifiants) du portail Météo-France est un **secret**, saisi par l'utilisateur sur le Pi, jamais dans le dépôt, la conversation ni les journaux. Sans clé, la pluie dans l'heure est désactivée avec un message clair, et tout le reste fonctionne comme avant (Open-Meteo). |
| PLU-02 | **Lecture** : la dernière prévision PIAF est lue toutes les 5 minutes pour la maison (point de grille le plus proche des coordonnées, et la plus petite zone autour que l'API permet). Pas plus d'une requête par minute en moyenne, y compris en cas d'erreur (attente croissante entre les essais, jusqu'à 30 minutes). |
| PLU-03 | **Interprétation** : lame d'eau sur 5 minutes convertie en mm/h (× 12), de +5 à +60 minutes ; la pluie de chaque créneau est rattachée à ses 5 minutes. Vérifié sur un fichier réel enregistré dans les tests. |
| PLU-04 | **Fraîcheur** : une prévision PIAF vaut pendant 20 minutes après son heure. Au-delà, ou si Météo-France ne répond pas, Fluzh revient à Open-Meteo pour la pluie, le signale à l'accueil et le note une fois dans le journal des volets. Pas d'alerte sur le téléphone (Open-Meteo prend le relais) ; l'alerte « météo indisponible » existante reste inchangée. |
| PLU-05 | **Règle C3** : avec une prévision PIAF à jour, fermeture dès qu'une pluie au moins modérée (seuil C3) est prévue dans les 60 minutes ; la raison cite l'heure à 5 minutes près et la source. Réouverture inchangée (1 h après la fin de la pluie, réglable). Scénarios ajoutés aux tests : averse de 10 minutes que le quart d'heure ne voit pas, pluie annoncée par Open-Meteo mais pas par le radar, PIAF périmée. |
| PLU-06 | **Accueil** : ligne « pluie dans l'heure » et frise de 12 cases (+5 à +60 minutes), couleurs et mots du tableau ci-dessus, heure de la prévision, mention « Source : Météo-France ». API `GET /api/rain/nowcast`. |
| PLU-07 | **Données gardées** : la dernière prévision dans la base (pour un redémarrage sans attendre), rien d'autre. |
| PLU-08 | **Données envoyées** : à Météo-France, la clé et la zone demandée (coordonnées arrondies à 0,01°, la résolution de la grille) ; rien d'autre. |
| PLU-09 | **Dépendances** : si le GRIB2 reçu peut être lu par un petit décodeur écrit dans Fluzh, pas de nouvelle bibliothèque ; sinon, le choix d'une bibliothèque (et son poids dans l'image du Pi) fait l'objet d'un ADR soumis à validation. |

## Découpage

- **Étape 0 — exploration (avec l'utilisateur)** : création du compte Météo-France par l'utilisateur, abonnement à l'API PIAF, clé rangée sur le Pi ; une requête d'essai lancée depuis le Pi, sans afficher la clé, pour lever les points inconnus. Un fichier GRIB2 réel, sans clé ni donnée personnelle, est gardé pour les tests. La spec est complétée avant le code de l'adaptateur.
- **Étape 1 — sans attendre l'étape 0** (réalisée le 2026-12-11) : type « pluie dans l'heure » dans le domaine, port, service de lecture avec fraîcheur et repli sur Open-Meteo, règle C3, ligne de l'accueil, API ; testés avec un faux fournisseur.
- **Étape 2 — après l'étape 0** : adaptateur Météo-France (requête, clé, décodage du GRIB2), guide de déploiement.

## Hors périmètre

- La carte radar animée.
- La prévision au-delà d'une heure (le modèle y reprend le dessus, et Open-Meteo suffit).
- La pluie dans l'heure hors de France métropolitaine.

## Références

- Fiche technique PIAF, Météo-France (data.gouv.fr, « description technique modèle PIAF », 2025).
- Météo-France, « Modèles et données de prévision » (wiki Open Data Météo-France) : conditions d'accès, Licence Ouverte, source à citer « Météo-France ».
- API « Modèle AROME Prévision Immédiate Agrégée Fusionnée » sur data.gouv.fr.
