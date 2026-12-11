# 000 — Vision et feuille de route

| Statut | Mise à jour |
|---|---|
| Validée (feuille de route revue le 2026-12-08) | 2026-12-08 |

## Vision

fluzh est le **cerveau énergétique de la maison**. Il observe la consommation, l'injection et la production solaire. Il conseille, puis à terme pilote les équipements, pour maximiser l'autoconsommation.

## Installation concernée

| Élément | Détail |
|---|---|
| Compteur | Linky, lu par sa sortie TIC avec une carte PiTInfo V1.3 sur le GPIO du Pi. **Actuellement en mode historique** (constaté le 2026-12-07) : il faudra demander le passage en mode standard pour obtenir l'injection |
| Onduleur | Micro-onduleur Deye SUN-M200G4-EU-Q0 (2 kW, 4 panneaux), module WiFi Solarman intégré |
| Serveur | Raspberry Pi 3 Model B+, connecté en WiFi au réseau domestique |
| Client | Navigateur et application de l'écran d'accueil (iPhone, Android), pour chaque membre de la famille, sur https://fluzh.fr |

## Cas d'usage

| # | Cas d'usage | Étape |
|---|---|---|
| UC1 | Voir en temps réel la consommation, l'injection et la production | 1 |
| UC2 | Statistiques journalières, mensuelles et annuelles (consommation, injection, production, autoconsommation) | 2 |
| UC3 | Être notifié quand j'injecte, pour lancer lave-linge, four ou charge du VE | 3 |
| UC4 | Être prévenu à l'avance, d'après la météo, des bons créneaux pour programmer VE, lave-linge, lave-vaisselle | 4 |
| UC5 | Consulter et recevoir les notifications sur iPhone, hors de la maison, pour chaque membre de la famille et pour eux seuls | 3, 6, 7 |
| UC6 | Piloter les volets roulants Velux : automatismes chaleur, soleil, nuit, intempéries, et pilotage manuel à distance | 6 |
| UC7 | Piloter la charge du VE ; intégrer d'autres capteurs (soleil, température…) | 7 |

## Grandeurs dérivées

- **Autoconsommation** = production − injection
- **Consommation de la maison** = soutirage + production − injection

## Feuille de route

| Étape | Contenu | Spec | Version |
|---|---|---|---|
| 0. Socle | Dépôt, outillage, CI (Linux et Windows bloquants, macOS chaque nuit), release Docker, specs, ADR | [SOC](#critères-du-socle-soc) | 0.0.x |
| 1. Temps réel | Production Deye réelle + Linky (simulé en attendant la clé TIC, puis réel), page web en direct | [001](001-temps-reel.md) | 0.1.0 |
| 2. Historique | Stockage SQLite, cumuls jour/mois/année à partir des index, graphiques | [002](002-historique.md) : livrée | 0.2.0, 0.2.1 |
| 3. Accès distant et iPhone | Tailscale, HTTPS, application installable sur l'écran d'accueil | [003](003-acces-distant.md) : livrée, remplacée par 005 | 0.3.0 |
| 4. Alertes | Moteur de règles, notifications (ntfy jusqu'à 0.6.0) | [004](004-alertes.md) : livrée | 0.4.0 |
| 5. Renommage | fluzh devient Fluzh, migration du Pi | [ADR 0007](../adr/0007-nom-fluzh.md), [brief](../fluzh-brief.md) | 0.5.0 |
| 6. Accès familial | https://fluzh.fr, Cloudflare Tunnel et Access, identité vérifiée par l'application, retrait de Tailscale | [005](005-acces-familial.md) : livrée | 0.6.0 |
| 7. Notifications web | Web Push à la place de ntfy, activées par chacun s'il le souhaite | [006](006-notifications-web.md) : livrée | 0.7.0 |
| 8. Volets Velux | Pilotage HomeKit local du hub VELUX ACTIVE, page de contrôle, météo (Open-Meteo), calendrier (week-ends, vacances de la zone B), automatismes en mode conseil puis actif | [étude](../etudes/velux.md) ; [007](007-volets-pilotage-manuel.md) pilotage manuel : déployée ; [008](008-reglages.md) réglages depuis l'interface : livrée ; [009](009-volets-mode-conseil.md) mode conseil : réalisée, en observation ; [012](012-volets-mode-actif.md) mode actif volet par volet : proposée ; [011](011-pluie-dans-l-heure.md) pluie dans l'heure (Météo-France) : réalisée | 0.8.0 ; 0.9.0 ; 0.10.0 ; 0.13.0 ; 0.14.0 |
| 9. Prévisions | Prévision de production et de consommation (habitudes, température), conseils la veille et à J+2 ou J+3, bilans en euros. Réutilise la météo de l'étape 8 | [étude](../etudes/previsions-et-simulations.md) ; [010](010-previsions-production-et-euros.md) production et euros ; 013 consommation et conseils, à écrire | 0.12.0 ; 0.15.0 |
| 10. Pilotage maison | Bus MQTT, capteurs, borne VE (OCPP) | à écrire | 1.x |

## Critères du socle (SOC)

| ID | Critère |
|---|---|
| SOC-01 | `GET /health` répond `200` avec `{"status": "ok", "version": "<version>"}`. |
| SOC-02 | La configuration se lit dans un fichier YAML (option `--config` ou variable `FLUZH_CONFIG`). Sans fichier, les valeurs par défaut s'appliquent. Toute clé inconnue ou valeur invalide est refusée avec un message clair. |
| SOC-03 | `fluzh` démarre le serveur web sur l'hôte et le port configurés. Une configuration invalide arrête le programme avec le code retour 2. |
| SOC-04 | La CI vérifie lint, formatage, typage et tests (couverture ≥ 80 %) sur Linux et Windows à chaque pull request et à chaque version, et construit l'image Docker arm64. Les tests sous macOS tournent **chaque nuit** et à la demande, sans bloquer (décidé le 2026-12-10 : Fluzh tourne sous Linux, et les machines macOS de GitHub sont parfois indisponibles). |
| SOC-05 | Un tag `vX.Y.Z` publie l'image `ghcr.io/<propriétaire>/fluzh:X.Y.Z` (amd64 + arm64) et une release GitHub. Le tag doit correspondre à la version de `pyproject.toml`. |
