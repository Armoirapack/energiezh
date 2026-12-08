# 002 — Historique et statistiques

| Statut | Mise à jour | Version cible |
|---|---|---|
| Livrée : 2a en 0.2.0 (enregistrement, statistiques, API), 2b en 0.2.1 (pages) | 2026-12-08 | 0.2.0 (2a), 0.2.x (2b : pages et graphiques) |

## Objectif

Conserver l'historique des mesures et calculer les bilans **journaliers, mensuels et annuels** : consommation, injection, production, autoconsommation.

## Principes

1. **Les énergies se calculent à partir des index**, jamais en additionnant des puissances. L'énergie d'une période est l'index en fin de période moins l'index en début de période. C'est exact, même avec des trous dans les données : une coupure n'efface pas l'énergie, elle la reporte sur la mesure suivante.
   - Linky : `EAST` (soutirage) et `EAIT` (injection, dès qu'Enedis l'active), en Wh ;
   - Deye : production totale, en kWh, avec une résolution de 0,1 kWh.
2. **Les puissances sont gardées minute par minute**, pour les courbes : moyenne, minimum, maximum et nombre de mesures de chaque minute.
3. **Les périodes sont en heure locale** (Europe/Paris) : une journée va de minuit à minuit, y compris les jours de changement d'heure (23 h ou 25 h).
4. **Préserver la carte SD** : écritures groupées (une par minute pour les puissances, une par quart d'heure pour les index), et durée de conservation limitée pour les données minute.

## Grandeurs calculées

| Grandeur | Calcul | Si l'injection est inconnue |
|---|---|---|
| Soutirage | Δ index `EAST` | — |
| Injection | Δ index `EAIT` | inconnue |
| Production | Δ index de production Deye | — |
| Autoconsommation | production − injection | inconnue |
| Consommation de la maison | soutirage + autoconsommation | inconnue |
| Taux d'autoconsommation | autoconsommation / production | inconnu |
| Taux d'autoproduction | autoconsommation / consommation de la maison | inconnu |

## Stockage

- **SQLite**, un seul fichier. Par défaut : `$ENERGIEZH_DATA_DIR/energiezh.sqlite`, soit `/data` dans l'image Docker et `./data` en développement.
- Tables :
  - `samples` : une ligne par (source, métrique, minute) avec moyenne, min, max et nombre ;
  - `readings` : relevés d'index, un par quart d'heure et par index ;
  - `metrics` : l'unité de chaque métrique.
- Les relevés d'index sont **conservés indéfiniment** : environ 100 000 lignes par an. Les données minute sont **supprimées après `sample_retention_days`** (400 jours par défaut).
- Le schéma est versionné (`PRAGMA user_version`) et migré automatiquement au démarrage.

```yaml
storage:
  path: /data/energiezh.sqlite   # facultatif
  sample_retention_days: 400
  backup_enabled: true           # sauvegarde nocturne (HIS-07)
  backup_hour: 3                 # 3 h 15, heure locale
  backup_keep: 2
timezone: Europe/Paris
```

## Critères d'acceptation

### Enregistrement (HIS)

| ID | Critère |
|---|---|
| HIS-01 | Chaque mesure de puissance ou de grandeur instantanée est agrégée par minute (moyenne, min, max, nombre). Chaque minute terminée est écrite en base, en une seule écriture groupée. |
| HIS-02 | Les index (`energy_import_total`, `energy_export_total`, `energy_total`) sont relevés à chaque quart d'heure (00, 15, 30, 45), avec la dernière valeur reçue. |
| HIS-03 | Un index qui **diminue**, ou qui augmente plus vite que physiquement possible (plus de 36 kW en moyenne depuis la valeur précédente), est **rejeté** et compté. Après 20 rejets consécutifs, la nouvelle valeur est acceptée comme nouvelle référence (cas d'un compteur remplacé), avec un avertissement dans le journal. |
| HIS-04 | À l'arrêt de l'application, les minutes en cours et le dernier index sont écrits : aucune perte lors d'une mise à jour. |
| HIS-05 | Les données minute plus anciennes que `sample_retention_days` sont supprimées une fois par jour. Les relevés d'index ne sont jamais supprimés. |
| HIS-07 | Chaque nuit à `backup_hour` h 15, heure locale (3 h 15 par défaut), une copie cohérente de la base est écrite et compressée dans `backup_dir` (défaut : dossier `backups` à côté de la base), sous le nom `energiezh-AAAA-MM-JJ.sqlite.gz`. L'enregistrement continue pendant la copie. Seules les `backup_keep` copies les plus récentes sont gardées (2 par défaut). Une erreur est journalisée, et l'application continue. |
| HIS-08 | Hors de l'application : chaque nuit à 4 h, le Pi envoie ces copies sur Google Drive (rclone, accès limité aux fichiers créés par rclone) et en garde les 7 plus récentes. On compte des fichiers et non des jours : si energiezh s'arrête, les anciennes copies restent ([guide § 10](../deploiement-raspberry.md#10-sauvegarde-sur-google-drive)). |
| HIS-06 | L'enregistrement n'interrompt jamais l'application : une erreur d'écriture est journalisée, et les données sont gardées en mémoire pour la tentative suivante (dans une limite de 24 h). |

### Statistiques (STA)

| ID | Critère |
|---|---|
| STA-01 | Pour une période (jour, mois, année) en heure locale, l'énergie d'un index = dernier relevé avant la fin de la période − dernier relevé avant son début. Pour la période en cours, la fin est le dernier relevé disponible. |
| STA-02 | Une période sans relevé avant son début (début de l'historique) utilise le premier relevé de la période, et est signalée `partial: true`. Une période sans aucun relevé donne des valeurs nulles (`null`). |
| STA-03 | Les grandeurs du tableau ci-dessus sont calculées ; elles valent `null` quand une donnée nécessaire est inconnue. Les taux sont entre 0 et 1. |
| STA-04 | Les jours de changement d'heure ont la bonne durée (23 h en mars, 25 h en octobre). |
| STA-05 | Un écart négatif (compteur remplacé, remis à zéro) donne `null` pour la période, jamais une énergie négative. |

### API (API)

| ID | Critère |
|---|---|
| API-01 | `GET /api/stats?period=day\|month\|year&start=AAAA-MM-JJ&end=AAAA-MM-JJ` renvoie un bilan par période couvrant [start, end]. 400 jours au plus en `day`. |
| API-02 | `GET /api/history?source=…&metric=…&start=…&end=…&step=…` renvoie les points (moyenne, min, max), regroupés par pas de `step` secondes (60 par défaut, au plus 86 400), sur 31 jours au plus. |
| API-03 | Paramètres invalides : réponse 422 avec un message clair. |

## 2b — Pages et graphiques

Une page **Historique** (`/historique`), à côté de la page temps réel, utilisable sur ordinateur comme sur iPhone.

### Couleurs

Chaque grandeur garde sa couleur partout, sur la page temps réel comme dans les graphiques. Elles viennent de la palette de référence validée pour les daltoniens, en mode clair comme en mode sombre :

| Grandeur | Clair | Sombre |
|---|---|---|
| Soutirage | bleu `#257de0` | `#338ced` |
| Production | orange `#f47230` | `#e76624` |
| Injection | turquoise `#00b894` | `#00a888` |

L'orange et le turquoise contrastent peu sur fond blanc. Une couleur n'est donc jamais la seule façon d'identifier une grandeur : il y a toujours une légende et une vue en tableau.

### Critères d'acceptation (PAG)

| ID | Critère |
|---|---|
| PAG-01 | `GET /historique` sert la page. Un menu permet de passer de la page temps réel à l'historique, et inversement. |
| PAG-02 | Trois vues, **Jour**, **Mois** et **Année**, avec les boutons période précédente, période suivante (désactivé pour le futur) et « Aujourd'hui ». La vue et la date sont dans l'adresse (`?vue=mois&date=2026-12-01`) : on peut mettre un favori, et le bouton retour fonctionne. |
| PAG-03 | En tête de chaque vue, les chiffres de la période : production, soutirage, injection, consommation de la maison et taux d'autoproduction. Une valeur inconnue s'affiche « — », avec sa raison. Une période incomplète est signalée. |
| PAG-04 | Vue Jour : courbes de puissance (soutirage, production, et injection si elle est mesurée), au pas de 5 minutes, de minuit à minuit. Au survol ou au doigt, une ligne verticale donne l'heure et la valeur de chaque courbe. |
| PAG-05 | Vue Mois : une colonne par jour et par grandeur, en kWh. Vue Année : une colonne par mois. Le survol affiche les valeurs de la période ; un clic ouvre son détail (le jour, ou le mois). |
| PAG-06 | Chaque graphique a une légende et une vue « tableau », dépliable, avec les mêmes chiffres. Les couleurs suivent le mode clair ou sombre de l'appareil. |
| PAG-07 | Pendant un chargement, le graphique précédent reste affiché, estompé : pas de saut de mise en page. |

### Données de démonstration

`uv run scripts/demo_history.py` crée une base **simulée** de plusieurs semaines (`data/demo.sqlite`), pour mettre au point les pages sans attendre de vraies données. Elle ne sert qu'en développement et n'est jamais déployée.

## Hors périmètre

Import de l'historique Enedis (courbes de charge des mois passés) : envisageable plus tard.
