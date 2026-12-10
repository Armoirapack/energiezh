# Décisions d'architecture (ADR)

Une décision structurante = un fichier `NNNN-titre.md`, jamais modifié sur le fond une fois acceptée. Pour changer d'avis, on écrit un nouvel ADR qui *remplace* l'ancien.

| # | Décision | Statut |
|---|---|---|
| [0001](0001-python-et-outillage.md) | Python 3.12 et outillage uv / ruff / mypy / pytest | Acceptée |
| [0002](0002-architecture-ports-adaptateurs.md) | Architecture ports et adaptateurs avec bus d'événements | Acceptée |
| [0003](0003-deploiement-docker-ghcr.md) | Déploiement Docker sur le Pi, images sur GHCR, mise à jour tirée par le Pi | Acceptée |
| [0004](0004-deye-solarman-local.md) | Lecture locale de l'onduleur Deye par Solarman V5 | Acceptée |
| [0005](0005-pitinfo.md) | Lecture TIC par une carte PiTInfo sur le GPIO du Pi 3 B+ | Acceptée |
| [0006](0006-acces-distant-tailscale.md) | Accès depuis l'extérieur par Tailscale (réseau privé, HTTPS par `tailscale serve`) | Remplacée par 0008 |
| [0007](0007-nom-fluzh.md) | Le projet s'appelle Fluzh (renommage net, sans rétrocompatibilité) | Acceptée |
| [0008](0008-acces-familial-cloudflare.md) | Accès familial par fluzh.fr : Cloudflare Tunnel et Access, identité vérifiée aussi par l'application | Acceptée |
| [0009](0009-notifications-web-push.md) | Notifications web (Web Push) à la place de ntfy | Acceptée |
| [0010](0010-velux-homekit-local.md) | Volets Velux pilotés en HomeKit local (aiohomekit), sans cloud | Acceptée |
| [0011](0011-reglages-dans-la-base.md) | Réglages d'usage dans la base, modifiables depuis l'interface ; technique et sécurité dans `fluzh.yaml` | Acceptée |
