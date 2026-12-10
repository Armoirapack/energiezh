# Étude : prévisions, économies en euros et simulation d'extension

| Statut | Date | Suite |
|---|---|---|
| Idées validées en discussion. Décisions marquées « à valider » | 2026-12-08 | Spec 008 (prévisions et conseils), puis étude chiffrée de l'extension quand l'injection sera mesurée (voir la [feuille de route](../spec/000-vision.md#feuille-de-route)) |

## 1. Objectif

Faire passer Fluzh du constat (« tu injectes maintenant ») au **conseil anticipé** et **chiffré** :

- prévoir le **surplus solaire** heure par heure, du jour même à J+3, en tenant compte des habitudes de la maison et de la saison ;
- prévenir **la veille, ou 2 à 3 jours à l'avance** : « jeudi plein soleil : si la lessive peut attendre, attends jeudi » ;
- exprimer les bilans et les conseils **en euros** ;
- **simuler** une extension de l'installation (de 4 à 6 panneaux) avec les données réelles, pour décider si elle vaut le coup.

## 2. Installation et contexte

| Élément | Détail |
|---|---|
| Maison | Grande maison (environ 240 m²), chauffage par **géothermie** (pompe à chaleur) : la consommation électrique varie fortement avec la saison |
| Production | 4 panneaux, micro-onduleur Deye de 2 kW (4 entrées, toutes utilisées) |
| Contrat | Option **Base** (prix du kWh identique à toute heure), **sans revente** : l'électricité injectée est donnée gratuitement au réseau |
| Linky | Paramétrage « producteur » demandé à Enedis le 2026-12-08 : en attendant, l'injection n'est pas mesurée |

**Le constat de départ** : en hiver, même par grand soleil, la production est faible (le soleil est bas) et la consommation est forte (chauffage). Il peut n'y avoir **aucun surplus** par une belle journée. Prévoir le soleil ne suffit donc pas : il faut aussi prévoir la consommation.

## 3. Exigences

| ID | Exigence |
|---|---|
| PRV-1 | Prévoir, heure par heure et de J à J+3, la production, la consommation et le surplus (production moins consommation) |
| PRV-2 | Apprendre les habitudes de la maison : profil par heure, par type de jour (semaine, week-end, jour férié, vacances scolaires de la zone B) et selon la température extérieure |
| PRV-3 | Corriger la prévision de production d'après la production réelle (ombres, neige, vieillissement) |
| PRV-4 | Conseils la veille (vers 19 h, avant les heures calmes) et 2 à 3 jours à l'avance, avec un niveau de confiance (« probable » à J+2 et J+3) |
| PRV-5 | Ne conseiller que si le surplus prévu suffit pour l'appareil (puissance et durée) |
| PRV-6 | Rester **compréhensible et vérifiable** : chaque jour, la page montre la prévision de la veille à côté de la réalité, avec l'écart |
| EUR-1 | Bilans en euros : économie due aux panneaux, coût de l'électricité achetée, valeur de l'électricité injectée gratuitement (économie manquée) |
| EUR-2 | Le prix du kWh est dans la configuration du Pi, **avec sa date d'effet** : un changement de tarif ne fausse pas les bilans passés |
| SIM-1 | Simuler une installation plus grande avec l'historique réel, heure par heure, et donner le gain annuel et le temps de retour |

## 4. Prévision de la production

- **Météo** : Open-Meteo (gratuit, sans clé) donne l'ensoleillement prévu heure par heure sur plus de 7 jours. Fluzh le convertit en watts avec l'orientation et l'inclinaison des panneaux. Alternative : Forecast.Solar.
- **Correction automatique** : chaque soir, Fluzh compare la prévision à la production réelle du Deye. Il en tire un coefficient par heure et par saison (ombre d'un arbre ou d'un bâtiment quand le soleil est bas, par exemple). Une production restée nulle malgré le soleil prévu signale probablement de la neige sur les panneaux.

## 5. Prévision de la consommation : l'apprentissage

On commence **simple et explicable**, pas par une « boîte noire » :

1. **Le talon** : la consommation de fond (box, réfrigérateur, ventilation, veilles), mesurée la nuit.
2. **Le rythme de la semaine** : la moyenne pour chaque heure, par type de jour (semaine, week-end, jour férié, vacances scolaires). Les dernières semaines comptent plus que les anciennes.
3. **La saison, par la température** : la pompe à chaleur consomme davantage quand il fait froid. Fluzh apprend le lien entre la température extérieure (historique Open-Meteo) et la consommation, puis utilise la température prévue. Cette méthode marche **dès le premier hiver**, sans attendre un an de données.

Un modèle plus élaboré ne sera envisagé que si cette méthode se trompe trop, ce que la page de comparaison (PRV-6) montrera.

**Données nécessaires** : environ 3 à 4 semaines pour le rythme de la semaine, et un an pour bien connaître les saisons (la température comble le manque en attendant). L'historique de Fluzh a commencé le 2026-12-08.

**Préalable** : la mesure de l'**injection**. Sans elle, la consommation de la maison est inconnue pendant les heures où les panneaux injectent, puisque consommation = soutirage + production − injection.

## 6. Notifications de conseil

| Quand | Exemple |
|---|---|
| La veille, vers 19 h | « Demain, environ 2 kWh de surplus entre 12 h et 15 h : bon créneau pour le lave-linge. » |
| 2 ou 3 jours à l'avance | « Jeudi s'annonce ensoleillé (environ 4 kWh de surplus) : si la lessive peut attendre, attends jeudi. » |
| Rien à attendre | « Pas de surplus prévu cette semaine (temps couvert, chauffage) : lance tes machines quand tu veux. » |
| Le jour même | L'alerte « surplus solaire » actuelle (spec 004) |

Ces conseils passent par le même canal que les alertes (notifications web, spec 006) et respectent les heures calmes.

## 7. Économies en euros

| Calcul | Formule |
|---|---|
| Économie grâce aux panneaux | électricité produite et consommée sur place × prix du kWh TTC |
| Coût de l'électricité achetée | soutirage × prix du kWh TTC |
| Économie manquée | injection × prix du kWh TTC (sans revente, cette électricité est donnée) |
| Valeur d'un conseil | énergie de l'appareil couverte par le surplus × prix du kWh TTC |

- Seul le **prix du kWh TTC** compte. L'abonnement est payé de toute façon : il n'entre pas dans les économies.
- Le prix TTC suit l'évolution des taxes (accise, TVA) : on ajoute une ligne de prix datée à chaque changement.
- Configuration envisagée (valeurs d'exemple, la vraie valeur reste dans `fluzh.yaml` sur le Pi) :
  ```yaml
  tarif:
    option: base
    prix_kwh_ttc:
      - depuis: 2026-01-01
        euros: 0.16
  ```
- Ordre de grandeur, pour rester lucide : décaler une machine vers le soleil fait gagner quelques dizaines de centimes. L'intérêt est surtout de voir, mois après mois, si les bonnes habitudes paient.

## 8. Simulation d'une extension (4 à 6 panneaux, 3 kWc)

### Principe

Sans revente, un kWh supplémentaire ne vaut quelque chose **que s'il est consommé au moment où il est produit**. Les nouveaux panneaux produiraient aux mêmes heures que les actuels. Le gain dépend donc de la fréquence à laquelle la maison consomme plus que ce que produisent déjà les 4 panneaux.

La situation de la maison joue plutôt en faveur de l'extension : **en hiver**, la consommation (chauffage) dépasse souvent la production, et chaque kWh en plus serait consommé. **En été**, une bonne partie partirait gratuitement sur le réseau, sauf si l'on décale des usages vers midi (section 6).

### Méthode

1. Partir de l'**historique réel**, heure par heure : la consommation de la maison et la production des 4 panneaux.
2. Calculer la production de 6 panneaux : production actuelle × 1,5, corrigée si les nouveaux emplacements sont moins bien exposés.
3. Recalculer heure par heure ce qui est consommé sur place et ce qui part gratuitement sur le réseau.
4. Traduire en euros (section 7), puis calculer le temps de retour : coût de l'extension ÷ gain annuel.
5. Compléter les mois sans historique avec **PVGIS** (outil gratuit de la Commission européenne), qui donne la production attendue mois par mois pour la localisation et l'orientation.

### Ordre de grandeur (à confirmer par la simulation)

En Bretagne, 1 kWc produit environ 1 100 à 1 200 kWh par an. L'extension ajouterait donc environ **1 150 kWh par an**. Si 30 à 60 % sont consommés sur place, à environ 0,16 € le kWh TTC, le gain est de l'ordre de **55 à 110 € par an**.

### Points à vérifier avant d'acheter

- **Onduleur** : le Deye actuel a 4 entrées, toutes prises. Il faut un second micro-onduleur, ou un modèle à 6 entrées.
- **Démarches** : mettre à jour la déclaration d'autoconsommation chez Enedis (puissance installée) et vérifier les règles applicables à 3 kWc.
- **Emplacement** : orientation et ombres des nouveaux panneaux.

## 9. Autres facteurs à prendre en compte

- **Eau chaude** : si elle est chauffée par la géothermie ou par un ballon électrique, c'est un gros consommateur à décaler vers le midi.
- **Consommation des appareils** : renseignée une fois (lave-linge, lave-vaisselle, véhicule électrique), pour des conseils du type « assez pour le lave-vaisselle, pas pour la voiture ».
- **Absences** : un interrupteur « absents » dans Fluzh suspend les conseils et évite de fausser l'apprentissage.
- **Neige** sur les panneaux : détectée par la correction automatique (section 4).
- **Tarif** : en Base, l'heure ne change pas le prix. Si un jour l'option devient heures pleines et heures creuses (ou Tempo), les conseils devront en tenir compte.

## 10. Découpage proposé

| Étape | Contenu | Prérequis |
|---|---|---|
| E1 : bilans en euros | Prix du kWh daté dans la configuration, euros dans les bilans et la page Historique | Aucun (peut venir tôt) |
| E2 : prévision de production | Open-Meteo, conversion en watts, correction par la production réelle, page de comparaison | Orientation et inclinaison des panneaux |
| E3 : prévision de consommation | Talon, rythme de la semaine, température | Mesure de l'injection, 3 à 4 semaines d'historique |
| E4 : conseils | Notifications la veille et à J+2 ou J+3, seuils par appareil | E2, E3, notifications web (spec 006) |
| Étude d'extension | Simulation 4 à 6 panneaux sur données réelles + PVGIS, rédigée dans `docs/etudes/extension-panneaux.md` | Mesure de l'injection, 1 à 2 mois d'historique |

Chaque étape aura sa spec dans `docs/spec/`, avec des critères d'acceptation numérotés et leurs tests.

## 11. Informations à fournir et décisions en attente

| Sujet | Question | Statut |
|---|---|---|
| Panneaux | 4 × 500 Wc au sol, inclinés à 45°, alignés sur la maison (136°) ; ombre d'un arbre sur une partie des panneaux certains matins d'été ; pic d'environ 1 900 W | fourni le 2026-12-10 |
| Tarif | Tarifs datés saisis dans la page Réglages (changements de fournisseur possibles) | décidé le 2026-12-10 (spec 010) |
| Eau chaude | Mode de chauffage | à fournir |
| Appareils | Liste des appareils à décaler et leur consommation | à fournir |
| Heure du conseil de la veille | 19 h ? | à valider |
| Seuil de conseil | Surplus minimum pour conseiller un lave-linge (proposé : 1 kWh sur 2 h) | à valider |
| Extension | Coût de l'extension (pose par soi-même ou par un professionnel) | à fournir le moment venu |
