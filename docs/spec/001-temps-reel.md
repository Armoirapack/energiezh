# 001 — Affichage temps réel (Linky + Deye)

| Statut | Mise à jour | Version cible |
|---|---|---|
| Implémentée — en attente de validation sur le vrai Linky (clé TIC) | 2026-12-07 | 0.1.0 |

## Objectif

Voir d'un coup d'œil, sur une page web, si la maison **consomme du réseau** ou **injecte** son surplus, et combien produisent les panneaux.

## Sources

### Linky — TIC

- Lecture par une carte **PiTInfo** sur le port série du Pi 3 B+ (`/dev/serial0`, soit `/dev/ttyAMA0` avec le Bluetooth désactivé). Une clé USB TIC reste possible (`/dev/ttyTIC` sur le Pi, `/dev/cu.usbserial-*` sur Mac, `COMx` sous Windows), sans changement de code.
- **Constats sur l'installation :**
  - 2026-12-07 : compteur en mode historique, réception propre avec le PiTInfo (0 % d'erreur sur 200 lignes).
  - 2026-12-08 à 00:00 : passage en mode standard, détecté et suivi automatiquement (LNK-08). Mais `SINSTI` et `EAIT` sont **absents** : le compteur n'est pas paramétré en producteur, alors que son écran affiche un index d'injection (1 416 kWh). Le paramétrage est demandé à Enedis.
  - Avec le PiTInfo à 9600 bauds, environ 20 % des lignes sont rejetées par la somme de contrôle (bits 1 → 0). Elles sont ignorées sans fausser les valeurs. Une clé USB TIC est envisagée si nécessaire.
- **Mode standard** (9600 bauds, 7E1) requis pour l'injection. Le mode historique (1200 bauds, 7E1) est décodé, mais il ne fournit pas l'injection.
- Champs utilisés (mode standard) :

| Étiquette | Signification | Unité | Métrique |
|---|---|---|---|
| `SINSTS` | Puissance apparente soutirée | VA | `power_import` |
| `SINSTI` | Puissance apparente injectée | VA | `power_export` |
| `EAST` | Index énergie active soutirée totale | Wh | `energy_import_total` |
| `EAIT` | Index énergie active injectée totale | Wh | `energy_export_total` |
| `URMS1` | Tension efficace phase 1 | V | `voltage` |
| `IRMS1` | Courant efficace phase 1 | A | `current` |
| `LTARF` | Libellé du tarif en cours | — | (reporté à l'étape 2) |
| `ADSC` | Adresse du compteur | — | (identifiant, jamais affiché ni journalisé en clair) |

- ⚠️ La TIC donne une puissance **apparente** (VA), pas active (W). Elle sert pour l'affichage. Les bilans énergétiques (étape 2) utilisent les index en Wh, qui sont exacts.
- En attendant la clé : un **simulateur TIC** produit des trames réalistes (scénarios nuit, journée, injection).

### Onduleur Deye — Solarman V5

- Interrogation locale du module WiFi (TCP 8899) avec le protocole Solarman V5, qui encapsule des requêtes Modbus (bibliothèque `pysolarmanv5`). Aucune dépendance au cloud.
- Paramètres de configuration : IP du module, numéro de série **du module WiFi** (pas celui de l'onduleur), port, intervalle d'interrogation.
- Registres (holding, fonction 0x03), validés sur l'installation le 2026-12-07 :

| Registre | Contenu | Conversion | Métrique |
|---|---|---|---|
| 0x003B | État de fonctionnement | brut | (état) |
| 0x003C | Production du jour | × 0,1 kWh | `energy_today` |
| 0x003F–0x0040 | Production totale (32 bits, mot faible d'abord) | × 0,1 kWh | `energy_total` |
| 0x0049 | Tension réseau | × 0,1 V | `grid_voltage` |
| 0x004F | Fréquence réseau | × 0,01 Hz | `grid_frequency` |
| 0x0056–0x0057 | Puissance AC (32 bits, mot faible d'abord) | × 0,1 W | `power_ac` |
| 0x005A | Température | (brut − 1000) / 100 °C (2220 → 12,2 °C, vérifié le 2026-12-07) | `temperature` |
| 0x006D–0x0074 | Tension / courant PV1 à PV4 | × 0,1 V / × 0,1 A | `pvN_voltage`, `pvN_current` |

- **La nuit, l'onduleur et son module WiFi s'éteignent.** C'est un état normal (production = 0 W), pas une panne.
- **Ne pas interroger plus d'une fois toutes les 30 s** : le module devient instable au-delà.

## Critères d'acceptation

### Linky (LNK)

| ID | Critère |
|---|---|
| LNK-01 | Une trame TIC standard est décodée ; la somme de contrôle de chaque ligne est vérifiée. Une ligne invalide est ignorée et comptabilisée, sans faire échouer la trame. |
| LNK-02 | Une trame TIC historique est décodée (sans données d'injection). |
| LNK-03 | Les champs numériques du tableau ci-dessus sont publiés sous forme de `Measurement` typées sur le bus. En mode historique : `PAPP` → `power_import`, `IINST` → `current`, somme des index (`BASE`, `HCHC`, `HCHP`…) → `energy_import_total`. |
| LNK-04 | À l'ouverture, si le port ne renvoie que des octets nuls (port PL011 du Pi resté à l'ancienne vitesse), il est rouvert, jusqu'à 3 essais. Si le port série disparaît (clé débranchée), la source passe en « erreur » et la lecture reprend seule dès son retour, sans redémarrer l'application. Si le port est ouvert mais qu'aucune trame n'arrive pendant 10 s (câble TIC débranché), la source passe en « erreur ». |
| LNK-05 | Le simulateur TIC produit des trames valides selon un scénario choisi dans la configuration (`nuit`, `jour`, `injection`, `cycle`). Ses trames passent par le même décodage que le port série. L'interface signale clairement que les données sont simulées. |
| LNK-06 | Les identifiants du compteur (`ADSC`, `ADCO`, `PRM`) n'apparaissent jamais en clair dans les journaux, l'API, la sortie de `tic-dump` ni dans les enregistrements de trames. |
| LNK-08 | Avec `mode: auto` (par défaut), la source essaie le mode standard puis l'historique, et garde celui qui donne des trames. Si le compteur change de mode pendant le fonctionnement, par exemple quand Enedis le passe en standard, la source bascule seule. L'état « erreur » n'est signalé qu'après avoir essayé tous les modes sans succès. L'état affiche le mode en cours (« mode historique » / « mode standard »). |
| LNK-07 | `energiezh tic-dump --port <port>` affiche les trames reçues. En mode `auto`, il essaie le mode standard puis l'historique. Il conclut par un bilan : mode détecté, injection disponible ou non, taux de lignes en erreur, pistes en l'absence de trame. Avec `--record`, il enregistre les trames anonymisées. |

### Deye (DEY)

| ID | Critère |
|---|---|
| DEY-01 | Les registres listés sont lus et convertis en `Measurement` (tests sur des réponses enregistrées). |
| DEY-02 | Un onduleur injoignable (nuit) produit une puissance de 0 W avec l'état « en veille », sans erreur dans les journaux à chaque tentative. |
| DEY-03 | L'intervalle d'interrogation est configurable, avec un minimum de 30 s imposé par la validation. |

### Affichage (WEB)

| ID | Critère |
|---|---|
| WEB-01 | La page d'accueil affiche le soutirage, l'injection, la production et la consommation de la maison (calculée). |
| WEB-02 | Un indicateur montre l'état : **vert** = injection, **rouge** = soutirage. |
| WEB-03 | La page se met à jour sans rechargement (WebSocket), moins de 3 s après la réception d'une mesure. |
| WEB-04 | Une donnée de plus de 2 minutes (TIC) ou 3 minutes (Deye) est signalée « périmée ». |
| WEB-06 | Injection non transmise par le Linky (mode historique, ou mode standard sans paramétrage producteur) : la carte injection affiche « n/d » avec une explication. Si le soutirage est nul et que la production dépasse 50 W, le bandeau est vert : « Vous ne tirez rien du réseau », avec le surplus probablement injecté. La consommation de la maison vaut soutirage + production quand on soutire ; elle est inconnue quand le soutirage est nul. *Hypothèse à vérifier par une journée ensoleillée : la puissance soutirée (`PAPP` / `SINSTS`) vaut 0 quand on injecte.* |
| WEB-05 | `GET /api/live` renvoie en JSON la dernière valeur de chaque métrique, avec son horodatage. |

## Architecture

- Sources : `TicSerialSource` / `TicSimulatorSource` (`adapters/tic/`), `DeyeSource` (`adapters/deye/`). Elles publient des `Measurement` et des `SourceStatus` (ok / veille / erreur) sur l'`EventBus`.
- `LiveState` (`core/live.py`) garde la dernière valeur de chaque métrique et calcule l'état périmé et la consommation de la maison.
- Web (`adapters/web/`) : `GET /api/live`, WebSocket `/ws/live`, page `/`.
- Assemblage selon la configuration : `bootstrap.py`.

## Configuration

```yaml
linky:
  source: simulator      # simulator | serial
  scenario: cycle        # simulateur : nuit | jour | injection | cycle
  serial_port: /dev/ttyTIC
  mode: auto             # auto (détection) | standard | historique
deye:
  host: 192.168.x.x
  logger_serial: 1234567890
  poll_interval_s: 60    # minimum 30
```

## Tests

- Les critères WEB-02 (couleur) et WEB-04 (affichage « périmé ») reposent en partie sur le JavaScript de la page. Seule la logique serveur (`stale`, `house_consumption`) est testée automatiquement ; le rendu se vérifie à la main.
- Les réponses du Deye viennent d'une lecture réelle enregistrée : `tests/fixtures/deye_registers_2026-12-07.json`.

## Hors périmètre

Stockage, statistiques, notifications : étapes 2 et 3.
