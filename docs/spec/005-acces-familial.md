# 005 — Accès familial par fluzh.fr

| Statut | Mise à jour | Version cible |
|---|---|---|
| Livrée | 2026-12-09 | 0.6.0 |

Remplace la [spec 003](003-acces-distant.md) (Tailscale). Décision : [ADR 0008](../adr/0008-acces-familial-cloudflare.md).

## Objectif

Chaque membre de la famille consulte **tout le tableau de bord** (temps réel et historique) sur **https://fluzh.fr**, depuis n'importe où, sans application ni VPN. Personne d'autre ne peut y accéder, ni depuis Internet ni depuis le WiFi de la maison.

## Parcours d'un membre de la famille

1. Il ouvre `https://fluzh.fr` dans Safari (ou Chrome).
2. La page de connexion Cloudflare s'affiche. Il choisit « Se connecter avec Google », ou il tape son adresse mail et reçoit un code à 6 chiffres.
3. Il arrive sur Fluzh. Il ajoute le site à l'écran d'accueil (Partager → « Sur l'écran d'accueil »).
4. Pendant 30 jours, l'application s'ouvre sans redemander la connexion.

Une adresse qui n'est pas dans la liste ne reçoit pas de code et n'entre pas.

## Architecture

```
Téléphone ──HTTPS──► Cloudflare (fluzh.fr)
                       ├─ Access : adresse mail autorisée ? (Google ou code par mail)
                       └─ tunnel ◄── connexion sortante ── cloudflared (conteneur, Pi)
                                                               │ réseau Docker interne
                                                               ▼
                                                    fluzh :8000 ── vérifie le jeton Access
```

- `cloudflared` et `fluzh` sont dans le même `docker-compose.yml`. **Aucun port n'est publié** : Fluzh n'est joignable que par `cloudflared`, sur le réseau Docker interne. Le script de déploiement lit `/health` depuis l'intérieur du conteneur (`docker exec`).
- Les secrets restent sur le Pi : le jeton du tunnel est dans `~/fluzh/.env`, et la liste des adresses, le domaine d'équipe et l'audience Access sont dans `fluzh.yaml`.

## Critères d'acceptation (FAM)

| ID | Critère |
|---|---|
| FAM-01 | Avec `auth.mode: cloudflare_access`, chaque requête HTTP et chaque connexion WebSocket doit porter un en-tête `Cf-Access-Jwt-Assertion` valide : signature vérifiée avec les clés publiques de l'équipe Access (mises en cache, rechargées si une clé est inconnue), audience égale à `auth.audience`, jeton non expiré. Sinon, la réponse est 403 et la connexion WebSocket est refusée. |
| FAM-02 | L'adresse mail du jeton doit figurer dans `auth.allowed_emails` (sans tenir compte de la casse). Sinon, 403. La liste ne peut pas être vide en mode `cloudflare_access` : la configuration est refusée au démarrage. |
| FAM-03 | `/health` répond sans jeton, mais seulement aux requêtes venant de l'adresse locale **du conteneur** (`127.0.0.1` ou `::1`) : contrôle de santé de Docker et `deploy.py`. Toute autre requête sans jeton valide reçoit 403. |
| FAM-04 | Avec `auth.mode: none` (valeur par défaut, pour le développement), aucun contrôle n'est fait et un avertissement est écrit dans le journal au démarrage. |
| FAM-05 | La page affiche l'adresse de la personne connectée et un lien « Se déconnecter » (`/cdn-cgi/access/logout`). |
| FAM-06 | Toutes les réponses HTTP, refus compris, portent `Cache-Control: no-store`, `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` et `Referrer-Policy: no-referrer`. Ni Cloudflare ni le navigateur ne gardent les données en cache. |
| FAM-07 | `deploy/docker-compose.yml` démarre `cloudflared` (version figée, jeton `CLOUDFLARE_TUNNEL_TOKEN` lu dans `.env`) à côté de `fluzh`, et ne publie aucun port. `scripts/deploy.py` refuse de déployer sans jeton, change seulement la version dans `.env` (droits 600) et lit `/health` dans le conteneur, par SSH. |
| FAM-08 | Vérification manuelle : en 4G, WiFi coupé, le temps réel et l'historique s'affichent sur l'iPhone de l'utilisateur **et** sur celui de sa conjointe, depuis l'application de l'écran d'accueil. |
| FAM-09 | Vérification manuelle : une adresse non autorisée n'entre pas. Sur le WiFi de la maison, `http://<pi>:8000` ne répond plus. Une requête au tunnel sans passer par Access est refusée par Fluzh. |

## Configuration

```yaml
auth:
  mode: cloudflare_access            # none (défaut, développement) | cloudflare_access
  team_domain: <équipe>.cloudflareaccess.com
  audience: <étiquette AUD de l'application Access>
  allowed_emails:                    # les mêmes que dans la règle Access
    - <adresse 1>
    - <adresse 2>
```

## Réglages chez Cloudflare (documentés dans le guide de déploiement)

- Offre gratuite, zone `fluzh.fr`. Les serveurs DNS sont changés chez OVH.
- Tunnel `fluzh` : nom public `fluzh.fr`, service `http://fluzh:8000`.
- Application Access « Fluzh » sur `fluzh.fr` (tout le site) : connexion par code à usage unique et par Google, session de 30 jours, une règle *Allow* avec la liste des adresses de la famille.
- Règle de cache *Bypass* sur tout `fluzh.fr`. Web Analytics et « Always Online » désactivés.

## Nettoyage

FAM-08 validé le 2026-12-09 sur les deux iPhone. FAM-09 : port local fermé et redirection vers Access vérifiés le même jour. Une fois FAM-08 validé : retirer Tailscale (fait le 2026-12-09 sur le Pi) et l'ancien accès local. La liste complète est dans [migration-fluzh.md](../migration-fluzh.md).

## Hors périmètre

- Droits différents selon les personnes : ils seront décidés avec le pilotage des volets.
- Site vitrine public : on pourra l'ajouter plus tard, sur une autre adresse.
- Fonctionnement hors ligne.
