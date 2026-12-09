# Passage à Fluzh : nettoyage de l'ancienne installation

Liste de tout ce qui deviendra inutile avec le renommage (ADR 0007), l'accès par fluzh.fr (ADR 0008) et les notifications web (ADR 0009). Le but : **ne laisser traîner aucun compte, aucune application ni aucun fichier obsolète**.

Règle : on ne retire l'ancien **qu'une fois le nouveau vérifié**. Chaque bloc indique à partir de quand le faire.

## A. Après le renommage, version 0.5.0 (migration du Pi vérifiée)

**Attention à l'ordre sur le Pi** : la version 0.5.0 cherche `data/fluzh.sqlite`. Si on la déploie avant d'avoir déménagé et renommé les fichiers, elle démarre avec une base **vide**. Par ailleurs, `scripts/deploy.py` vise par défaut `energie@fluzh.local`, dans le dossier `fluzh`. Ordre à suivre : changer le nom réseau, déménager le dossier et renommer les fichiers (y compris les sauvegardes), installer la nouvelle minuterie, **puis** déployer.

| Où | Quoi | Comment |
|---|---|---|
| GitHub | Dépôt `energiezh` renommé `fluzh` | `gh repo rename`. GitHub redirige l'ancienne adresse, rien d'autre à faire |
| GitHub | Ancienne image `ghcr.io/<propriétaire>/energiezh` | Paquets du compte → `energiezh` → *Delete package*, une fois le Pi passé sur l'image `fluzh` |
| Mac | Remote git | `git remote set-url origin git@github.com:<propriétaire>/fluzh.git` |
| Mac | Dossier `~/workspaces/energiezh` | Le renommer en `fluzh`, supprimer `.venv`, puis `uv sync`. Mettre à jour le fichier d'espace de travail VS Code |
| Pi | Dossier `~/energiezh` | Arrêter le conteneur, déménager vers `~/fluzh`, renommer `energiezh.yaml` → `fluzh.yaml` et `data/energiezh.sqlite` → `data/fluzh.sqlite` (avec ses fichiers `-wal` et `-shm` s'ils existent) |
| Pi | Anciennes sauvegardes `data/backups/energiezh-*.sqlite.gz` | Les renommer en `fluzh-*.sqlite.gz`, sinon Fluzh ne les voit plus (ménage des 7 copies, alerte de retard) |
| Pi | Ancien conteneur et ancienne image | `docker rm energiezh` s'il existe encore, puis `docker image prune -a` |
| Pi | Minuterie `energiezh-sauvegarde` | `sudo systemctl disable --now energiezh-sauvegarde.timer`, supprimer les fichiers `.service` et `.timer` de `/etc/systemd/system/`, `sudo systemctl daemon-reload`, puis installer `fluzh-sauvegarde` |
| Google Drive | Dossier `energiezh-sauvegardes` | Le garder un mois comme archive, puis le supprimer. Les nouvelles copies vont dans `fluzh-sauvegardes` |
| Pi | Nom réseau `energiezh` (`energiezh.local`, `energiezh.lan`) | `sudo hostnamectl set-hostname fluzh`. Mettre à jour le nom dans la box si une réservation d'adresse le mentionne |
| Mac | Ancienne empreinte SSH | `ssh-keygen -R energiezh.local` et `ssh-keygen -R energiezh.lan` |

## B. Après l'accès par fluzh.fr, version 0.6.0 (FAM-08 validé)

Fait le 2026-12-09 : 0.6.0 déployée, FAM-08 validé, Tailscale retiré du Pi, console Tailscale vidée et compte supprimé.

| Où | Quoi | Comment |
|---|---|---|
| Pi | Relais HTTPS de Tailscale | `sudo tailscale serve reset` |
| Pi | Tailscale | `sudo tailscale logout`, puis `sudo apt-get purge tailscale`, puis supprimer la source apt `/etc/apt/sources.list.d/tailscale.list` et la clé `/usr/share/keyrings/tailscale-archive-keyring.gpg` |
| Console Tailscale | Machines (Pi, iPhone, autres) | *Machines* → chaque machine → *Remove* |
| Console Tailscale | Invitations ou utilisateurs ajoutés pour la famille | *Users* → retirer, et annuler les invitations en attente |
| Console Tailscale | Le compte lui-même | *Settings* → *Delete tailnet*, une fois tout retiré |
| Ton iPhone | Ancienne icône Fluzh (adresse ts.net) sur l'écran d'accueil | Appui long → *Supprimer le signet*, puis réinstaller depuis `https://fluzh.fr` |
| Ton iPhone | Application Tailscale et son profil VPN | Supprimer l'application. Vérifier dans *Réglages → Général → VPN et gestion de l'appareil* qu'aucun profil Tailscale ne reste |
| iPhone de ta femme | Tailscale, s'il a été installé | Comme ci-dessus |
| Dépôt | Section Tailscale du guide de déploiement (§ 9) | Remplacée par la section Cloudflare |

## C. Après les notifications web, version 0.7.0 (WPN-09 validé)

Fait le 2026-12-09 : 0.7.0 déployée, WPN-09 validé, aucune section ntfy sur le Pi, aucune application ntfy installée.

| Où | Quoi | Comment |
|---|---|---|
| Dépôt | Adaptateur ntfy, sa configuration, ses tests, le § 11 du guide | Retirés dans la version 0.7.0 (WPN-10) |
| Pi | Section `notifications.ntfy` de la configuration | Aucune à ce jour (ntfy n'a jamais été configuré). À vérifier quand même |
| Téléphones | Application ntfy, si elle a été installée | Supprimer l'application |
| ntfy.sh | Compte | Aucun n'a été créé. Rien à faire |

## D. Ce qui reste et doit être entretenu

| Où | Quoi |
|---|---|
| OVH | Domaine `fluzh.fr` : renouvellement automatique à activer. Les serveurs DNS pointent vers Cloudflare |
| Cloudflare | Compte (à protéger par la double authentification), zone `fluzh.fr`, tunnel `fluzh`, application Access avec la liste des adresses |
| Pi | `~/fluzh/.env` (jeton du tunnel) et `data/vapid/` (clés des notifications) : à inclure dans la sauvegarde, ou à pouvoir recréer |
| Google Drive | Dossier `fluzh-sauvegardes` |
