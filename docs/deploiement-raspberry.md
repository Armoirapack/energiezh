# Déploiement sur Raspberry Pi

## 1. Préparer le Pi (une seule fois)

1. Avec **Raspberry Pi Imager**, installer **Raspberry Pi OS Lite (64 bits)**. Dans les réglages de l'Imager, définir le nom d'hôte (`energiezh`), l'utilisateur, le **WiFi** et activer **SSH avec clé publique**.
2. Démarrer le Pi, puis **réserver son IP** dans l'application Google Home (Wi-Fi → Paramètres → Paramètres réseau avancés → Réservations d'adresses IP DHCP).
3. Depuis le poste de dev : `ssh <utilisateur>@energiezh.lan`.
4. Installer Docker :
   ```sh
   curl -fsSL https://get.docker.com | sh
   sudo usermod -aG docker $USER   # puis se reconnecter
   ```
5. Préparer le dossier de l'application :
   ```sh
   mkdir -p ~/energiezh/data && cd ~/energiezh
   # copier deploy/docker-compose.yml et deploy/energiezh.example.yaml (renommé energiezh.yaml)
   ```
6. Si l'image GHCR est privée : `docker login ghcr.io`, avec un jeton GitHub ayant le droit `read:packages`.

### Clé TIC : nom de port stable (étape 1)

Créer `/etc/udev/rules.d/99-tic.rules`. Relever les identifiants avec `udevadm info -a /dev/ttyUSB0`, puis écrire par exemple pour une puce FTDI :
```
SUBSYSTEM=="tty", ATTRS{idVendor}=="0403", ATTRS{idProduct}=="6015", SYMLINK+="ttyTIC", MODE="0660", GROUP="dialout"
```
Puis : `sudo udevadm control --reload && sudo udevadm trigger`.

## 2. Publier une version

Sur le poste de dev :
1. Mettre à jour `version` dans `pyproject.toml` et `CHANGELOG.md`, puis faire une PR et la fusionner.
2. `git tag vX.Y.Z && git push origin vX.Y.Z`
3. Le workflow **Release** publie `ghcr.io/<propriétaire>/energiezh:X.Y.Z` et crée la release GitHub.

## 3. Déployer sur le Pi

```sh
ssh <utilisateur>@energiezh.lan 'cd ~/energiezh && docker compose pull && docker compose up -d'
curl http://energiezh.lan:8000/health
```

*À l'étape 1, ces commandes seront regroupées dans `uv run deploy`.*

## 4. Revenir à la version précédente

Dans `~/energiezh/.env` sur le Pi : `ENERGIEZH_VERSION=X.Y.Z` (la version précédente), puis `docker compose up -d`.
