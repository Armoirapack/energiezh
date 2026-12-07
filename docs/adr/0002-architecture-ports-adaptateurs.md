# 0002 — Architecture ports et adaptateurs avec bus d'événements

**Statut** : acceptée — 2026-12-07

## Contexte
L'outil va grandir : nouvelles sources (capteurs, météo), nouvelles sorties (notifications, pilotage d'équipements). Chaque ajout ne doit pas fragiliser l'existant, et tout doit être testable sans matériel.

## Décision
- **Domaine** (`domain/`) : objets purs (`Measurement`…).
- **Ports** (`ports/`) : interfaces `typing.Protocol`, par exemple `Source` (produit des mesures), `Repository` (stocke et interroge), `Notifier`, `Actuator`.
- **Adaptateurs** (`adapters/`) : implémentations concrètes, choisies par la configuration.
- **Bus d'événements** asynchrone interne (`core/`) : les sources publient des `Measurement`. Le stockage, le web et les règles s'y abonnent sans se connaître.
- Chaque source matérielle a un **double de test** : simulateur ou réponses enregistrées.

## Conséquences
- Ajouter un capteur = écrire un adaptateur et le déclarer dans la config.
- Le bus est d'abord en mémoire (asyncio). Il pourra être relié à MQTT (étape 6) sans toucher aux modules.
