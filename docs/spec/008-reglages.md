# 008 — Réglages depuis l'interface

| Statut | Mise à jour | Version cible |
|---|---|---|
| Livrée (0.9.0), profils chambre posés | 2026-12-10 | 0.9.0 |

Première partie de l'étape V3 de l'[étude Velux](../etudes/velux.md#8-découpage-proposé) (exigences EX-11 et EX-12). Décision : [ADR 0011](../adr/0011-reglages-dans-la-base.md). Prérequis : [spec 005](005-acces-familial.md) (identité vérifiée) et [spec 007](007-volets-pilotage-manuel.md) (volets).

## Objectif

Tous les **réglages d'usage** de Fluzh se font **depuis une page « Réglages »**, sans toucher au code ni au fichier du Pi : réglages des volets (profils, interrupteurs, horaires, seuils) et réglages des alertes. **Toute personne autorisée à entrer dans Fluzh peut les modifier.** Chaque modification est contrôlée, enregistrée et journalisée.

Restent dans le fichier `fluzh.yaml` du Pi, pour la sécurité : adresses autorisées, Cloudflare, adresse de l'onduleur, coordonnées de la maison, clés et appairage.

En 0.9.0, les réglages des volets sont enregistrés et affichés, mais aucune règle ne les utilise encore : le mode conseil arrive en 0.10.0 ([spec 009](009-volets-mode-conseil.md)). Les réglages des alertes, eux, s'appliquent tout de suite.

## Parcours

1. Dans l'en-tête de Fluzh, un lien « Réglages » ouvre la page.
2. La page présente les réglages par rubrique : Volets (un bloc par volet), Horaires, Climat, Batterie, Alertes, Historique.
3. On change une valeur : elle est vérifiée, enregistrée, et un message « Enregistré » s'affiche. Une valeur hors bornes est refusée avec une explication.
4. Un bouton « Valeur par défaut » remet un réglage à sa valeur d'origine.
5. La rubrique « Historique » montre les derniers changements : qui, quand, avant, après.

## Réglages

### Par volet

| Réglage | Valeurs | Défaut |
|---|---|---|
| Nom affiché | texte, 1 à 40 caractères | nom de `velux.volets` dans `fluzh.yaml` (spec 007), sinon « Volet n°N » |
| Profil | normal / chambre | normal |
| Programme (règles P1 à P3) | activé / désactivé | activé |
| Climat (règles C2 à C4) | activé / désactivé | activé |

Au déploiement de la 0.9.0, on passe les chambres de Gaspar et de Selma en profil « chambre » depuis la page (REG-11).

### Généraux

| Rubrique | Réglage | Bornes | Défaut |
|---|---|---|---|
| Volets | Mode | conseil ou actif (actif en 0.13.0, [spec 012](012-volets-mode-actif.md)) | conseil |
| Horaires | Heure minimale d'ouverture le matin (P1) | 5 h 00 – 11 h 00 | 7 h 30 |
| Horaires | Ouverture des chambres les jours sans école (P2) | 7 h 00 – 15 h 00 | 12 h 00 |
| Horaires | Jours sans école pour le profil chambre (P2) | week-end, jours fériés, vacances zone B (cases à cocher) | les trois |
| Horaires | Décalage de fermeture après le coucher du soleil (P3) | −60 à +120 min | +15 min |
| Climat | Seuil de chaleur (C4) | 15 – 40 °C | 24 °C |
| Climat | Ensoleillement prévu minimal (C4) | 0 – 12 h | 4 h |
| Climat | Façade au soleil : azimut du soleil (C4) | 0 – 360°, début < fin | 46° à 226° |
| Climat | Hauteur minimale du soleil (C4) | 0 – 30° | 5° |
| Climat | Pluie moyenne ou forte (C3) | 0,5 – 20 mm/h | 2,5 mm/h |
| Climat | Délai de réouverture après la pluie (C3) | 15 – 240 min | 60 min |
| Climat | Orage ou grêle : horizon de prévision (C2) | 1 – 6 h | 3 h |
| Climat | Gel : température (C1) | −5 – 5 °C | 1 °C |
| Climat | Respect d'une réouverture à la main pendant une protection | 0 – 240 min | 60 min |
| Batterie | Mouvements automatiques par volet et par jour, avril à septembre (T2) | 2 – 20 | 6 |
| Batterie | Idem, octobre à mars (T2) | 2 – 20 | 4 |
| Alertes | Heures calmes : début et fin | heures | 22 h 00 et 7 h 00 (ou valeurs de `fluzh.yaml`) |
| Alertes | Seuil de surplus | 10 – 3 000 W | 100 W (ou valeur de `fluzh.yaml`) |
| Alertes | Notification au démarrage de Fluzh | oui / non | oui (ou valeur de `fluzh.yaml`) |

## Critères d'acceptation (REG)

| ID | Critère |
|---|---|
| REG-01 | Le catalogue des réglages (clé, rubrique, libellé, type, unité, bornes, défaut) est défini **dans le code**, en un seul endroit. Chaque valeur est contrôlée **côté Pi** avant d'être enregistrée : type, bornes, cohérence (ex. début < fin). Une valeur refusée donne 422 avec un message en français. |
| REG-02 | Les réglages sont enregistrés dans la base SQLite (`settings`), donc inclus dans la **sauvegarde nocturne**. Un réglage jamais modifié prend sa valeur par défaut. Une clé inconnue en base (réglage retiré) est ignorée et signalée une fois dans le journal. |
| REG-03 | Chaque modification est ajoutée à l'historique (`settings_history`) : date, adresse mail de la personne, clé, valeur avant, valeur après. L'historique est gardé 2 ans. |
| REG-04 | `GET /api/settings` donne le catalogue et les valeurs actuelles. `PUT /api/settings` modifie un ou plusieurs réglages généraux, tous ou aucun (si l'un est refusé, rien n'est enregistré). `PUT /api/covers/{id}/settings` modifie le nom, le profil et les interrupteurs d'un volet. `GET /api/settings/history` donne les 100 derniers changements. Ces appels exigent l'authentification de la spec 005, et les modifications venant d'un autre site sont refusées (403), comme pour les volets. |
| REG-05 | **Toute personne autorisée** peut modifier les réglages (décidé le 2026-12-10). |
| REG-06 | Un changement s'applique **sans redémarrer** Fluzh, dès la prochaine utilisation du réglage. Les alertes lisent leurs heures calmes, leur seuil de surplus et la notification de démarrage dans les réglages. |
| REG-07 | Les valeurs de `notifications` (`quiet_start`, `quiet_end`, `surplus_min_w`, `startup`) et les noms de `velux.volets` dans `fluzh.yaml` deviennent les **valeurs de départ** : elles servent tant que personne ne les a changées depuis la page. Ensuite, la valeur de la page l'emporte. Ces clés restent acceptées dans le fichier, pour ne pas casser une installation existante. |
| REG-08 | Page `/reglages`, avec un lien dans l'en-tête de toutes les pages. Chaque réglage montre sa valeur, son unité et ses bornes. Après un changement, « Enregistré » ou le message d'erreur s'affiche à côté du réglage. Un bouton remet la valeur par défaut. La page est utilisable sur iPhone. |
| REG-09 | Sur la page d'accueil, la section « Volets » montre pour chaque volet son profil et l'état de ses interrupteurs Programme et Climat (« manuel complet » quand les deux sont désactivés). |
| REG-10 | Les noms de volets sont affichés comme du texte, jamais interprétés comme du HTML. |
| REG-11 | Vérification manuelle : passer les chambres de Gaspar et de Selma en profil « chambre » depuis un iPhone ; changer les heures calmes des alertes et constater le changement dans l'historique ; redémarrer Fluzh et retrouver les mêmes valeurs. |

## Hors périmètre

- Les règles elles-mêmes : [spec 009](009-volets-mode-conseil.md) (mode conseil) et la V4 (mode actif).
- Des droits différents selon les personnes.
- La modification depuis la page des réglages techniques et de sécurité (`fluzh.yaml`).
- Les réglages des capteurs locaux : ils arriveront avec le premier capteur (étude, §4 bis).
