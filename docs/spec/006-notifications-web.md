# 006 — Notifications web

| Statut | Mise à jour | Version cible |
|---|---|---|
| À relire | 2026-12-08 | 0.7.0 |

Remplace le canal ntfy de la [spec 004](004-alertes.md). Décision : [ADR 0009](../adr/0009-notifications-web-push.md). Prérequis : [spec 005](005-acces-familial.md) (fluzh.fr en HTTPS).

## Objectif

Chaque membre de la famille reçoit les alertes de Fluzh sur son téléphone **sans application à installer** : il les active une fois, dans l'application Fluzh de son écran d'accueil. Le moteur de règles, les règles et les heures calmes de la spec 004 ne changent pas.

## Parcours

1. Dans l'application Fluzh (installée sur l'écran d'accueil), on touche « Activer les alertes ».
2. Le téléphone demande l'autorisation. On répond « Autoriser ».
3. Une notification d'essai arrive. Toucher une notification ouvre Fluzh.
4. « Désactiver les alertes » arrête les envois vers cet appareil.

## Critères d'acceptation (WPN)

| ID | Critère |
|---|---|
| WPN-01 | La page enregistre un service worker `/sw.js` (portée `/`). Il ne gère que l'affichage des notifications et le toucher (ouverture de Fluzh). Il ne met **rien en cache**. |
| WPN-02 | Le bouton « Activer les alertes » n'apparaît que si le navigateur gère les notifications web. Sur un iPhone, quand Fluzh est ouvert dans Safari et pas depuis l'écran d'accueil, un message explique qu'il faut d'abord l'ajouter à l'écran d'accueil. La demande d'autorisation ne part que d'un toucher sur le bouton. |
| WPN-03 | `POST /api/push/subscriptions` enregistre l'abonnement de l'appareil (adresse du service d'envoi et clés) avec l'adresse mail de la personne connectée. `DELETE` le supprime. Ces deux appels exigent l'authentification de la spec 005. `GET /api/push/key` donne la clé publique VAPID. |
| WPN-04 | L'adaptateur `WebPushNotifier` (port `Notifier`) envoie chaque notification, chiffrée (RFC 8291), à tous les abonnements. La priorité donne l'urgence (`high` pour les priorités 4 et 5, `normal` sinon). Durée de vie : 12 h. |
| WPN-05 | Un abonnement que le service d'envoi déclare disparu (réponse 404 ou 410) est supprimé. Les autres échecs sont journalisés, sans arrêter l'application. |
| WPN-06 | Les clés VAPID sont créées par `fluzh push-keys` dans le dossier de données, avec des droits limités au propriétaire (600). Fluzh ne les recrée jamais tout seul. Sans clés, les notifications sont désactivées et un message clair est journalisé. |
| WPN-07 | `fluzh notify-test` envoie une notification d'essai à tous les abonnements et indique combien d'envois ont réussi (code retour 0 si au moins un, 1 sinon, 2 sans clés ou sans abonnement). |
| WPN-08 | Le lien de la notification ouvre l'adresse configurée (`notifications.click_url`, par défaut `/`). |
| WPN-09 | Vérification manuelle : une alerte arrive sur l'iPhone de l'utilisateur et sur celui de sa conjointe, application fermée et téléphone verrouillé. |
| WPN-10 | ntfy est retiré : adaptateur, configuration, tests et documentation. La spec 004 renvoie à cette spec pour le canal d'envoi. |

## Configuration

```yaml
notifications:
  webpush:
    contact: mailto:<adresse de l'administrateur>   # exigé par les services d'envoi
  click_url: https://fluzh.fr
  quiet_start: "22:00"
  quiet_end: "07:00"
  startup: true
  surplus_min_w: 100
```

Les clés VAPID sont dans `/data/vapid/` (créées par `fluzh push-keys`), jamais dans le dépôt.

## Nettoyage

Une fois WPN-09 validé, retirer ntfy (voir [migration-fluzh.md](../migration-fluzh.md)).

## Hors périmètre

- Choisir, pour chaque personne, quelles alertes elle reçoit (tout le monde reçoit toutes les alertes).
- Notifications sur le Mac.
- Historique des notifications envoyées.
