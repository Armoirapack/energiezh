# 010 — Prévision de la production solaire et bilans en euros

| Statut | Mise à jour | Version cible |
|---|---|---|
| Acceptée, en cours de réalisation | 2026-12-10 | 0.12.0 |

Première partie de l'étape 9 de la [feuille de route](000-vision.md#feuille-de-route), étapes E1 et E2 de l'[étude des prévisions](../etudes/previsions-et-simulations.md#10-découpage-proposé). Prérequis : [spec 002](002-historique.md) (historique), [spec 008](008-reglages.md) (réglages), [spec 009](009-volets-mode-conseil.md) (coordonnées de la maison, météo Open-Meteo).

La suite, la **prévision de la consommation et les conseils** (étapes E3 et E4), fera l'objet de la spec 011 (0.13.0). Elle demande la mesure de l'injection (Linky « producteur », demandé à Enedis) et 3 à 4 semaines d'historique propre.

## Objectif

1. **Prévoir la production des panneaux**, heure par heure, du jour même à J+3, et le montrer dans une page « Prévisions ».
2. **Vérifier chaque jour la prévision** : la prévision faite la veille, à côté de la production réelle, avec l'écart. Fluzh se corrige lui-même d'après cet écart.
3. **Exprimer les bilans en euros** : ce que les panneaux ont fait économiser, ce que l'électricité achetée a coûté.

## Parcours

1. Dans l'en-tête, un lien « Prévisions » ouvre la page.
2. En haut, les 4 jours à venir : production prévue en kWh, valeur en euros, et le meilleur créneau de chaque jour (par exemple « jeudi : 6,2 kWh, surtout de 11 h à 15 h »).
3. Une courbe heure par heure pour le jour choisi.
4. En bas, « Hier : prévu 3,1 kWh, produit 2,8 kWh (−10 %) », avec les deux courbes superposées, et l'écart moyen des 30 derniers jours.
5. Dans la page « Historique », un bouton **kWh / €** fait passer tous les bilans et graphiques (jour, mois, année) des kilowattheures aux euros, et inversement, d'un seul geste. Le choix est retenu sur l'appareil.

## Prévision de la production

```
  Open-Meteo (rayonnement sur le plan des panneaux, température, chaque heure)
            │
            ▼
  modèle physique simple ──► correction apprise (production réelle des 30 derniers jours)
            │                                   ▲
            ▼                                   │
  prévision J à J+3 ──► base (prévision de la veille gardée) ──► comparaison avec le Deye
```

- **Météo** : Open-Meteo donne directement le **rayonnement reçu par un plan incliné et orienté** (`global_tilted_irradiance`), heure par heure sur 4 jours, avec la température. Même service et mêmes coordonnées arrondies que la spec 009 ; une requête par heure.
- **Modèle** : puissance = puissance crête × rayonnement / 1 000 W/m² × rendement global (95 % au départ, pour retrouver le pic d'environ 1 900 W constaté par grand soleil d'été) × correction de température (−0,4 % par degré de cellule au-dessus de 25 °C ; cellule = air + 0,025 °C par W/m²), plafonnée à la puissance de l'onduleur (2 000 W).
- **Correction apprise** : pour chaque heure de la journée, le rapport entre production réelle et prévue sur les 30 derniers jours (heures où la prévision dépasse 50 W). Ombre d'un arbre sur une partie des panneaux le matin en été (constatée), saleté, vieillissement : tout passe dans ce rapport, qui suit les saisons puisqu'il porte sur les 30 derniers jours. Borné entre 0,3 et 1,5 ; 1 tant qu'il y a moins de 7 jours de données.
- **Neige ou panne** : production nulle pendant 2 heures alors que plus de 500 W étaient prévus, en journée : note dans la page (« panneaux couverts ou onduleur arrêté ? ») ; ces heures n'entrent pas dans la correction.

## Euros

- **Tarifs successifs** : la famille peut changer de fournisseur ou d'offre pour un meilleur prix, et les taxes évoluent. Chaque tarif est une ligne de la page « Réglages » (spec 008) : **date de début**, **prix du kWh TTC**, et un libellé libre (fournisseur, offre). Un tarif vaut jusqu'à la date de début du suivant. Chaque kWh est compté au prix du jour où il a été acheté ou produit : les bilans passés gardent toujours le prix de leur époque. Seul le prix du kWh compte : l'abonnement est payé de toute façon.
- **Coût de l'électricité achetée** = soutirage × prix.
- **Économie grâce aux panneaux** = électricité produite **et consommée sur place** × prix.
- **Tant que l'injection n'est pas mesurée** (Linky pas encore « producteur ») : quand la maison soutire, elle n'injecte pas, donc toute la production de ce moment est consommée sur place. L'incertitude ne porte que sur les moments sans soutirage. Fluzh affiche alors une fourchette, par exemple « entre 0,38 € et 0,45 € », et l'indique clairement.

## Critères d'acceptation

### Prévision de la production (PRD)

| ID | Critère |
|---|---|
| PRD-01 | **Réglages des panneaux** dans la page « Réglages » : puissance crête (kWc), inclinaison (°), orientation (azimut, °), puissance maximale de l'onduleur (W). Contrôlés comme les autres réglages (spec 008). Valeurs de départ : 2 kWc (4 panneaux de 500 Wc), 45° (panneaux posés au sol), orientation 136° (sud-est, alignés sur la maison), 2 000 W. |
| PRD-02 | **Météo** : rayonnement sur le plan des panneaux et température, heure par heure, de J à J+3, relus toutes les heures auprès d'Open-Meteo, coordonnées arrondies à 0,01°. Gardés dans la base pour fonctionner sans Internet. |
| PRD-03 | **Modèle** : formule ci-dessus, testée sur des cas calculés à la main (plein soleil, ciel couvert, nuit, chaleur, plafond de l'onduleur). Un grand soleil de printemps (environ 1 050 W/m² sur les panneaux, air à 15 °C) donne environ 1 900 W, le pic constaté. |
| PRD-04 | **Correction apprise** par heure de la journée sur 30 jours glissants, bornée, neutre avec moins de 7 jours de données ; les heures suspectes (PRD-07) sont écartées. |
| PRD-05 | **Prévision gardée** : chaque soir à 20 h, la prévision du lendemain est enregistrée telle quelle (table `production_forecasts`, gardée 2 ans) ; c'est elle qui sert à la comparaison. |
| PRD-06 | **Comparaison** : pour chaque jour passé, production prévue la veille et production réelle (kWh), écart en %, courbes heure par heure ; écart moyen absolu sur 30 jours. |
| PRD-07 | **Neige ou panne** : production nulle 2 heures de suite malgré plus de 500 W prévus, entre 10 h et 16 h : note affichée, heures écartées de la correction. |
| PRD-08 | **Page « Prévisions »** (`/previsions`) : 4 jours (kWh, euros, meilleur créneau de 3 heures), courbe du jour choisi, comparaison d'hier et des 30 derniers jours. API `GET /api/forecast/production` et `GET /api/forecast/comparison?date=`. Authentification exigée. |
| PRD-09 | **Sans coordonnées** (section `location` absente) : prévisions désactivées avec un message clair ; le reste de Fluzh fonctionne. |

### Euros (EUR)

| ID | Critère |
|---|---|
| EUR-01 | **Tarifs datés** : une liste de tarifs (date de début, prix du kWh TTC, libellé facultatif), à laquelle on ajoute une ligne à chaque changement de fournisseur, d'offre ou de taxes ; on peut corriger ou retirer une ligne. Modifiable dans la page « Réglages », chaque changement journalisé (spec 008). Deux tarifs ne peuvent pas commencer le même jour. Sans tarif, aucun montant n'est affiché ; avant le premier tarif, les jours sont sans montant. |
| EUR-02 | **Prix d'une période** : chaque kWh est compté au prix en vigueur le jour où il a été consommé ; un bilan à cheval sur un changement de prix est juste. |
| EUR-03 | **Bilans** : coût de l'électricité achetée et économie grâce aux panneaux pour chaque jour, mois et année de la page « Historique », et dans l'API `/api/stats`. |
| EUR-04 | **Sans mesure de l'injection** : économie donnée en fourchette (production pendant les moments de soutirage, au minimum ; toute la production, au maximum), signalée comme estimation. Dès que l'injection est mesurée, le calcul exact remplace la fourchette, sans rien changer d'autre. |
| EUR-05 | Montants arrondis au centime, en euros, au format français (« 1,25 € »). |
| EUR-06 | **Bascule kWh / €** dans la page « Historique » : un seul bouton change l'unité de tous les bilans et graphiques ; le choix est retenu sur l'appareil. Les jours sans tarif restent affichés en kWh, avec une mention. |
| EUR-07 | Les tarifs, libellés et prix restent dans la base du Pi (et sa sauvegarde), jamais dans le dépôt. |

## Lien avec les volets (spec 009)

Les panneaux sont **au sol**, alignés sur la maison (136°, comme le pan des Velux). Certains matins d'été, un arbre fait de l'ombre à **une partie des panneaux seulement**, alors que la façade des Velux est au soleil. Le micro-onduleur Deye a **une entrée par panneau** et Fluzh lit déjà la tension et le courant de chacune : il connaît donc la production de chaque panneau.

La règle de chaleur (CSL-16) se fiera au **panneau le plus ensoleillé**, multiplié par 4, au lieu de la production totale : un panneau à l'ombre ne fait plus croire à un ciel couvert. Le seuil reste réglable (1 200 W pour les 4 panneaux, soit 300 W pour un panneau).

La page « Prévisions » montre aussi la production de chaque panneau sur la journée : on y voit l'ombre de l'arbre passer d'un panneau à l'autre.

| ID | Critère |
|---|---|
| PRD-10 | Le mode conseil des volets juge le plein soleil d'après le **panneau le plus productif** (tension × courant de chaque entrée du Deye, moyenne sur 15 minutes) multiplié par le nombre de panneaux ; sans mesure par panneau, il reprend la production totale. |
| PRD-11 | **Production par panneau** : courbe de la journée pour chacun des 4 panneaux dans la page « Prévisions » (et `GET /api/forecast/panels?date=`), pour voir les ombres. |

## Données envoyées à l'extérieur

- **Open-Meteo** : coordonnées arrondies à 0,01°, inclinaison et orientation des panneaux, une fois par heure. Aucune autre donnée, aucun compte.

## Hors périmètre

- Prévision de la consommation, conseils la veille et à J+2 ou J+3 (spec 011, 0.13.0).
- Simulation d'une extension à 6 panneaux (étude à part, quand l'injection sera mesurée).
- Tarifs heures pleines et heures creuses, ou Tempo (la maison est en option Base).
