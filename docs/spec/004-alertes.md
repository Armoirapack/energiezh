# 004 — Alertes et notifications

| Statut | Mise à jour | Version cible |
|---|---|---|
| Livrée | 2026-12-08 | 0.4.0 |

## Objectif

Prévenir sur l'iPhone, où qu'on soit, quand il se passe quelque chose d'utile (surplus solaire) ou d'anormal (compteur muet, onduleur en panne, sauvegarde en retard), **sans harceler** : une notification par événement, jamais la nuit.

## Canal : ntfy (retiré en 0.7.0)

> **Remplacé** par les notifications web ([spec 006](006-notifications-web.md), [ADR 0009](../adr/0009-notifications-web-push.md)) dans la version 0.7.0, et retiré du code. Le moteur et les règles ci-dessous restent valables. Les critères ALR-01 et ALR-09 sont remplacés par WPN-04 et WPN-07, et la configuration ci-dessous par celle de la spec 006. Le texte qui suit décrit la version 0.4.0.

[ntfy](https://ntfy.sh) est un service de notifications libre et gratuit. fluzh publie ses messages sur un **sujet** (topic) du serveur public `ntfy.sh`, et l'app ntfy de l'iPhone est abonnée à ce sujet.

- **Le nom du sujet fait office de mot de passe** : quiconque le connaît peut lire les messages. Il est donc long et aléatoire (`fluzh-` suivi de 20 caractères), et il ne figure que dans la configuration du Pi, jamais dans le dépôt.
- Les messages ne contiennent que des puissances et des états (« surplus de 850 W ») : aucune donnée personnelle.
- Toucher une notification ouvre fluzh (`click_url`, l'adresse Tailscale).
- L'envoi passe par un port `Notifier` : passer à Pushover ou à un serveur ntfy personnel ne touchera que l'adaptateur.

## Moteur de règles

Chaque **règle** dit, à chaque évaluation (toutes les 15 secondes), si sa condition est vraie, et prépare le texte. Le **moteur** décide d'envoyer, selon les réglages de la règle :

| Réglage | Rôle |
|---|---|
| délai d'activation | la condition doit rester vraie ce temps-là avant d'alerter (évite les fausses alertes sur un nuage, une trame perdue) |
| délai de fin | la condition doit rester fausse ce temps-là pour que l'alerte soit terminée |
| intervalle minimum | temps minimum entre deux envois de la même règle |
| répétition | renvoi périodique tant que l'alerte dure (sauvegarde seulement) |
| message de fin | envoyé à la fin d'une alerte, si l'alerte avait été envoyée (« Le Linky répond de nouveau ») |

**Heures calmes** (22 h – 7 h par défaut) : rien n'est envoyé. À la fin des heures calmes, ce qui est toujours d'actualité est envoyé : une alerte encore en cours, ou le message de fin d'une alerte envoyée la veille.

## Règles

| Règle | Condition | Activation | Fin | Intervalle | Priorité |
|---|---|---|---|---|---|
| **Surplus solaire** | injection mesurée > `surplus_min_w` ; sans mesure d'injection : soutirage nul **et** production > `surplus_min_w` | 3 min | 15 min | 2 h | normale |
| **Linky muet** | source en erreur, ou plus aucune mesure à jour | 5 min | 2 min | — | haute |
| **Onduleur muet** | entre 10 h et 15 h (le soleil est levé en toute saison) : onduleur en veille ou en erreur. Une fois l'alerte lancée, elle dure jusqu'au retour de l'onduleur, même après 15 h | 30 min | 5 min | — | haute |
| **Sauvegarde en retard** | dernière sauvegarde du Pi de plus de 36 h, ou dernier envoi sur Google Drive de plus de 36 h | immédiate | immédiate | répétée toutes les 24 h | haute |

## Critères d'acceptation (ALR)

| ID | Critère |
|---|---|
| ALR-01 | Les notifications sont publiées en JSON sur le serveur ntfy configuré : sujet, titre, message, priorité (1 à 5), étiquettes (emoji) et lien `click`. Un jeton d'accès est envoyé s'il est configuré. Un échec d'envoi est journalisé, sans arrêter l'application. |
| ALR-02 | Le moteur applique pour chaque règle le délai d'activation, le délai de fin, l'intervalle minimum, la répétition et le message de fin, comme décrit ci-dessus. |
| ALR-03 | Pendant les heures calmes, rien n'est envoyé. À leur fin, une alerte toujours en cours est envoyée, ainsi que le message de fin d'une alerte déjà envoyée. |
| ALR-04 | Règle **surplus solaire**, avec la mesure d'injection si le Linky la transmet, sinon avec le soutirage nul et la production. Les valeurs périmées sont ignorées. |
| ALR-05 | Règle **Linky muet**. |
| ALR-06 | Règle **onduleur muet**, qui ne peut commencer qu'en journée (10 h – 15 h). |
| ALR-07 | Règle **sauvegarde en retard**. L'envoi sur Google Drive est connu par le fichier `.drive-ok` que le script de copie écrit dans le dossier des sauvegardes après chaque envoi réussi. Sans ce fichier (Drive non configuré), seule la sauvegarde du Pi est surveillée. |
| ALR-08 | Au démarrage, une notification discrète (priorité basse) annonce la version (`startup: false` pour la désactiver) : elle confirme qu'une mise à jour ou un redémarrage s'est bien passé. |
| ALR-09 | `fluzh notify-test` envoie une notification d'essai et indique si l'envoi a réussi (code retour 0) ou non (1). Sans configuration ntfy : message clair, code retour 2. |

## Configuration

```yaml
notifications:
  ntfy:
    server: https://ntfy.sh          # défaut
    topic: fluzh-XXXXXXXXXXXXXXXXXXXX   # secret : seulement dans le fichier du Pi
    token: null                      # serveur ntfy protégé (facultatif)
  click_url: https://fluzh.<tailnet>.ts.net   # ouvert en touchant la notification
  quiet_start: "22:00"
  quiet_end: "07:00"
  startup: true
  surplus_min_w: 100
```

Sans section `ntfy`, aucune notification n'est envoyée.

## Hors périmètre

- Réglage des règles depuis la page web.
- Conseils météo : étape 5, ils passeront par le même canal.
- Historique des alertes envoyées.
