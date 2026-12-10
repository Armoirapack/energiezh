# 007 — Volets Velux : pilotage manuel

| Statut | Mise à jour | Version cible |
|---|---|---|
| Déployée (0.8.0), stabilité sur 7 jours en observation | 2026-12-10 | 0.8.0 |

Étape V2 de l'[étude Velux](../etudes/velux.md#8-découpage-proposé). Décision : [ADR 0010](../adr/0010-velux-homekit-local.md). Prérequis : [spec 005](005-acces-familial.md) (identité vérifiée) et test de connexion V1 (réussi le 2026-12-09, [étude §7](../etudes/velux.md#7-risques-et-résultats-du-test-de-connexion-v1-2026-12-09)).

## Objectif

Depuis la page de Fluzh, à la maison comme à distance, **chaque membre de la famille voit la position de chaque volet et peut l'ouvrir, le fermer ou le régler**. Fluzh ne bouge un volet que sur la demande d'une personne : les automatismes viendront en V3 (mode conseil) et V4 (mode actif).

## Parcours

1. Dans Fluzh, la section « Volets » liste les 8 volets avec leur nom et leur position (fermé, ouvert à 40 %, ouvert, en mouvement).
2. On touche « Ouvrir », « Fermer » ou une position intermédiaire. Le volet bouge, et la page suit son mouvement en direct.
3. Si un volet est bougé par une télécommande, la page le montre aussi.
4. Si le hub ne répond pas, la section le dit, et le reste de Fluzh fonctionne normalement.

## Architecture

```
  Page « Volets » ──► API /api/covers ──► port Cover ─┬─► adaptateur HomeKit (aiohomekit) ──► hub VELUX ──► volets
       ▲                                              └─► simulateur (développement, tests)
       └──── WebSocket (positions en direct) ◄── bus ◄── événements CoverChanged
```

- **Port `Cover`** (`ports/cover.py`) : lister les volets, demander une position, être prévenu des changements.
- **Adaptateur HomeKit** (`adapters/velux/`) : seul endroit qui connaît HomeKit.
- **Simulateur** : 8 volets fictifs, comme le simulateur TIC, pour développer et tester sans matériel.

## Critères d'acceptation (VLX)

| ID | Critère |
|---|---|
| VLX-01 | Le port `Cover` donne, pour chaque volet : un identifiant stable, son nom affiché, sa position réelle (0 = fermé, 100 = ouvert), sa position voulue, son état (immobile, en mouvement) et sa disponibilité. Il permet de demander une position entière de 0 à 100. Chaque changement est publié sur le bus (événement `CoverChanged`). |
| VLX-02 | L'adaptateur HomeKit se connecte au hub avec l'appairage enregistré, à l'**adresse mémorisée lors de l'appairage** : le conteneur reste sur le réseau Docker habituel, sans réseau `host` ni port publié. Il s'abonne aux notifications de position réelle, de position voulue et d'état de chaque volet. Il relit aussi toutes les positions toutes les 5 minutes, au cas où une notification se perdrait. Si la connexion tombe, il se reconnecte seul, avec des essais de plus en plus espacés (jusqu'à 5 minutes). |
| VLX-03 | Chaque volet est identifié par le **numéro de série** que donne le hub, et non par son numéro d'ordre, que le hub peut changer s'il renumérote ses volets. La configuration associe chaque numéro de série à un nom affiché. Un volet absent de la configuration s'affiche « Volet n°N » et un message le signale une fois dans le journal. |
| VLX-04 | Une commande ou une lecture qui échoue pour une raison passagère (hub momentanément injoignable, réponse « impossible de communiquer ») est **retentée 3 fois, à 2 secondes d'intervalle**, avant d'être signalée comme un échec. Une commande vers la position déjà demandée n'est pas renvoyée au hub : cela épargne la batterie des volets solaires. |
| VLX-05 | `GET /api/covers` donne la liste des volets et leur état. `PUT /api/covers/{id}` avec `{"position": 0..100}` demande une position : réponse 202. `POST /api/covers/close-all` ferme tous les volets (202, ou 503 avec les noms des volets qui n'ont pas répondu). Un volet inconnu donne 404, une position invalide 422, un hub injoignable 503, des volets non configurés 404. Ces appels exigent l'authentification de la spec 005 ; une commande envoyée depuis un autre site (en-tête `Origin` différent) est refusée (403). Chaque commande est journalisée avec l'adresse mail de la personne, le volet et la position demandée. |
| VLX-06 | La page a une section « Volets », visible seulement si les volets sont configurés. Pour chaque volet : son nom, sa position en clair (« Fermé », « Ouvert à 40 % », « Ouvert », « En mouvement… », « Injoignable »), un bouton « Ouvrir », un bouton « Fermer » et un réglage de la position par pas de 10 %. La commande ne part qu'au relâchement du réglage. Un bouton « Tout fermer » ferme les 8 volets. Les positions se mettent à jour en direct par le WebSocket existant. |
| VLX-07 | Avec `velux.mode: simulator`, Fluzh utilise 8 volets fictifs qui mettent 30 secondes pour une course complète. Le simulateur peut produire des échecs passagers pour les tests (VLX-04). Aucun accès réseau. |
| VLX-08 | `fluzh velux-pair` appaire Fluzh au hub (lancée avec le réseau de l'hôte, pour trouver le hub par mDNS). Le code de l'étiquette est lu sur l'entrée standard : jamais en argument, jamais journalisé. La commande refuse d'écraser un appairage existant. Elle enregistre les clés dans `/data/velux/pairing.json` (droits 600), puis les relit avant d'annoncer la réussite. `fluzh velux-unpair` retire l'appairage, côté hub et côté Fluzh, pour pouvoir rendre le hub à l'app Maison. L'appairage du test V1 est repris tel quel lors du déploiement, sans nouvel appairage. |
| VLX-09 | **Jamais indispensable** (EX-3). Sans section `velux`, ou sans appairage, la section « Volets » n'apparaît pas et un message clair est journalisé ; Fluzh démarre normalement. Si le hub est injoignable, le reste de Fluzh (mesures, historique, alertes) n'est pas touché. |
| VLX-10 | En 0.8.0, Fluzh **ne bouge jamais un volet de lui-même** : seules les commandes d'une personne (VLX-05) déplacent un volet. |
| VLX-11 | Vérification manuelle : depuis un iPhone en 4G, ouvrir puis fermer un volet ; un mouvement fait à la télécommande apparaît sur la page en moins de 10 secondes ; le volet n°9 (déduit en V1) est confirmé en journée ; après 7 jours, l'appairage tient toujours. **Validé le 2026-12-10** (0.8.0) : ouverture et fermeture en 4G, mouvement à la télécommande suivi sur la page, volet n°9 confirmé (Chambre Selma). **Reste** : la tenue de l'appairage sur 7 jours, à contrôler le 2026-12-16. |

## Configuration

```yaml
velux:
  mode: homekit            # ou simulator
  # pairing_file: /data/velux/pairing.json   (valeur par défaut)
  volets:
    "<numéro de série>": "<nom affiché>"     # 8 lignes, dans la configuration du Pi seulement
```

Les numéros de série, les noms des volets, l'identifiant HomeKit du hub et le fichier d'appairage restent sur le Pi, **jamais dans le dépôt**. Le fichier d'appairage n'est pas dans les sauvegardes. S'il est perdu, on réinitialise HomeKit sur le hub et on relance `fluzh velux-pair` (voir l'[étude, §7](../etudes/velux.md#7-risques-et-résultats-du-test-de-connexion-v1-2026-12-09)).

## Mise en service (guide de déploiement)

1. Réserver l'adresse IP du hub dans la box (bail fixe), pour que l'adresse mémorisée reste valable.
2. Copier l'appairage du test V1 dans `data/velux/pairing.json` (droits 600, propriétaire `fluzh`).
3. Ajouter la section `velux` à `fluzh.yaml`, puis déployer.

## Hors périmètre

- Automatismes, météo, calendrier, profils de pièce, quota de mouvements : V3 et V4.
- Rendre les volets à l'app Maison et à Siri en faisant de Fluzh un appareil HomeKit.
- Groupes de volets autres que « Tout fermer », scénarios, programmation horaire.
- Droits différents selon les personnes (décidé : tout le monde pilote tous les volets).
