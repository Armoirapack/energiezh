# 0006 — Accès depuis l'extérieur par Tailscale

**Statut** : remplacée par l'[ADR 0008](0008-acces-familial-cloudflare.md) — 2026-12-08 (acceptée le même jour)

## Contexte
On doit pouvoir consulter energiezh depuis l'iPhone, hors de la maison. Plus tard, on doit aussi pouvoir piloter les volets à distance. L'application n'a pas d'authentification, et le Pi est derrière la box Google.

Options étudiées :
- **ouvrir un port sur la box** : le Pi est exposé à tout Internet. Il faudrait l'authentification, un certificat, un nom de domaine dynamique et une surveillance des mises à jour de sécurité. Trop risqué pour un premier accès distant ;
- **tunnel Cloudflare** : rien n'est ouvert sur la box, mais la page reste publique sur Internet, derrière la protection d'accès de Cloudflare. Il faut un nom de domaine ;
- **Tailscale** : un réseau privé chiffré (WireGuard) entre les appareils de l'utilisateur. Gratuit pour un usage personnel. Il fournit un nom (`<machine>.<tailnet>.ts.net`) et un certificat HTTPS valide.

## Décision
**Tailscale**, installé sur le Pi par le dépôt officiel Debian (hors Docker), et sur l'iPhone. Le HTTPS passe par `tailscale serve`, qui relaie `https://energiezh.<tailnet>.ts.net` vers `http://127.0.0.1:8000`. L'expiration de la clé du Pi est désactivée.

## Conséquences
- Rien n'est ouvert sur la box : seuls les appareils du compte Tailscale voient energiezh. Pas d'authentification applicative pour la consultation.
- **Avant tout pilotage à distance (volets), il faudra quand même une authentification** dans energiezh (étude Velux) : un appareil perdu ou partagé ne doit pas suffire pour commander la maison.
- Un nouvel appareil (Mac, autre téléphone) doit installer Tailscale avec le même compte.
- energiezh ne dépend pas de Tailscale : sur le WiFi de la maison, `http://energiezh.local:8000` fonctionne toujours, même si Tailscale est en panne.
- Le nom du tailnet est propre à l'installation : il ne figure pas dans le dépôt.
