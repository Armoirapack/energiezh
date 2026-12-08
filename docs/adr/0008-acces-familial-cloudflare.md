# 0008 — Accès familial par fluzh.fr : Cloudflare Tunnel et Cloudflare Access

**Statut** : acceptée — 2026-12-08. **Remplace** l'[ADR 0006](0006-acces-distant-tailscale.md).

## Contexte
Avec Tailscale (ADR 0006), chaque appareil doit installer une application VPN et rejoindre le réseau privé. En pratique, la famille n'y arrive pas : le téléphone de la conjointe de l'utilisateur n'accède pas au site.

Le besoin, tel que l'utilisateur l'a validé :
- consulter **tout le tableau de bord** depuis l'extérieur, à l'adresse **https://fluzh.fr** ;
- **seuls les membres de la famille** y accèdent, et ils ont tous les mêmes droits ;
- ces données touchent à la **vie privée** (habitudes, absences) : elles doivent être protégées ;
- aucune application ni aucun VPN à installer.

Les données restent dans la maison (liaison TIC, Deye sur le réseau local) : il faut donc un passage sécurisé entre Internet et le Pi.

Options étudiées :

| Option | Verdict |
|---|---|
| Redirection de `fluzh.fr` vers Tailscale Funnel | Rejetée : le site devient public, l'adresse ts.net s'affiche et il faudrait écrire toute l'authentification |
| Port ouvert sur la box et DynHost OVH | Rejetée : le Pi serait exposé à tout Internet |
| Hébergement mutualisé OVH | Ne convient pas : il ne peut pas joindre le Pi |
| VPS OVH avec tunnel WireGuard et portail de connexion | Possible : le trafic ne passe que par notre serveur, mais il coûte 5 à 8 € par mois, et les mises à jour de sécurité d'un serveur public seraient à la charge de l'utilisateur. Écartée **pour l'instant** |
| **Cloudflare Tunnel et Cloudflare Access** | **Retenue** |

## Décision
- **Domaine** : `fluzh.fr`, acheté chez OVH (le registraire). Sa **gestion DNS est confiée à Cloudflare** (offre gratuite), en changeant les serveurs DNS dans l'espace OVH.
- **Tunnel** : un conteneur `cloudflared` sur le Pi, ajouté au `docker-compose.yml`, ouvre une connexion **sortante** vers Cloudflare. Rien n'est ouvert sur la box.
- **Porte d'entrée** : une application **Cloudflare Access** protège tout `fluzh.fr`. On y entre seulement avec une adresse mail de la liste autorisée, au choix par **code à usage unique reçu par mail** ou par **compte Google**. La session dure 30 jours.
- **Défense en profondeur** : Fluzh ne se repose pas seulement sur Cloudflare. Il **vérifie lui-même** le jeton signé par Access (`Cf-Access-Jwt-Assertion` : signature, audience, expiration) et contrôle que l'adresse mail fait partie de sa propre liste. Sans jeton valide : refus (403).
- **Plus d'accès direct sur le réseau local** : le port 8000 n'est plus publié sur le WiFi. Même à la maison, on passe par `https://fluzh.fr`.

## Conséquences
- **Cloudflare est un tiers de confiance** : il déchiffre le trafic sur ses serveurs avant de le transmettre au Pi. L'utilisateur l'a accepté en connaissance de cause le 2026-12-08. Pour limiter ce qui passe par Cloudflare : pas de cache des pages ni des données, pas de statistiques de visite Cloudflare, pas d'« Always Online ».
- **On peut changer de solution** : comme Fluzh vérifie lui-même l'identité, passer plus tard à un VPS (avec un autre portail) ne touchera que l'adaptateur d'authentification, et rien d'autre dans l'application.
- La sécurité d'un compte dépend de celle de sa **boîte mail ou de son compte Google**. On le dit à la famille.
- Pour ajouter un membre de la famille, il faut mettre son adresse **à deux endroits** : la règle Access chez Cloudflare et `auth.allowed_emails` dans la configuration du Pi. Aucune adresse ne va dans le dépôt.
- **Panne d'Internet** : le site n'est plus visible, mais les mesures et l'historique continuent d'être enregistrés. On administre alors le Pi en SSH, depuis la maison.
- L'identité de la personne connectée (son adresse mail) sera disponible pour le futur pilotage des volets : on pourra y ajouter des droits.
- L'administration à distance du Pi (SSH depuis l'extérieur) n'est plus possible : Tailscale est retiré entièrement.
- Le jeton du tunnel est un secret : il est rangé dans `.env` sur le Pi, jamais dans le dépôt.
