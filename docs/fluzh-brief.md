# Brief : renommage Energiezh → Fluzh, puis domaine et hébergement

> Document de passation, rédigé le 08/12/2026 à partir d'une discussion avec Claude.
> But : permettre à Claude Code (dans VS Code, sur le dépôt `energiezh`) de **définir puis exécuter les actions** sur deux sujets, **dans cet ordre** :
> 1. renommer le projet en **Fluzh** ;
> 2. mettre en place le domaine `fluzh.fr` et l'hébergement.
>
> **Avant toute action**, proposer un plan détaillé à l'utilisateur et attendre son accord. Ne rien pousser, ne rien renommer sur GitHub et ne rien acheter sans un « oui » explicite.

---

## 1. Contexte

- **Projet :** outil de collecte, d'analyse et d'optimisation des flux énergétiques de la maison (solaire, injection, recharge de VE, météo…).
- **État actuel (v0.1.0) :** application Python (gérée avec `uv`, Python 3.12) qui tourne sur un **Raspberry Pi**. Elle lit le compteur **Linky** par la sortie TIC (PiTInfo) et l'onduleur **Deye**, et affiche les valeurs en temps réel sur `http://127.0.0.1:8000`.
- **Dépôt :** https://github.com/Armoirapack/energiezh, développé en local sous VS Code avec Claude Code.
- **Accès à distance aujourd'hui :** le site du Pi est exposé via **Tailscale**. Il reste à vérifier s'il l'est par Funnel (public, adresse `*.ts.net`) ou seulement à l'intérieur du tailnet.

## 2. Pourquoi abandonner « Energiezh »

Vérifications faites le 08/12/2026 :

| Point | Constat |
|---|---|
| Domaine `energiezh.fr` | **Pris** depuis 2011 par une entreprise de plomberie et chauffage en Ille-et-Vilaine (nom commercial « ENERGIEZH »), aujourd'hui inactive avec une procédure collective en cours |
| Marque INPI « Energiezh » | **Enregistrée** (FR4459299, classe 35, valable jusqu'en 2028) |
| Entreprises au nom proche | Une EURL **ENERGIEZH** active au Croisty (56), dans le secteur des équipements aérauliques et frigorifiques ; « ENERGIEZH SOLUTIONS » (44) ; « Stêr Energiezh » (35) |

Conclusion : le risque de conflit est trop élevé, d'où le changement de nom.

## 3. Nom retenu : **Fluzh**

**Sens :** *flux* (les flux d'énergie) + *flouze* (l'argent qu'on économise, en argot) + *zh* (le breton).

**Disponibilité vérifiée le 08/12/2026 :**

| Où | Résultat |
|---|---|
| Domaines | `.fr`, `.com`, `.bzh`, `.net`, `.org`, `.eu` et `.io` **libres** ; `.app` et `.dev` pris |
| Marques (Pappers / INPI) | Aucune « Fluzh ». Une seule marque proche, l'européenne « FLUZ FLUZ » (classes 16, 35 et 41, sans rapport ; expiration prévue en 06/2026, renouvellement non vérifié) |
| Entreprises (Pappers) | Aucune « Fluzh » ; trois noms proches de « Fluz » sans rapport apparent |
| GitHub | Aucun dépôt `fluzh` |
| PyPI | Nom `fluzh` libre |

Autres noms écartés : Wattizh (proche de la société « Wattiz Energies », électricien à Marseille), Optimizh (marque « Optimiz » déposée en 2025 dans les classes 37 et 42). Pistes de repli : Heolizh, Tredanig.

À faire hors code, par l'utilisateur : réserver rapidement `fluzh.fr`, `fluzh.com` et `fluzh.bzh` chez OVH. Avant tout usage commercial, faire faire une recherche d'antériorité complète (INPI et EUIPO).

---

## 4. Étape 1 : renommage (à faire en premier)

### Préalables
- [ ] Les modifications en cours sont commitées et poussées.
- [ ] Aucune autre session Claude Code ne modifie le dépôt en même temps.
- [ ] Travailler sur une branche dédiée, par exemple `rename/fluzh`.

### Inventaire à faire d'abord
Lister **toutes** les occurrences avant de modifier quoi que ce soit, en tenant compte de la casse et des variantes :
```sh
git grep -n -i "energiezh"
git ls-files | grep -i energiezh
```
Présenter cet inventaire à l'utilisateur, classé par catégorie, avec le plan de renommage.

### Périmètre attendu
1. **Paquet Python :** le dossier du module (par exemple `src/energiezh/` devient `src/fluzh/`), les imports, et dans `pyproject.toml` le nom du projet, les `scripts` (la commande `energiezh` devient `fluzh`) et les sections de config des outils (mypy, ruff, coverage, pytest).
2. **Tests :** imports, fixtures et chemins.
3. **Configuration :** `deploy/energiezh.example.yaml` devient `deploy/fluzh.example.yaml` ; l'option `--config`, le nom de fichier par défaut, les entrées de `.gitignore` (`energiezh.yaml` devient `fluzh.yaml`) et les variables d'environnement éventuelles (`ENERGIEZH_*` devient `FLUZH_*`).
4. **Déploiement sur le Pi :** unité systemd, scripts et chemins d'installation, s'il y en a.
5. **Interface :** titre de la page, en-têtes, textes affichés.
6. **Documentation :** README (nouveau titre et explication du nom : flux, flouze, breton), `docs/spec/*`, feuille de route et commentaires.
7. **Pas de rétrocompatibilité** sauf si l'utilisateur la demande. On est en v0.1, un renommage net est préférable. À confirmer avec lui.

### Vérifications
```sh
uv sync
uv run pytest --cov
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run fluzh            # démarre et répond sur /health
git grep -n -i "energiezh"   # ne doit plus rien renvoyer, sauf mentions historiques voulues
```

### GitHub et poste local (uniquement après accord explicite)
- Renommer le dépôt : `gh repo rename fluzh --repo Armoirapack/energiezh`. GitHub redirige l'ancienne URL.
- Mettre à jour le remote : `git remote set-url origin https://github.com/Armoirapack/fluzh.git`.
- Ouvrir une PR ou fusionner la branche, au choix de l'utilisateur.

### Reste à la charge de l'utilisateur
- Renommer le dossier local du projet et le rouvrir dans VS Code (supprimer puis recréer `.venv` avec `uv sync`).
- Sur le Raspberry Pi : mettre à jour le remote, faire `git pull`, renommer le fichier de config local `energiezh.yaml` en `fluzh.yaml`, et remplacer l'ancien service par le nouveau (arrêter et désactiver l'ancien, installer et activer le nouveau).

---

## 5. Étape 2 : domaine et hébergement (après le renommage)

### Rappel technique
Les données sont **dans la maison** (câble TIC du Linky, Deye sur le réseau local). Un hébergement distant ne peut pas les lire directement : il faut soit accéder au Pi depuis l'extérieur, soit que le Pi envoie ses données ailleurs.

### Options étudiées

| Option | Principe | Avantages | Inconvénients |
|---|---|---|---|
| **A1. Redirection OVH vers Tailscale Funnel** | Redirection web 301 de `fluzh.fr` vers `https://….ts.net` | Très simple, rien à changer | L'adresse ts.net s'affiche ; un CNAME ne marche pas (le certificat est lié à ts.net, et Funnel ne gère pas, à notre connaissance, les domaines personnalisés) |
| **A2. DNS vers l'IP Tailscale** | Enregistrement A, par exemple `app.fluzh.fr` → `100.x.y.z` | Privé, nom propre | Fonctionne seulement depuis les appareils du tailnet ; HTTPS par challenge DNS (Caddy avec l'API OVH) |
| **A3. Cloudflare Tunnel** | Tunnel sortant depuis le Pi, domaine personnalisé | `fluzh.fr` dans la barre d'adresse, aucun port ouvert | DNS du domaine géré chez Cloudflare (le domaine reste enregistré chez OVH) |
| **A4. Port ouvert sur la box + DynHost OVH** | Exposition directe du Pi | Aucun service tiers | **Déconseillé** : Pi exposé à Internet |
| **B. Le Pi envoie ses données à un serveur OVH** | Le Pi collecte, un VPS affiche le site | Pas de Tailscale, rien d'ouvert chez soi | Il faut un **VPS** (un mutualisé ne fait pas tourner une appli Python en continu), changement d'architecture, maintenance du serveur |
| **C. Mixte (recommandé pour commencer)** | Mutualisé OVH pour un site vitrine sur `fluzh.fr` (présentation, docs, lien GitHub) ; tableau de bord privé sur le Pi via Tailscale (`app.fluzh.fr` ou ts.net) | Simple, bon usage du mutualisé, données privées | Le tableau de bord n'est pas public |

### Points de vigilance
- **Vie privée :** un tableau de bord énergétique public montre les habitudes de consommation et les absences. S'il est exposé, il doit être protégé par une authentification.
- Pas d'informations sensibles dans le dépôt : IP, numéro de série du Deye, clés API OVH ou Cloudflare.

### Questions à poser à l'utilisateur avant d'agir
1. Le site actuel est-il exposé par **Funnel** (public) ou seulement dans le **tailnet** ?
2. Le tableau de bord doit-il être **public** ou **privé** ?
3. L'hébergement OVH déjà en place est-il un **mutualisé** ou un **VPS** ?
4. Faut-il un **site vitrine** pour le projet (présentation, docs) ?
5. Est-il prêt à confier la gestion DNS à Cloudflare (option A3) ?

### Actions possibles côté code, une fois l'option choisie
- Option C : générer le site vitrine (statique, par exemple depuis le README et les docs) et préparer son déploiement sur le mutualisé (FTP/SFTP).
- Options A2 et A3 : fichiers de config Caddy ou `cloudflared`, et documentation de déploiement dans `deploy/`.
- Option B : concevoir l'envoi des données du Pi vers le serveur (API d'ingestion, authentification, file d'attente si la connexion tombe). C'est une évolution importante, qui mérite une spec dans `docs/spec/`.
- Dans tous les cas : ajouter l'authentification au tableau de bord s'il devient accessible hors du réseau local.
