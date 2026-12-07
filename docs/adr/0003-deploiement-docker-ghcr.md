# 0003 — Déploiement Docker sur le Pi, images sur GHCR

**Statut** : acceptée — 2026-12-07

## Contexte
Le Raspberry Pi est sur le WiFi domestique, derrière la box : GitHub ne peut pas s'y connecter. Il faut des déploiements reproductibles, et pouvoir revenir à la version précédente.

## Décision
- La CI construit une **image Docker multi-architecture** (amd64 et arm64) à chaque tag `vX.Y.Z` et la publie sur **GitHub Container Registry**.
- Sur le Pi, l'application tourne avec **docker compose** (`deploy/docker-compose.yml`). La configuration et les données sont montées en volumes.
- **Le Pi tire les mises à jour** : depuis le poste de dev, une commande (SSH + `docker compose pull && up -d` + vérification de `/health`). Plus tard, éventuellement Watchtower ou un runner GitHub auto-hébergé.
- Retour arrière : fixer l'étiquette d'image précédente dans `.env` puis relancer `docker compose up -d`.

## Conséquences
- Il faut Docker sur le Pi. Les ports série (clé TIC) sont transmis au conteneur avec `devices:`.
- Aucun port entrant à ouvrir sur la box.
