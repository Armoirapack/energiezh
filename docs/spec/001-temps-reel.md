# 001 — Affichage temps réel (Linky + Deye)

| Statut | Mise à jour | Version cible |
|---|---|---|
| Brouillon | 2026-12-07 | 0.1.0 |

## Objectif

Voir d'un coup d'œil, sur une page web, si la maison **consomme du réseau** ou **injecte** son surplus, et combien produisent les panneaux.

## Sources

### Linky — TIC

- Lecture par une clé USB TIC (série) : `/dev/ttyTIC` sur le Pi grâce à une règle udev, `/dev/cu.usbserial-*` sur Mac, `COMx` sous Windows.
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
| `LTARF` | Libellé du tarif en cours | — | (état) |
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
| 0x005A | Température | **à confirmer** (`(brut−1000)/10` donne 138 °C, donc faux) | `temperature` |
| 0x006D–0x0074 | Tension / courant PV1 à PV4 | × 0,1 V / × 0,1 A | `pvN_voltage`, `pvN_current` |

- **La nuit, l'onduleur et son module WiFi s'éteignent.** C'est un état normal (production = 0 W), pas une panne.
- **Ne pas interroger plus d'une fois toutes les 30 s** : le module devient instable au-delà.

## Critères d'acceptation

### Linky (LNK)

| ID | Critère |
|---|---|
| LNK-01 | Une trame TIC standard est décodée ; la somme de contrôle de chaque ligne est vérifiée. Une ligne invalide est ignorée et comptabilisée, sans faire échouer la trame. |
| LNK-02 | Une trame TIC historique est décodée (sans données d'injection). |
| LNK-03 | Les champs du tableau ci-dessus sont publiés sous forme de `Measurement` typées sur le bus. |
| LNK-04 | Si le port série disparaît (clé débranchée), la lecture reprend seule dès son retour, sans redémarrer l'application. |
| LNK-05 | Le simulateur TIC produit des trames valides selon un scénario choisi dans la configuration. |
| LNK-06 | L'identifiant du compteur (`ADSC`) n'apparaît jamais en clair dans les journaux ni dans l'API. |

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
| WEB-05 | `GET /api/live` renvoie en JSON la dernière valeur de chaque métrique, avec son horodatage. |

## Hors périmètre

Stockage, statistiques, notifications : étapes 2 et 3.
