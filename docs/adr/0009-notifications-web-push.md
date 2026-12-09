# 0009 — Notifications web (Web Push) à la place de ntfy

**Statut** : acceptée — 2026-12-08. Remplace le canal ntfy de la [spec 004](../spec/004-alertes.md#canal--ntfy).

## Contexte
Avec ntfy, chaque personne doit installer l'application ntfy et s'abonner à un sujet secret. Le contenu passe aussi en clair par le serveur public `ntfy.sh`. Pour la famille, c'est une application de plus et un réglage de plus. À la date de cette décision, ntfy n'était configuré sur aucun appareil.

Avec `https://fluzh.fr` (ADR 0008), Fluzh a une adresse HTTPS stable. Il peut donc envoyer lui-même des **notifications web** à l'application installée sur l'écran d'accueil.

## Décision
- Fluzh envoie ses alertes par **Web Push** (le standard des navigateurs, avec des clés VAPID). Un nouvel adaptateur `Notifier` s'en charge. Le moteur de règles et les règles ne changent pas.
- Les alertes sont **désactivées par défaut**. Chaque personne qui le souhaite les active elle-même, **sur chacun de ses appareils**, en touchant « Activer les alertes » dans l'application installée sur l'écran d'accueil. Précision du 2026-12-09.
- Le contenu de chaque notification est **chiffré de bout en bout** entre le Pi et l'appareil. Apple ou Google ne font que l'acheminer, sans pouvoir le lire. Le Pi les contacte en **sortie** : le tunnel n'est pas utilisé pour l'envoi.
- **ntfy est retiré** (code, configuration, documentation) dans la même version (0.7.0) : il n'a jamais été configuré sur un appareil.

## Conséquences
- Sur iPhone, il faut **iOS 16.4 ou plus récent**, avec Fluzh ajouté à l'écran d'accueil depuis Safari. Sur Android, cela marche dans Chrome, installé ou non.
- La clé privée VAPID est un secret du Pi. Si on la perd, tous les appareils doivent réactiver les alertes.
- Les abonnements (un par appareil) sont gardés dans la base SQLite, avec l'adresse mail de la personne.
- Pas de notifications sur le Mac pour l'instant (possible plus tard, avec le même mécanisme).
