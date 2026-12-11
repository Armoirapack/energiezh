# 011 — Pluie dans l'heure (prévision immédiate Météo-France)

| Statut | Mise à jour | Version cible |
|---|---|---|
| Acceptée, en cours (étapes 0 et 1 réalisées, étape 2 codée) | 2026-12-11 | 0.14.0 |

Complète la règle de pluie C3 du [mode conseil des volets](009-volets-mode-conseil.md) après le [mode actif volet par volet](012-volets-mode-actif.md) (0.13.0). Prérequis : [spec 009](009-volets-mode-conseil.md) (coordonnées de la maison, météo Open-Meteo, règle C3), [spec 008](008-reglages.md) (réglages).

La prévision de la consommation, d'abord annoncée sous le numéro 011, devient la spec 013 (0.15.0).

## Historique

- 2026-12-11 : spec acceptée ; étape 1 codée avec un faux fournisseur ; mise en pause le temps du [mode actif volet par volet](012-volets-mode-actif.md) (0.13.0) ; version cible repoussée de 0.13.0 à 0.14.0.
- 2026-12-11 (après-midi) : reprise. Étape 0 faite avec l'utilisateur : compte sur le portail des API de Météo-France, clé d'accès créée et rangée sur le Pi, essais depuis le Pi. Les points inconnus sont levés (ci-dessous) : plus de GRIB2 à décoder, donc ni bibliothèque ni ADR. Étape 2 codée.

## Objectif

Savoir, **à 5 minutes près**, s'il va pleuvoir à la maison dans l'heure qui vient, comme la « pluie dans l'heure » de l'appli Météo-France, pour :

1. fermer un volet **juste avant** une averse, et non sur une prévision au quart d'heure qui rate souvent les averses courtes ;
2. ne pas fermer pour rien quand la prévision au quart d'heure annonce une pluie que le radar ne voit pas venir ;
3. montrer la pluie qui arrive sur la page d'accueil.

## Source : PIAF de Météo-France

Météo-France publie, sous **Licence Ouverte d'Etalab** et sans redevance, la prévision **PIAF** (« Prévision Immédiate Agrégée Fusionnée »), celle qui alimente la pluie dans l'heure :

- **lame d'eau** : les précipitations tombées au sol en 5 minutes, en millimètres (`RR5MN` dans la fiche technique) ;
- **France métropolitaine**, grille de 0,01° (environ 1 km), grille `FRANXL1S100` ;
- **de 5 à 195 minutes** par pas de 5 minutes, une nouvelle prévision toutes les 5 minutes, disponible environ 10 minutes après son heure ;
- **fusion du radar et du modèle AROME-PI** : le radar extrapolé l'emporte pour les premières dizaines de minutes, le modèle ensuite (bascule entre 45 minutes et 1 h 30) ;
- **par le portail des API de Météo-France** (portail-api.meteofrance.fr), avec un **compte gratuit** et une clé d'accès.

### Ce qu'ont montré les essais (étape 0, 2026-12-11)

- **API** : « API Modèle AROME Prévision Immédiate Agrégée Fusionnée (PIAF) », service WCS 2.0.1, adresse `https://api.meteofrance.fr/pro/piaf/1.0/wcs/MF-NWP-HIGHRES-PIAF-001-FRANCE-WCS/`. Opération `GetCoverage`, prévision `TOTAL_PRECIPITATION_RATE__GROUND_OR_WATER_SURFACE___<heure de la prévision>_PT5M` (cumul sur 5 minutes ; existent aussi 15 min, 30 min, 1 h et 3 h).
- **Clé** : une « API Key » valable **3 ans** (choisie sur le portail), envoyée dans l'en-tête HTTP `apikey`. Limite de l'abonnement : **50 requêtes par minute**.
- **Un point à la fois, un pas à la fois** : on peut demander **un seul point de grille** (`subset=lat(…)`, `subset=long(…)`), mais l'heure doit toujours être fixée (`subset=time(…)`) : **une requête par pas de 5 minutes**, d'environ 0,2 seconde chacune.
- **Réponse en texte** : pour un point, Météo-France répond en XML (GML) avec la valeur écrite en clair, quel que soit le format demandé. **Aucun GRIB2 à décoder.**
- **Unité** : kg/m² sur 5 minutes, c'est-à-dire des millimètres en 5 minutes ; la valeur à l'heure *T* est la pluie tombée de *T* − 5 min à *T*.
- **Délai** : une prévision paraît environ **10 minutes** après son heure ; plus tôt, l'API répond « 404 ». Échéances de +5 à +195 minutes.

### Pluie sur 5 minutes et seuil de la règle C3

La lame d'eau est en millimètres **en 5 minutes** : multipliée par 12, elle donne des **mm/h**, l'unité du seuil de la règle C3 (« pluie moyenne ou forte », 2,5 mm/h par défaut, réglable). Les mots affichés suivent ceux de Météo-France :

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
| PLU-01 | **Clé d'accès** : la clé du portail Météo-France est un **secret**, rangée par l'utilisateur sur le Pi dans le fichier `meteofrance.key` du dossier des données (à côté de la base, droits 600 ; autre emplacement possible par `meteofrance.key_file` dans fluzh.yaml), jamais dans le dépôt ni les journaux, et envoyée seulement dans l'en-tête `apikey`. Sans ce fichier, la pluie dans l'heure est désactivée avec un message clair, et tout le reste fonctionne comme avant (Open-Meteo). Clé refusée (HTTP 401 ou 403) : message « clé Météo-France refusée ou expirée ». |
| PLU-02 | **Lecture** : la dernière prévision PIAF est lue toutes les 5 minutes, au point de grille le plus proche de la maison. Fluzh demande la prévision parue 10 minutes plus tôt, puis recule de 5 minutes en 5 minutes (3 essais) si elle n'est pas encore publiée ; il lit ensuite les pas de +5 à +85 minutes, de quoi couvrir l'heure qui vient même avec une prévision de 20 minutes. Au plus 19 requêtes par lecture, soit moins de 4 par minute en moyenne, sous la limite de 50 par minute du compte ; en cas d'erreur, attente croissante entre les lectures, jusqu'à 30 minutes. |
| PLU-03 | **Interprétation** : lame d'eau sur 5 minutes convertie en mm/h (× 12) ; la valeur de l'heure *T* est rattachée aux 5 minutes qui précèdent *T*. Réponse illisible, valeur négative ou non numérique : prévision rejetée (repli PLU-04). Vérifié sur une vraie réponse enregistrée dans les tests (point public de Biarritz, sans clé ni coordonnées de la maison). |
| PLU-04 | **Fraîcheur** : une prévision PIAF vaut pendant 20 minutes après son heure. Au-delà, ou si Météo-France ne répond pas, Fluzh revient à Open-Meteo pour la pluie, le signale à l'accueil et le note une fois dans le journal des volets. Pas d'alerte sur le téléphone (Open-Meteo prend le relais) ; l'alerte « météo indisponible » existante reste inchangée. |
| PLU-05 | **Règle C3** : avec une prévision PIAF à jour, fermeture dès qu'une pluie au moins modérée (seuil C3) est prévue dans les 60 minutes ; la raison cite l'heure à 5 minutes près et la source. Réouverture inchangée (1 h après la fin de la pluie, réglable). Scénarios ajoutés aux tests : averse de 10 minutes que le quart d'heure ne voit pas, pluie annoncée par Open-Meteo mais pas par le radar, PIAF périmée. |
| PLU-06 | **Accueil** : ligne « pluie dans l'heure » et frise de 12 cases (+5 à +60 minutes), couleurs et mots du tableau ci-dessus, heure de la prévision, mention « Source : Météo-France ». API `GET /api/rain/nowcast`. |
| PLU-07 | **Données gardées** : la dernière prévision dans la base (pour un redémarrage sans attendre), rien d'autre. |
| PLU-08 | **Données envoyées** : à Météo-France, la clé (en-tête `apikey`) et le point demandé (coordonnées arrondies à 0,01°, la résolution de la grille) avec l'heure de la prévision ; rien d'autre. |
| PLU-09 | **Dépendances** : aucune nouvelle bibliothèque. La réponse pour un point est du texte (XML), lu avec la bibliothèque standard de Python ; les requêtes passent par `urllib`, comme Open-Meteo. |
| PLU-10 | **Expiration de la clé** : Fluzh lit la date d'expiration inscrite dans la clé et la note dans le journal au démarrage. À partir de 30 jours avant, la ligne « pluie dans l'heure » de l'accueil rappelle de la renouveler (« Clé Météo-France à renouveler avant le … »). |

## Découpage

- **Étape 0 — exploration (avec l'utilisateur)** (réalisée le 2026-12-11) : compte Météo-France, abonnement à l'API PIAF, clé rangée sur le Pi, essais depuis le Pi sans afficher la clé ; une vraie réponse, sans clé ni donnée personnelle, gardée pour les tests.
- **Étape 1 — sans attendre l'étape 0** (réalisée le 2026-12-11) : type « pluie dans l'heure » dans le domaine, port, service de lecture avec fraîcheur et repli sur Open-Meteo, règle C3, ligne de l'accueil, API ; testés avec un faux fournisseur.
- **Étape 2 — après l'étape 0** (codée le 2026-12-11) : adaptateur Météo-France (requêtes, clé, lecture de la réponse), expiration de la clé, guide de déploiement.

## Hors périmètre

- La carte radar animée.
- La prévision au-delà d'une heure (le modèle y reprend le dessus, et Open-Meteo suffit).
- La pluie dans l'heure hors de France métropolitaine.

## Références

- Fiche technique PIAF, Météo-France (data.gouv.fr, « description technique modèle PIAF », 2025).
- Météo-France, « Modèles et données de prévision » (wiki Open Data Météo-France) : conditions d'accès, Licence Ouverte, source à citer « Météo-France ».
- API « Modèle AROME Prévision Immédiate Agrégée Fusionnée » sur data.gouv.fr.
