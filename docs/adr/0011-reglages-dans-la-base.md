# 0011 — Réglages d'usage dans la base, modifiables depuis l'interface

**Statut** : acceptée — 2026-12-10. Voir la [spec 008](../spec/008-reglages.md) et l'[étude Velux](../etudes/velux.md) (EX-11).

## Contexte
Jusqu'à la 0.8.0, tous les réglages sont dans `fluzh.yaml` sur le Pi : les changer demande une connexion SSH et un redémarrage. Avec les volets, les réglages d'usage se multiplient (profils, interrupteurs par volet, horaires, seuils), et la famille doit pouvoir les changer depuis son téléphone, à tout moment (décidé le 2026-12-10).

## Décision
- Deux sortes de réglages :
  - **réglages d'usage** (volets, alertes) : modifiables **depuis la page « Réglages »** par toute personne autorisée, enregistrés dans la base SQLite, journalisés ;
  - **réglages techniques et de sécurité** (adresses autorisées, Cloudflare, onduleur, coordonnées de la maison, clés, appairage) : **restent dans `fluzh.yaml`**. Une erreur depuis un téléphone ne doit pas pouvoir couper l'accès à Fluzh ni le relier à un autre appareil.
- Le catalogue des réglages (bornes, défauts) est défini dans le code ; le Pi vérifie chaque valeur.
- Les valeurs présentes dans `fluzh.yaml` pour des réglages d'usage deviennent des valeurs de départ ; une fois un réglage modifié depuis la page, la base l'emporte.

## Conséquences
- Les réglages et leur historique suivent la base : ils sont dans la sauvegarde nocturne.
- Deux endroits de réglage : la page pour l'usage, le fichier pour la technique. La page indique ce qui se règle dans le fichier.
- Toute personne connectée peut changer un réglage : l'historique (qui, quand, avant, après) permet de comprendre et de revenir en arrière.
