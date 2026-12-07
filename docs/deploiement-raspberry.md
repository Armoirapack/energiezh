# Déploiement sur Raspberry Pi

Matériel de référence : **Raspberry Pi 3 Model B+** (WiFi) et carte **PiTInfo** (Charles Hallard) enfichée sur le connecteur GPIO, reliée aux bornes **I1/I2** du Linky.

## 1. Installer le système

1. Sur le poste de dev, lancer **Raspberry Pi Imager** :
   - appareil : *Raspberry Pi 3* ; système : **Raspberry Pi OS Lite (64-bit)** ;
   - *Modifier les réglages* :
     - nom d'hôte `energiezh` ;
     - utilisateur et mot de passe ;
     - **WiFi** (SSID, mot de passe, pays **FR**) ;
     - fuseau horaire `Europe/Paris` ;
     - onglet *Services* : **activer SSH** avec *authentification par clé publique*.
2. Insérer la carte SD et démarrer le Pi. Après 1 à 2 minutes, il apparaît sur le réseau.
3. **Réserver son IP** dans l'application Google Home : Wi-Fi → Paramètres → Paramètres réseau avancés → Réservations d'adresses IP DHCP → `+` → `energiezh`.
4. Se connecter : `ssh <utilisateur>@energiezh.lan` (ou l'adresse IP réservée).
5. Mettre le système à jour : `sudo apt update && sudo apt full-upgrade -y`.

## 2. Activer le port série pour le PiTInfo

Sur un Pi 3, le Bluetooth occupe le port série matériel fiable (PL011). On le libère pour le PiTInfo.

```sh
# port série matériel : activé ; console sur le port série : désactivée
sudo raspi-config nonint do_serial_hw 0
sudo raspi-config nonint do_serial_cons 1

# Bluetooth désactivé -> /dev/serial0 pointe vers le PL011 (/dev/ttyAMA0)
echo 'dtoverlay=disable-bt' | sudo tee -a /boot/firmware/config.txt
sudo systemctl disable hciuart

# droit d'accès au port série
sudo usermod -aG dialout $USER

sudo poweroff
```

Ensuite :
- **Pi éteint et débranché**, enficher le PiTInfo sur les **broches 1 à 10** du connecteur GPIO : l'extrémité opposée aux ports USB. Respecter le sens indiqué sur la carte. Le PiTInfo utilise la broche 1 (3,3 V), la broche 6 (masse) et la broche 10 (RXD).
- Relier les deux fils aux bornes **I1 et I2** du Linky, sous le cache du bas ; le sens n'a pas d'importance. Une paire de fils téléphoniques convient, même sur plusieurs dizaines de mètres.
- Rallumer le Pi, puis vérifier le port : `ls -l /dev/serial0` doit pointer vers `ttyAMA0`.

## 3. Premier test de la liaison TIC (sans Docker)

Avant la première release sur GitHub, on teste avec le code copié depuis le poste de dev.

Sur le Pi :
```sh
curl -LsSf https://astral.sh/uv/install.sh | sh && source ~/.local/bin/env
```

Sur le poste de dev, depuis le dossier du projet :
```sh
rsync -av --exclude .venv --exclude .git --exclude '*_cache' ./ <utilisateur>@energiezh.lan:~/energiezh-src/
```

Sur le Pi :
```sh
cd ~/energiezh-src
uv run energiezh tic-dump --port /dev/serial0
```

La commande écoute d'abord en mode standard (9600 bauds), puis en mode historique (1200 bauds), et affiche un bilan :
- le **mode TIC** du compteur ; s'il est en historique, il n'y a pas de données d'injection et il faut demander le passage en standard à Enedis via votre fournisseur ;
- si l'**injection** est disponible (`SINSTI`) ;
- le **taux de lignes en erreur**, qui doit être proche de 0 %.

Pour enregistrer des trames réelles, anonymisées, à rejouer sur le poste de dev :
```sh
uv run energiezh tic-dump --port /dev/serial0 --duration 60 --record linky.tic
```

L'application complète peut aussi tourner ainsi : copier `deploy/energiezh.example.yaml` en `energiezh.yaml`, y mettre `source: serial` et `serial_port: /dev/serial0`, puis lancer `uv run energiezh --config energiezh.yaml`.

## 4. Service permanent sans Docker (installation actuelle)

En attendant la première image Docker publiée, l'application tourne comme un service système à partir du code copié.

Sur le Pi :

1. Créer le fichier de configuration `~/energiezh.yaml` : comme `deploy/energiezh.example.yaml`, avec `linky.source: serial`, `serial_port: /dev/serial0` et `mode: auto`.
2. Installer les dépendances : `cd ~/energiezh-src && uv sync --no-dev --frozen`.
3. Créer le service `/etc/systemd/system/energiezh.service` :

```ini
[Unit]
Description=energiezh - gestion energetique de la maison
After=network-online.target
Wants=network-online.target

[Service]
User=energie
WorkingDirectory=/home/energie/energiezh-src
ExecStart=/home/energie/energiezh-src/.venv/bin/energiezh --config /home/energie/energiezh.yaml
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

4. Activer et démarrer le service : `sudo systemctl daemon-reload && sudo systemctl enable --now energiezh`.

Commandes utiles :
- état du service : `systemctl status energiezh` ;
- journal en direct : `journalctl -u energiezh -f` ;
- redémarrer après une mise à jour du code (`rsync` depuis le poste de dev, puis `uv sync --no-dev --frozen` sur le Pi) : `sudo systemctl restart energiezh`.

La page est accessible depuis le réseau domestique : **http://energiezh.local:8000**.

## 4 bis. Installation définitive avec Docker

Arrêter d'abord le service sans Docker : `sudo systemctl disable --now energiezh`.

```sh
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER   # puis se déconnecter / reconnecter
mkdir -p ~/energiezh/data && cd ~/energiezh
# copier deploy/docker-compose.yml, et deploy/energiezh.example.yaml renommé en energiezh.yaml
```

Dans `energiezh.yaml` :
```yaml
web:
  host: 0.0.0.0
linky:
  source: serial
  serial_port: /dev/ttyAMA0
  mode: standard
deye:
  host: <IP du module WiFi Deye>
  logger_serial: <n° de série du module WiFi>
```

Dans `docker-compose.yml`, décommenter `devices` et `group_add` (accès au port `/dev/ttyAMA0`).

Si l'image GHCR est privée : `docker login ghcr.io`, avec un jeton GitHub ayant le droit `read:packages`.

```sh
docker compose up -d
curl http://localhost:8000/health
```

La page est accessible depuis le réseau domestique : `http://energiezh.lan:8000`.

## 5. Publier une version

Sur le poste de dev :
1. Mettre à jour `version` dans `pyproject.toml` et `CHANGELOG.md`, puis faire une PR et la fusionner.
2. `git tag vX.Y.Z && git push origin vX.Y.Z`
3. Le workflow **Release** publie `ghcr.io/<propriétaire>/energiezh:X.Y.Z` (amd64 et arm64) et crée la release GitHub.

## 6. Déployer une nouvelle version sur le Pi

```sh
ssh <utilisateur>@energiezh.lan 'cd ~/energiezh && docker compose pull && docker compose up -d'
curl http://energiezh.lan:8000/health
```

*Ces commandes seront regroupées dans `uv run deploy`.*

## 7. Revenir à la version précédente

Dans `~/energiezh/.env` sur le Pi : `ENERGIEZH_VERSION=X.Y.Z` (la version précédente), puis `docker compose up -d`.

## Annexe : clé USB TIC (au lieu du PiTInfo)

Le port s'appelle `/dev/ttyUSB0`. Pour lui donner un nom stable, créer `/etc/udev/rules.d/99-tic.rules` (relever les identifiants avec `udevadm info -a /dev/ttyUSB0`) :
```
SUBSYSTEM=="tty", ATTRS{idVendor}=="0403", ATTRS{idProduct}=="6015", SYMLINK+="ttyTIC", MODE="0660", GROUP="dialout"
```
puis `sudo udevadm control --reload && sudo udevadm trigger`.
