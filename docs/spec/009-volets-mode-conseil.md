# 009 — Volets Velux : mode conseil

| Statut | Mise à jour | Version cible |
|---|---|---|
| Acceptée, réalisée ; observation en cours (CSL-15) | 2026-12-10 | 0.10.0 |

Deuxième partie de l'étape V3 de l'[étude Velux](../etudes/velux.md#8-découpage-proposé). Règles : [étude, §6](../etudes/velux.md#6-règles-dautomatisme-revues-le-2026-12-10). Prérequis : [spec 007](007-volets-pilotage-manuel.md) (volets) et [spec 008](008-reglages.md) (réglages).

## Objectif

Fluzh **décide, pour chaque volet, ce qu'il ferait** (ouvrir, fermer, ne rien faire), à partir de la météo, de la position du soleil, du calendrier et des réglages. **Il ne bouge aucun volet** : il note chaque décision et sa raison dans un journal visible dans Fluzh. Pendant une à deux semaines, on compare ces décisions à ce qu'on aurait voulu, et on ajuste les réglages. Le mode actif ([spec 012](012-volets-mode-actif.md), 0.13.0) applique ensuite les mêmes décisions, volet par volet.

## Parcours

1. Sur la page d'accueil, chaque volet montre sa **prochaine action prévue** (par exemple « Ouverture à 12 h 00 : chambre, samedi ») et sa **dernière décision** avec sa raison.
2. Une page « Journal des volets » liste les décisions, par jour et par volet : heure, règle, action, raison, et ce qu'a fait le volet en réalité.
3. On ajuste un réglage dans la page « Réglages » ; les décisions suivantes en tiennent compte.

## Architecture

```
  Open-Meteo (prévisions, toutes les 15 min) ──► port Météo ──┐
  Capteurs locaux (option, plus tard) ─────────► port Capteurs ┤
  Calcul local : soleil, jours fériés ─────────────────────────┤
  Calendrier scolaire zone B (data.education.gouv.fr) ─────────┼──► moteur de règles (pur) ──► décisions
  Réglages (spec 008), état des volets (spec 007) ─────────────┘        (chaque minute)          │
                                                                                         journal (SQLite)
                                                                                         page et API
```

- **Moteur de règles** (`core/`) : une fonction pure qui reçoit l'heure, la météo, le soleil, le calendrier, les réglages et l'historique récent des volets, et rend une décision par volet. Aucun accès réseau : il se teste avec des scénarios datés.
- **Port Météo** et adaptateur Open-Meteo. **Port Capteurs** défini dès maintenant (pluie, ensoleillement, température), sans adaptateur en 0.10.0 (EX-13).
- **Coordonnées de la maison** : dans `fluzh.yaml` (`location`), jamais dans le dépôt. Elles sont **arrondies à 0,01°** (environ 1 km) avant d'être envoyées à Open-Meteo.

## Critères d'acceptation (CSL)

| ID | Critère |
|---|---|
| CSL-01 | **Soleil** : Fluzh calcule localement, pour les coordonnées de la maison, l'azimut et la hauteur du soleil à chaque instant, ainsi que les heures de lever et de coucher (écart de moins de 2 minutes avec une éphéméride de référence). |
| CSL-02 | **Jours fériés** : calculés localement, Pâques comprise (lundi de Pâques, Ascension, lundi de Pentecôte), et vérifiés de 2026 à 2035. |
| CSL-03 | **Vacances de la zone B** : lues dans le jeu de données « Calendrier scolaire » de data.education.gouv.fr, une fois par semaine, et gardées dans la base pour fonctionner sans Internet. Une période de vacances va du jour indiqué comme début (inclus) au jour de la reprise (exclu). Si l'année en cours n'est pas connue, le jour compte comme un jour sans école (T4), et le journal le signale. |
| CSL-04 | **Météo** : prévisions Open-Meteo relues toutes les 15 minutes (pluie en mm/h par quart d'heure, code météo, température, ensoleillement, neige) et gardées dans la base. Au-delà de 3 heures sans mise à jour, la météo est « inconnue » : les règles climat ne décident rien, le programme continue, le journal le signale et une alerte est envoyée. |
| CSL-05 | **Port Capteurs** : une mesure locale (pluie, ensoleillement, température), à jour depuis moins de 15 minutes, passe avant la prévision pour la même grandeur. Testé avec un faux capteur ; aucun capteur réel en 0.10.0. |
| CSL-16 | **Ensoleillement mesuré par les panneaux** (C4) : les panneaux sont au sol, alignés sur la maison : même orientation que les Velux (136°). La production moyenne de l'onduleur sur les 15 dernières minutes dit si le soleil frappe vraiment la façade : « plein soleil » à partir du seuil réglé (1 200 W par défaut, page « Réglages »). Ordre des sources : capteur d'ensoleillement, puis panneaux, puis prévision. Sans mesure depuis 5 minutes (nuit, onduleur muet), la prévision décide. Un nuage de passage ne change pas la décision. |
| CSL-06 | **Règles du programme** : P1, P2 et P3 exactement comme dans l'étude (§6), avec les réglages de la spec 008. Un volet dont le programme est désactivé n'est concerné par aucune d'elles. |
| CSL-07 | **Règles climat** : C1 à C4 exactement comme dans l'étude (§6). Un volet dont le climat est désactivé n'est concerné que par C1. Après une protection, « rouvrir » donne la position prévue par le programme à ce moment, ou, sans programme, la position d'avant la protection ; la nuit, le volet reste fermé. |
| CSL-08 | **Règles communes** : T1 (un mouvement fait à la main suspend le programme jusqu'à la prochaine heure programmée ; les protections passent quand même), réouverture à la main pendant une protection respectée pendant le délai réglé, T2 (quota : les fermetures de protection passent toujours, les réouvertures sont supprimées en premier), T4 (calendrier inconnu). |
| CSL-09 | **Ordre de priorité** : C1, C2, C3, C4, T1, puis P1 à P3. Chaque décision indique la règle qui l'a emporté. |
| CSL-10 | **Scénarios de référence**, en tests automatiques (heures locales, fuseau Europe/Paris) : (a) samedi chaud et ensoleillé, chambre : pas d'ouverture à midi, ouverture quand la façade passe à l'ombre, fermeture le soir ; (b) jour d'école, chambre : ouverture à 7 h 30 ou au lever du soleil s'il est plus tard ; (c) pluie de 4 mm/h à 15 h : fermeture, puis réouverture 1 h après la fin ; (d) volet ouvert à la main à 9 h, puis chaleur à 10 h : fermeture ; rouvert à la main à 10 h 15 : rien jusqu'à 11 h 15, puis fermeture si la chaleur dure ; (e) neige : aucun mouvement, même à l'heure programmée ; (f) programme et climat désactivés : aucune décision ; (g) changement d'heure de mars et d'octobre ; (h) bureau passé en profil chambre un dimanche : ouverture à midi. |
| CSL-11 | **Journal des décisions** (`cover_decisions` dans la base, gardé 1 an) : date, volet, règle, action voulue (ouvrir, fermer, position), raison en français, et `appliquée = non` en mode conseil. Une décision n'est notée que lorsqu'elle change pour ce volet, pas à chaque minute. |
| CSL-12 | **Aucun mouvement** : en 0.10.0, le moteur ne peut pas commander un volet. Le mode « actif » est affiché mais indisponible dans la page « Réglages ». |
| CSL-13 | **Page et API** : la section « Volets » montre pour chaque volet la dernière décision et la prochaine action prévue ; une page `/volets/journal` liste les décisions par jour, filtrables par volet ; `GET /api/covers/decisions?date=AAAA-MM-JJ&cover=ID`. Authentification exigée. |
| CSL-14 | **Configuration** : `location: {latitude, longitude}` dans `fluzh.yaml`. Sans coordonnées, le mode conseil est désactivé avec un message clair ; le pilotage manuel continue. |
| CSL-15 | Vérification manuelle : pendant une semaine au moins, le journal correspond à ce que la famille aurait voulu, ou les écarts sont corrigés par les réglages ou par une correction des règles. Bilan noté dans cette spec avant la V4. |

## Notes de réalisation (0.10.0)

- **Pluie « prévue dans l'heure »** (C3) : le volet se ferme dès qu'une pluie moyenne ou forte est annoncée pour l'heure qui vient. Dans le scénario (c), la fermeture a donc lieu vers 14 h pour une pluie annoncée à 15 h.
- **Ensoleillement** (C4) : mesuré par les panneaux quand l'onduleur répond (CSL-16), sinon prévu. Le seuil de 1 200 W est une première estimation, à ajuster après quelques journées de soleil (CSL-15). Limite connue : les panneaux sont au sol et un arbre leur fait de l'ombre certains matins d'été, quand la façade des Velux est au soleil ; Fluzh croirait alors à un ciel couvert. L'ombre ne touche qu'une partie des panneaux : la spec 010 (PRD-10) fera juger le soleil d'après le panneau le plus productif (une entrée du Deye par panneau).
- **Mouvement à la main** : reconnu quand la position demandée au hub change sans que Fluzh l'ait commandée (télécommande, Fluzh, app Maison). Il apparaît dans le journal (« à la main »).
- **Quota** (T2) : toutes les fermetures passent, pas seulement celles des protections ; seules les ouvertures sont supprimées.
- **Jours d'école** : le mercredi compte comme un jour d'école.
- Le gel (C1) s'appuie sur la météo : quand la météo est inconnue, il ne bloque rien (comme les autres règles climat).

## Configuration

```yaml
location:
  latitude: <latitude de la maison>     # dans fluzh.yaml seulement, jamais dans le dépôt
  longitude: <longitude de la maison>
```

Tous les autres réglages se font dans la page « Réglages » (spec 008).

## Données envoyées à l'extérieur

- **Open-Meteo** : les coordonnées arrondies à 0,01°, toutes les 15 minutes. Aucune autre donnée. Service gratuit, sans compte ni clé.
- **data.education.gouv.fr** : une requête par semaine pour la zone B. Aucune donnée de la maison.

## Hors périmètre

- Commander les volets : [spec 012](012-volets-mode-actif.md), 0.13.0.
- Les capteurs réels (premier capteur : après accord d'achat).
- Les prévisions de production et de consommation (étape 9), qui réutiliseront la météo.
