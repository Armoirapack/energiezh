# 0007 — Le projet s'appelle Fluzh

**Statut** : acceptée — 2026-12-08

## Contexte
Le nom « energiezh » est déjà pris : le domaine `energiezh.fr` appartient à une entreprise, la marque « Energiezh » est enregistrée à l'INPI (classe 35), et plusieurs sociétés actives portent un nom proche. Le projet aura un nom de domaine public (ADR 0008) : le risque de conflit devient réel. Détail des vérifications : [brief de renommage](../fluzh-brief.md).

## Décision
Le projet devient **Fluzh** : *flux* (les flux d'énergie), *flouze* (l'argent économisé) et *zh* (le breton). Le nom de domaine est `fluzh.fr`.

Le renommage est **net, sans rétrocompatibilité** (on est en 0.x, avec un seul utilisateur) : paquet Python `fluzh`, commande `fluzh`, configuration `fluzh.yaml`, variables `FLUZH_*`, base `fluzh.sqlite`, image `ghcr.io/<propriétaire>/fluzh`, dépôt GitHub `fluzh`.

## Conséquences
- Version 0.5.0 : renommage seul, sans nouvelle fonctionnalité.
- Le CHANGELOG garde les anciennes versions sous le nom energiezh.
- Sur le Pi, il faut une migration une fois : dossier, base, configuration, minuterie de sauvegarde (voir la spec 005, § Nettoyage).
- L'ancienne image `ghcr.io/<propriétaire>/energiezh` et l'ancien dossier Google Drive sont supprimés une fois la migration vérifiée.
- Avant tout usage commercial, il faudra une recherche d'antériorité complète (INPI et EUIPO).
