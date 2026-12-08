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

## 4. Variante sans Docker (service systemd)

*Utilisée avant la v0.1.0 ; remplacée par Docker (section 4 bis). Utile pour tester du code non publié.*

L'application tourne comme un service système à partir du code copié.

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

## 4 bis. Installation définitive avec Docker (installation actuelle)

Si la variante sans Docker tourne, l'arrêter d'abord : `sudo systemctl disable --now energiezh`.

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

`deploy/docker-compose.yml` donne au conteneur l'accès au port `/dev/ttyAMA0` du PiTInfo, et limite les journaux à 30 Mo. L'image est publique : aucune connexion à GHCR n'est nécessaire.

Le premier lancement se fait comme les mises à jour, depuis le poste de dev (section 6). Le dossier `~/energiezh/` du Pi contient alors :
- `docker-compose.yml` : copié par le script ;
- `.env` : la version déployée ;
- `energiezh.yaml` : la configuration ;
- `data/` : les données.

La page est accessible depuis le réseau domestique : `http://energiezh.lan:8000`.

## 5. Publier une version

Sur le poste de dev :
1. Mettre à jour `version` dans `pyproject.toml` et `CHANGELOG.md`, puis faire une PR et la fusionner.
2. `git tag vX.Y.Z && git push origin vX.Y.Z`
3. Le workflow **Release** publie `ghcr.io/<propriétaire>/energiezh:X.Y.Z` (amd64 et arm64) et crée la release GitHub.

## 6. Déployer une version sur le Pi

Depuis le poste de dev, dans le dossier du projet :
```sh
uv run scripts/deploy.py                   # version indiquée dans pyproject.toml
uv run scripts/deploy.py --version 0.1.0   # une version précise
```

Le script :
1. copie `deploy/docker-compose.yml` sur le Pi ;
2. écrit la version dans `.env` ;
3. télécharge l'image et redémarre le conteneur ;
4. attend que `http://energiezh.local:8000/health` réponde avec la bonne version.

En cas d'échec, il affiche les derniers journaux du conteneur. Options : `--host` (défaut `energie@energiezh.local`) et `--dir` (défaut `energiezh`).

## 7. Revenir à la version précédente

`uv run scripts/deploy.py --version <version précédente>`.

## 8. Commandes utiles sur le Pi

- état : `docker ps` ;
- journaux en direct : `docker logs -f energiezh` ;
- redémarrer : `cd ~/energiezh && docker compose restart`.

## 9. Accès depuis l'extérieur (Tailscale)

Choix expliqué dans l'[ADR 0006](adr/0006-acces-distant-tailscale.md). Une seule fois :

1. **Sur l'iPhone** : installer l'app Tailscale et créer le compte (Apple ou Google).
2. **Sur le Pi**, avec le dépôt officiel Debian :
   ```sh
   . /etc/os-release
   curl -fsSL https://pkgs.tailscale.com/stable/debian/$VERSION_CODENAME.noarmor.gpg | sudo tee /usr/share/keyrings/tailscale-archive-keyring.gpg >/dev/null
   curl -fsSL https://pkgs.tailscale.com/stable/debian/$VERSION_CODENAME.tailscale-keyring.list | sudo tee /etc/apt/sources.list.d/tailscale.list
   sudo apt-get update && sudo apt-get install -y tailscale
   sudo tailscale up --hostname=energiezh   # affiche un lien à ouvrir pour rattacher le Pi au compte
   ```
3. **Dans la console** (https://login.tailscale.com/admin) :
   - Machines → energiezh → … → **Disable key expiry** (sinon, déconnexion au bout de 180 jours) ;
   - DNS → **HTTPS Certificates** → Enable.
4. **Adresse HTTPS** : `sudo tailscale serve --bg 8000`. Au premier lancement, Tailscale donne un lien pour autoriser « Serve » sur le compte. Le réglage est permanent : il survit aux redémarrages et aux mises à jour d'energiezh.
5. **Sur l'iPhone**, dans Safari : `https://energiezh.<tailnet>.ts.net` (le nom exact est donné par `tailscale serve status`), puis Partager → **Sur l'écran d'accueil**.

Vérifier : `tailscale status` (appareils connectés), `tailscale serve status` (relais HTTPS).

## 10. Sauvegarde sur Google Drive

Chaque nuit à 3 h 15, energiezh écrit une copie compressée de sa base dans `~/energiezh/data/backups` (critère HIS-07). À 4 h, le Pi l'envoie sur Google Drive avec rclone, dans le dossier `energiezh-sauvegardes`, et y garde les 7 plus récentes (HIS-08). L'accès de rclone est limité aux fichiers qu'il a créés (`scope=drive.file`).

Mise en place, une seule fois :

1. **rclone sur le Pi** : `sudo apt-get install -y rclone`.
2. **Autorisation Google, depuis un ordinateur avec un navigateur** (le Pi n'en a pas). Installer rclone depuis rclone.org, puis :
   ```sh
   RCLONE_CONFIG=/tmp/rclone-pi.conf rclone config create gdrive drive scope=drive.file
   ssh energie@energiezh.local 'mkdir -p ~/.config/rclone && umask 077 && cat > ~/.config/rclone/rclone.conf' < /tmp/rclone-pi.conf
   rm /tmp/rclone-pi.conf
   ```
   Ce fichier contient la clé d'accès au Drive : il ne doit rester nulle part ailleurs que sur le Pi.
3. **Copie programmée**, depuis la racine du dépôt :
   ```sh
   scp deploy/sauvegarde/energiezh-sauvegarde.sh energie@energiezh.local:energiezh/
   scp deploy/sauvegarde/energiezh-sauvegarde.{service,timer} energie@energiezh.local:/tmp/
   ssh energie@energiezh.local 'sudo mv /tmp/energiezh-sauvegarde.* /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now energiezh-sauvegarde.timer'
   ```

Vérifier :
- copies du Pi : `ls -l ~/energiezh/data/backups` ;
- copies sur le Drive : `rclone lsl gdrive:energiezh-sauvegardes` ;
- dernier envoi : `systemctl status energiezh-sauvegarde` ou `journalctl -u energiezh-sauvegarde` ;
- prochain envoi : `systemctl list-timers energiezh-sauvegarde.timer`.

**Restaurer** (carte SD remplacée, par exemple) : réinstaller le Pi (§ 1 à 4 bis), puis télécharger la dernière copie du Drive. Le conteneur doit être arrêté pendant la restauration :
```sh
cd ~/energiezh && docker compose stop
rclone copy gdrive:energiezh-sauvegardes/energiezh-AAAA-MM-JJ.sqlite.gz /tmp/
gunzip -c /tmp/energiezh-AAAA-MM-JJ.sqlite.gz > data/energiezh.sqlite
rm -f data/energiezh.sqlite-wal data/energiezh.sqlite-shm
docker compose start
```

## 11. Notifications sur le téléphone (ntfy)

Règles et réglages : [spec 004](spec/004-alertes.md).

1. **Choisir un nom de sujet** long et aléatoire. C'est lui qui protège les messages : quiconque le connaît peut les lire.
   ```sh
   python3 -c "import secrets, string; a = string.ascii_letters + string.digits; print('energiezh-' + ''.join(secrets.choice(a) for _ in range(20)))"
   ```
2. **Sur l'iPhone** : installer l'app **ntfy**, puis **+** → coller le nom du sujet (serveur `ntfy.sh` par défaut) → **Subscribe**. Accepter les notifications.
3. **Sur le Pi**, ajouter dans `~/energiezh/energiezh.yaml` :
   ```yaml
   notifications:
     ntfy:
       topic: energiezh-XXXXXXXXXXXXXXXXXXXX
     click_url: https://energiezh.<tailnet>.ts.net
   ```
   puis `cd ~/energiezh && docker compose restart`. La notification « energiezh … a démarré » arrive dans la minute.
4. **Essai à tout moment** : `docker exec energiezh energiezh notify-test`.

## Annexe : clé USB TIC (au lieu du PiTInfo)

Le port s'appelle `/dev/ttyUSB0`. Pour lui donner un nom stable, créer `/etc/udev/rules.d/99-tic.rules` (relever les identifiants avec `udevadm info -a /dev/ttyUSB0`) :
```
SUBSYSTEM=="tty", ATTRS{idVendor}=="0403", ATTRS{idProduct}=="6015", SYMLINK+="ttyTIC", MODE="0660", GROUP="dialout"
```
puis `sudo udevadm control --reload && sudo udevadm trigger`.
