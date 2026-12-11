# Déploiement sur Raspberry Pi

Matériel de référence : **Raspberry Pi 3 Model B+** (WiFi) et carte **PiTInfo** (Charles Hallard) enfichée sur le connecteur GPIO, reliée aux bornes **I1/I2** du Linky.

## 1. Installer le système

1. Sur le poste de dev, lancer **Raspberry Pi Imager** :
   - appareil : *Raspberry Pi 3* ; système : **Raspberry Pi OS Lite (64-bit)** ;
   - *Modifier les réglages* :
     - nom d'hôte `fluzh` ;
     - utilisateur et mot de passe ;
     - **WiFi** (SSID, mot de passe, pays **FR**) ;
     - fuseau horaire `Europe/Paris` ;
     - onglet *Services* : **activer SSH** avec *authentification par clé publique*.
2. Insérer la carte SD et démarrer le Pi. Après 1 à 2 minutes, il apparaît sur le réseau.
3. **Réserver son IP** dans l'application Google Home : Wi-Fi → Paramètres → Paramètres réseau avancés → Réservations d'adresses IP DHCP → `+` → `fluzh`.
4. Se connecter : `ssh <utilisateur>@fluzh.lan` (ou l'adresse IP réservée).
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
rsync -av --exclude .venv --exclude .git --exclude '*_cache' ./ <utilisateur>@fluzh.lan:~/fluzh-src/
```

Sur le Pi :
```sh
cd ~/fluzh-src
uv run fluzh tic-dump --port /dev/serial0
```

La commande écoute d'abord en mode standard (9600 bauds), puis en mode historique (1200 bauds), et affiche un bilan :
- le **mode TIC** du compteur ; s'il est en historique, il n'y a pas de données d'injection et il faut demander le passage en standard à Enedis via votre fournisseur ;
- si l'**injection** est disponible (`SINSTI`) ;
- le **taux de lignes en erreur**, qui doit être proche de 0 %.

Pour enregistrer des trames réelles, anonymisées, à rejouer sur le poste de dev :
```sh
uv run fluzh tic-dump --port /dev/serial0 --duration 60 --record linky.tic
```

L'application complète peut aussi tourner ainsi : copier `deploy/fluzh.example.yaml` en `fluzh.yaml`, y mettre `source: serial` et `serial_port: /dev/serial0`, puis lancer `uv run fluzh --config fluzh.yaml`.

## 4. Variante sans Docker (service systemd)

*Utilisée avant la v0.1.0 ; remplacée par Docker (section 4 bis). Utile pour tester du code non publié.*

L'application tourne comme un service système à partir du code copié.

Sur le Pi :

1. Créer le fichier de configuration `~/fluzh.yaml` : comme `deploy/fluzh.example.yaml`, avec `linky.source: serial`, `serial_port: /dev/serial0` et `mode: auto`.
2. Installer les dépendances : `cd ~/fluzh-src && uv sync --no-dev --frozen`.
3. Créer le service `/etc/systemd/system/fluzh.service` :

```ini
[Unit]
Description=fluzh - gestion energetique de la maison
After=network-online.target
Wants=network-online.target

[Service]
User=energie
WorkingDirectory=/home/energie/fluzh-src
ExecStart=/home/energie/fluzh-src/.venv/bin/fluzh --config /home/energie/fluzh.yaml
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

4. Activer et démarrer le service : `sudo systemctl daemon-reload && sudo systemctl enable --now fluzh`.

Commandes utiles :
- état du service : `systemctl status fluzh` ;
- journal en direct : `journalctl -u fluzh -f` ;
- redémarrer après une mise à jour du code (`rsync` depuis le poste de dev, puis `uv sync --no-dev --frozen` sur le Pi) : `sudo systemctl restart fluzh`.

La page est accessible depuis le réseau domestique : **http://fluzh.local:8000**.

## 4 bis. Installation définitive avec Docker (installation actuelle)

Si la variante sans Docker tourne, l'arrêter d'abord : `sudo systemctl disable --now fluzh`.

```sh
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER   # puis se déconnecter / reconnecter
mkdir -p ~/fluzh/data && cd ~/fluzh
# copier deploy/docker-compose.yml, et deploy/fluzh.example.yaml renommé en fluzh.yaml
```

Dans `fluzh.yaml` :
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

Le premier lancement se fait comme les mises à jour, depuis le poste de dev (section 6). Le dossier `~/fluzh/` du Pi contient alors :
- `docker-compose.yml` : copié par le script ;
- `.env` : la version déployée et le jeton du tunnel Cloudflare (droits 600, jamais dans le dépôt) ;
- `fluzh.yaml` : la configuration ;
- `data/` : les données.

Aucun port n'est publié sur le Pi : on accède à Fluzh par **https://fluzh.fr** (section 9), même depuis la maison.

## 5. Publier une version

Sur le poste de dev :
1. Mettre à jour `version` dans `pyproject.toml` et `CHANGELOG.md`, puis faire une PR et la fusionner.
2. `git tag vX.Y.Z && git push origin vX.Y.Z`
3. Le workflow **Release** publie `ghcr.io/<propriétaire>/fluzh:X.Y.Z` (amd64 et arm64) et crée la release GitHub.

## 6. Déployer une version sur le Pi

Depuis le poste de dev, dans le dossier du projet :
```sh
uv run scripts/deploy.py                   # version indiquée dans pyproject.toml
uv run scripts/deploy.py --version 0.1.0   # une version précise
```

Le script :
1. copie `deploy/docker-compose.yml` sur le Pi ;
2. vérifie que le jeton du tunnel est dans `.env`, puis y change seulement la version ;
3. télécharge les images et redémarre les conteneurs (Fluzh et le tunnel) ;
4. attend que `/health`, lu **à l'intérieur du conteneur** (`docker exec`), réponde avec la bonne version.

En cas d'échec, il affiche les derniers journaux du conteneur. Options : `--host` (défaut `energie@fluzh.local`) et `--dir` (défaut `fluzh`).

## 7. Revenir à la version précédente

`uv run scripts/deploy.py --version <version précédente>`.

## 8. Commandes utiles sur le Pi

- état : `docker ps` ;
- journaux en direct : `docker logs -f fluzh` (tunnel : `docker logs -f fluzh-tunnel`) ;
- santé, sans passer par Internet : `docker exec fluzh python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read())"` ;
- redémarrer : `cd ~/fluzh && docker compose restart`.

## 9. Accès familial par https://fluzh.fr (Cloudflare)

Choix expliqué dans l'[ADR 0008](adr/0008-acces-familial-cloudflare.md), exigences dans la [spec 005](spec/005-acces-familial.md). Le domaine `fluzh.fr` est enregistré chez OVH ; sa gestion DNS est chez Cloudflare (offre gratuite).

### 9.1 Domaine (une seule fois)

1. **Chez OVH**, onglet *Informations générales* de fluzh.fr : DNSSEC **désactivé** (il sera réactivé côté Cloudflare, étape 6).
2. Vérifier que le registre ne publie plus de clé : `dig +short DS fluzh.fr @d.nic.fr` ne doit rien renvoyer.
3. **Chez OVH**, onglet *Serveurs DNS* : remplacer les serveurs OVH par les deux serveurs donnés par Cloudflare (`xxxx.ns.cloudflare.com`).
4. **Chez Cloudflare** : attendre que la zone passe à *Active* (mail de Cloudflare).
5. Supprimer tous les enregistrements importés d'OVH, puis ajouter la protection contre l'usurpation de mails (le domaine n'envoie jamais de mail) :
   - `TXT  fluzh.fr  "v=spf1 -all"`
   - `TXT  _dmarc.fluzh.fr  "v=DMARC1; p=reject; sp=reject; adkim=s; aspf=s"`
6. **DNSSEC** : Cloudflare → *DNS → Settings → Enable DNSSEC*, puis recopier l'enregistrement DS dans l'espace OVH (onglet *DNSSEC* du domaine).
7. **Confidentialité** : *Caching → Cache Rules* : une règle *Bypass cache* pour tout `fluzh.fr` ; Web Analytics et *Always Online* désactivés.

### 9.2 Contrôle d'accès : Cloudflare Access (une seule fois)

Dans **Zero Trust** (équipe `<équipe>.cloudflareaccess.com`, offre Free) :
1. *Integrations → Identity providers* : **One-time PIN** (code par mail) est présent par défaut.
2. **Google** (comptes Gmail) :
   - console Google Cloud, projet `fluzh` : écran de consentement (*Google Auth Platform*), audience **Externe** ;
   - client OAuth **Application Web**, URI de redirection `https://<équipe>.cloudflareaccess.com/cdn-cgi/access/callback` ;
   - Zero Trust → *Add an identity provider* → **Google** : ID client et code secret (Google ne montre le secret qu'une fois : le coller directement, ne le noter nulle part) ;
   - l'application Google reste en mode **Test** (publier exige une page d'accueil et une politique de confidentialité publiques) : chaque compte Gmail de la famille est ajouté dans *Audience → Utilisateurs tests*. Google affiche « application non validée » à la connexion : c'est normal ;
   - vérifier avec le lien *Test* de la ligne Google : « Your connection works! ».
3. *Access → Applications → Add an application → Self-hosted* :
   - nom `Fluzh`, domaine **`fluzh.fr`**, sans chemin (tout le site) ;
   - durée de session : **30 jours** ;
   - méthodes de connexion : One-time PIN (et Google, une fois ajouté) ;
   - règle (*policy*) **Allow** « Famille », *Include → Emails* : les adresses de la famille.
4. Noter l'**Application Audience (AUD) Tag** de l'application : c'est `auth.audience` dans `fluzh.yaml`.

### 9.3 Tunnel (une seule fois)

1. Zero Trust → *Networks → Tunnels → Create a tunnel* → type **Cloudflared**, nom `fluzh`.
2. Choisir l'installation **Docker** et copier le **jeton** (la longue suite après `--token`). C'est un secret.
3. *Public hostname* : domaine `fluzh.fr`, sans sous-domaine ni chemin ; service **`HTTP`**, URL **`fluzh:8000`** (le nom du conteneur, joint par le réseau Docker interne).
4. **Sur le Pi**, ajouter le jeton dans `.env`, sans qu'il apparaisse dans l'historique du terminal :
   ```sh
   cd ~/fluzh
   read -rs JETON && echo "CLOUDFLARE_TUNNEL_TOKEN=$JETON" >> .env && unset JETON && chmod 600 .env
   ```
5. **Sur le Pi**, ajouter dans `fluzh.yaml` :
   ```yaml
   auth:
     mode: cloudflare_access
     team_domain: <équipe>.cloudflareaccess.com
     audience: <AUD de l'application Fluzh>
     allowed_emails:
       - <adresse 1>
       - <adresse 2>
   ```
6. Déployer depuis le poste de dev (section 6). Le tunnel apparaît *Healthy* dans Zero Trust.

### 9.4 Vérifier (FAM-08, FAM-09)

- en 4G, WiFi coupé : `https://fluzh.fr` demande la connexion, puis affiche le temps réel et l'historique ; l'adresse connectée et « Se déconnecter » apparaissent en haut de la page ;
- une adresse hors de la liste ne reçoit pas de code ;
- sur le WiFi : `http://fluzh.local:8000` ne répond plus ;
- sur chaque téléphone : Safari → `https://fluzh.fr` → Partager → **Sur l'écran d'accueil**.

### 9.5 Ajouter ou retirer un membre de la famille

L'adresse est à deux endroits : la règle « Famille » de l'application Access **et** `auth.allowed_emails` dans `fluzh.yaml` (puis `docker compose restart fluzh` sur le Pi). Pour une connexion avec Google, il faut aussi l'ajouter (ou la retirer) dans les **utilisateurs tests** de l'application Google. Pour retirer quelqu'un tout de suite : *Zero Trust → My Team → Users →* la personne → *Revoke session*.

### 9.6 En cas de panne

- **Internet coupé** : le site n'est plus visible, mais les mesures et l'historique continuent d'être enregistrés.
- **Tunnel arrêté** : `docker logs fluzh-tunnel`, puis `cd ~/fluzh && docker compose up -d`.
- **Tout le monde reçoit « Accès refusé »** : les journaux de Fluzh (`docker logs fluzh | grep "Accès refusé"`) donnent la raison (jeton, audience, adresse). Vérifier `auth.audience` et `allowed_emails`.

L'ancien accès par Tailscale (ADR 0006) est retiré : voir [migration-fluzh.md](migration-fluzh.md), partie B.

## 10. Sauvegarde sur Google Drive

Chaque nuit à 3 h 15, fluzh écrit une copie compressée de sa base dans `~/fluzh/data/backups` (critère HIS-07). À 4 h, le Pi l'envoie sur Google Drive avec rclone, dans le dossier `fluzh-sauvegardes`, et y garde les 7 plus récentes (HIS-08). L'accès de rclone est limité aux fichiers qu'il a créés (`scope=drive.file`).

Mise en place, une seule fois :

1. **rclone sur le Pi** : `sudo apt-get install -y rclone`.
2. **Autorisation Google, depuis un ordinateur avec un navigateur** (le Pi n'en a pas). Installer rclone depuis rclone.org, puis :
   ```sh
   RCLONE_CONFIG=/tmp/rclone-pi.conf rclone config create gdrive drive scope=drive.file
   ssh energie@fluzh.local 'mkdir -p ~/.config/rclone && umask 077 && cat > ~/.config/rclone/rclone.conf' < /tmp/rclone-pi.conf
   rm /tmp/rclone-pi.conf
   ```
   Ce fichier contient la clé d'accès au Drive : il ne doit rester nulle part ailleurs que sur le Pi.
3. **Copie programmée**, depuis la racine du dépôt :
   ```sh
   scp deploy/sauvegarde/fluzh-sauvegarde.sh energie@fluzh.local:fluzh/
   scp deploy/sauvegarde/fluzh-sauvegarde.{service,timer} energie@fluzh.local:/tmp/
   ssh energie@fluzh.local 'sudo mv /tmp/fluzh-sauvegarde.* /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now fluzh-sauvegarde.timer'
   ```

Vérifier :
- copies du Pi : `ls -l ~/fluzh/data/backups` ;
- copies sur le Drive : `rclone lsl gdrive:fluzh-sauvegardes` ;
- dernier envoi : `systemctl status fluzh-sauvegarde` ou `journalctl -u fluzh-sauvegarde` ;
- prochain envoi : `systemctl list-timers fluzh-sauvegarde.timer`.

**Restaurer** (carte SD remplacée, par exemple) : réinstaller le Pi (§ 1 à 4 bis), puis télécharger la dernière copie du Drive. Le conteneur doit être arrêté pendant la restauration :
```sh
cd ~/fluzh && docker compose stop
rclone copy gdrive:fluzh-sauvegardes/fluzh-AAAA-MM-JJ.sqlite.gz /tmp/
gunzip -c /tmp/fluzh-AAAA-MM-JJ.sqlite.gz > data/fluzh.sqlite
rm -f data/fluzh.sqlite-wal data/fluzh.sqlite-shm
docker compose start
```

## 11. Alertes sur le téléphone (notifications web)

Règles et réglages : [spec 004](spec/004-alertes.md) ; canal d'envoi : [spec 006](spec/006-notifications-web.md). Les alertes sont **désactivées par défaut** : chaque personne qui le souhaite les active sur ses propres appareils.

1. **Créer les clés** des notifications, une seule fois :
   ```sh
   docker exec fluzh fluzh push-keys
   ```
   Elles sont rangées dans `~/fluzh/data/vapid/` (droits 600). Ne pas les supprimer : de nouvelles clés obligeraient chaque appareil à réactiver les alertes.
2. **Sur le Pi**, ajouter dans `~/fluzh/fluzh.yaml` :
   ```yaml
   notifications:
     webpush:
       contact: mailto:<adresse de l'administrateur>
     click_url: https://fluzh.fr
   ```
   Puis `cd ~/fluzh && docker compose restart`.
3. **Sur chaque iPhone** (iOS 16.4 ou plus récent) : ouvrir Fluzh **depuis son icône de l'écran d'accueil** (pas dans Safari), descendre jusqu'à « Alertes sur cet appareil », toucher **Activer les alertes**, puis **Autoriser**. Une notification « Alertes activées » arrive aussitôt.
4. **Essai à tout moment** : `docker exec fluzh fluzh notify-test` envoie un essai à tous les appareils abonnés.
5. **Arrêter** sur un appareil : bouton **Désactiver les alertes**. Pour tout couper d'un coup, supprimer la section `webpush` et redémarrer.

## 12. Volets Velux (pilotage depuis Fluzh)

Spec : [007](spec/007-volets-pilotage-manuel.md) ; décision : [ADR 0010](adr/0010-velux-homekit-local.md) ; étude et procédure de réinitialisation du hub : [étude Velux, §7](etudes/velux.md#7-risques-et-résultats-du-test-de-connexion-v1-2026-12-09).

1. **Réserver l'adresse IP du hub** dans la box (bail DHCP fixe pour l'appareil « VELUX Gateway ») : Fluzh joint le hub à l'adresse mémorisée lors de l'appairage.
2. **Appairage** (une seule fois). Le hub doit être retiré de l'app Maison. L'appairage cherche le hub par mDNS : il se lance avec le réseau de l'hôte.
   ```sh
   docker run --rm -it --network host -v ~/fluzh/data:/data \
     -v ~/fluzh/fluzh.yaml:/config/fluzh.yaml:ro \
     "$(docker inspect -f '{{.Config.Image}}' fluzh)" fluzh velux-pair
   ```
   Taper le code de l'étiquette du hub (forme `123-45-678`, sous le logo HomeKit). Rien ne s'affiche pendant la saisie. Les clés vont dans `~/fluzh/data/velux/pairing.json` (droits 600). Elles ne sont ni dans le dépôt ni dans les sauvegardes : si on les perd, il faut réinitialiser HomeKit sur le hub et recommencer.
   *Reprise du test V1 :* au lieu d'appairer de nouveau, copier les clés du test :
   ```sh
   install -d -m 700 ~/fluzh/data/velux && install -m 600 ~/velux-test/pairing.json ~/fluzh/data/velux/pairing.json
   ```
3. **Sur le Pi**, ajouter dans `~/fluzh/fluzh.yaml` :
   ```yaml
   velux:
     mode: homekit
     volets:
       "<numéro de série>": "<nom affiché>"   # une ligne par volet, dans l'ordre voulu
   ```
   Les numéros de série apparaissent dans le journal au premier démarrage (`docker logs fluzh | grep velux.volets`). Puis `docker compose restart`.
4. **Vérifier (VLX-11)** : dans Fluzh, la section « Volets » liste les 8 volets ; ouvrir puis fermer un volet depuis un iPhone en 4G ; un mouvement fait à la télécommande apparaît en moins de 10 secondes.
5. **Rendre le hub à l'app Maison** : `docker exec fluzh fluzh velux-unpair`, retirer la section `velux`, redémarrer, puis ajouter le hub dans l'app Maison avec le code de l'étiquette.

En cas de panne de Fluzh, les télécommandes pilotent toujours les volets.

## 13. Réglages depuis Fluzh

Spec : [008](spec/008-reglages.md). Depuis la 0.9.0, les réglages d'usage se font dans la page **Réglages** de Fluzh (lien dans l'en-tête), par toute personne autorisée : noms, profils et interrupteurs des volets, horaires, climat, batterie, alertes. Ils sont gardés dans la base (donc dans la sauvegarde de la nuit), avec l'historique des changements.

- Les valeurs `notifications` (`quiet_start`, `quiet_end`, `surplus_min_w`, `startup`) et `velux.volets` de `fluzh.yaml` servent de valeurs de départ ; une fois changées dans la page, la page l'emporte.
- Restent dans `fluzh.yaml` : adresses autorisées, Cloudflare, onduleur, clés, appairage.
- Après le déploiement de la 0.9.0 : passer les chambres en profil « chambre » dans la page (REG-11).

## 14. Volets en mode conseil

Spec : [009](spec/009-volets-mode-conseil.md). Fluzh note, pour chaque volet, ce qu'il ferait (ouvrir, fermer, attendre) et pourquoi, **sans jamais bouger un volet**. Le journal se lit dans la page « Journal des volets » (lien sous les volets).

1. Ajouter les coordonnées de la maison à `~/fluzh/fluzh.yaml` sur le Pi (jamais dans le dépôt) :
   ```yaml
   location:
     latitude: <latitude>
     longitude: <longitude>
   ```
2. Redémarrer : `cd ~/fluzh && docker compose up -d --force-recreate fluzh`.
3. Le journal de Fluzh doit afficher « Calendrier scolaire à jour » ; la page « Journal des volets » indique l'heure de la dernière météo.

Fluzh envoie à Open-Meteo les coordonnées arrondies à 0,01° (environ 1 km), toutes les 15 minutes, et interroge data.education.gouv.fr une fois par semaine ; rien d'autre ne sort. Pendant une à deux semaines, on compare le journal à ce qu'on aurait voulu, et on ajuste les réglages (CSL-15).

## 15. Prévisions de production et euros

Spec : [010](spec/010-previsions-production-et-euros.md). Rien à installer : il suffit des coordonnées de la maison (section `location`, voir § 14).

1. Page « Réglages », groupe « Panneaux » : vérifier la puissance crête (2 kWc), l'inclinaison (45°), l'orientation (136°) et la puissance maximale de l'onduleur (2 000 W).
2. Groupe « Tarifs » : « Ajouter un tarif », saisir la date de début et le prix du kWh TTC de l'offre en cours (libellé facultatif), puis « Enregistrer les tarifs ». À chaque changement de fournisseur, d'offre ou de taxes, ajouter une ligne : les bilans passés gardent leur prix.
3. Page « Prévisions » : les 4 jours à venir apparaissent dans l'heure. La comparaison « prévu la veille / produit » commence le surlendemain (la prévision est gardée chaque soir à 20 h) ; la correction apprise démarre après 7 jours.
4. Page « Historique » : le bouton **kWh / €** change l'unité ; le choix est retenu sur l'appareil.

Fluzh envoie à Open-Meteo, une fois par heure, les coordonnées arrondies à 0,01°, l'inclinaison et l'orientation des panneaux ; rien d'autre ne sort. Les tarifs restent dans la base du Pi.

## 16. Volets en mode actif, volet par volet

Spec : [012](spec/012-volets-mode-actif.md). Rien à changer dans `fluzh.yaml`.

1. Page « Réglages », groupe « Volets » : choisir **« Actif »** pour le mode des automatismes. Tant qu'aucun volet n'est « Automatique », rien ne bouge.
2. Dans la liste des volets de la même page, allumer **« Automatique »** pour les volets sans enjeu d'abord (salle vidéo, palier, dressing). La décision du moment s'applique dans la minute : un volet allumé en plein jour s'ouvre.
3. Vérifier sur l'accueil la mention « auto », puis le lendemain le journal des volets (« fait par Fluzh »).
4. Après une semaine sans surprise, ajouter le bureau, puis les chambres (ACT-10).
5. En cas de doute : remettre le mode sur « Conseil » ; plus aucun volet ne bouge seul dès la minute suivante.

Si les alertes sont activées sur un téléphone, un volet qui ne répond pas déclenche une notification.

## 17. Pluie dans l'heure (Météo-France)

Spec : [011](spec/011-pluie-dans-l-heure.md). Rien à changer dans `fluzh.yaml` ; il faut seulement la clé du portail des API de Météo-France, un **secret** qui ne va ni dans le dépôt ni dans `fluzh.yaml`.

1. Sur [portail-api.meteofrance.fr](https://portail-api.meteofrance.fr), créer un compte gratuit, puis ouvrir l'API **« AROME Prévision Immédiate Agrégée Fusionnée (PIAF) »** (catégorie « Prévisions ») et cliquer sur « Utiliser ».
2. Choisir **« API Key »**, la durée de validité la plus longue (3 ans), puis « Générer Token ». Copier la clé sans la coller ailleurs.
3. Sur le Pi, la ranger dans le dossier des données, lisible par Fluzh seul ; rien ne s'affiche pendant le collage, c'est voulu :
   ```
   (umask 077; printf 'Collez la clé puis Entrée : '; read -rs K; printf '%s' "$K" > ~/fluzh/data/meteofrance.key; echo; wc -c < ~/fluzh/data/meteofrance.key)
   ```
   Le nombre affiché est la longueur de la clé (environ 1 500 caractères).
4. Redémarrer Fluzh (`docker compose restart fluzh` dans `~/fluzh`, ou un déploiement). Le journal indique « Pluie dans l'heure : clé Météo-France lue, valable jusqu'au … ».
5. Vérifier sur l'accueil la ligne « pluie dans l'heure » avec la mention « radar Météo-France », dans les 5 minutes.

Sans clé, Fluzh continue avec la prévision Open-Meteo au quart d'heure. Un mois avant l'expiration de la clé, l'accueil rappelle de la renouveler : refaire les étapes 2 à 4.

## Annexe : clé USB TIC (au lieu du PiTInfo)

Le port s'appelle `/dev/ttyUSB0`. Pour lui donner un nom stable, créer `/etc/udev/rules.d/99-tic.rules` (relever les identifiants avec `udevadm info -a /dev/ttyUSB0`) :
```
SUBSYSTEM=="tty", ATTRS{idVendor}=="0403", ATTRS{idProduct}=="6015", SYMLINK+="ttyTIC", MODE="0660", GROUP="dialout"
```
puis `sudo udevadm control --reload && sudo udevadm trigger`.
