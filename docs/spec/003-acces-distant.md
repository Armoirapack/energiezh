# 003 — Accès depuis l'extérieur et iPhone

| Statut | Mise à jour | Version cible |
|---|---|---|
| Livrée, puis remplacée par la [spec 005](005-acces-familial.md) | 2026-12-08 | 0.3.0 |

## Objectif

Consulter energiezh depuis l'iPhone, à la maison comme ailleurs, et l'installer sur l'écran d'accueil comme une application.

## Solution

- **Tailscale**, un réseau privé entre les appareils de l'utilisateur ([ADR 0006](../adr/0006-acces-distant-tailscale.md)). Rien n'est ouvert sur la box.
- **Adresse HTTPS** fournie par `tailscale serve` : `https://energiezh.<tailnet>.ts.net`, sans numéro de port, avec un certificat valide.
- **Application web installable** : un manifeste, des icônes et des balises pour iOS. Depuis Safari : Partager → « Sur l'écran d'accueil ». L'application s'ouvre en plein écran, sans les barres de Safari.

Installation : [guide de déploiement, § 9](../deploiement-raspberry.md#9-accès-depuis-lextérieur-tailscale).

## Critères d'acceptation (IPH)

| ID | Critère |
|---|---|
| IPH-01 | Les pages déclarent un manifeste (`/static/manifest.json`, affichage `standalone`, départ sur `/`), une icône pour iOS (180 px) et des icônes de 192 et 512 px. |
| IPH-02 | Le temps réel (WebSocket) fonctionne en HTTPS : la page utilise `wss://` quand elle est servie en `https://`. |
| IPH-03 | Vérifié sur l'iPhone, en 4G et WiFi coupé : la page temps réel et l'historique s'affichent par l'adresse Tailscale. |

## Hors périmètre

- **Authentification** : elle n'est pas nécessaire tant qu'energiezh ne fait que de la consultation dans le réseau privé. Elle sera faite avant le pilotage à distance des volets.
- Notifications : étape suivante.
- Fonctionnement hors ligne (service worker).
