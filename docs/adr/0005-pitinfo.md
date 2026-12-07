# 0005 — Lecture TIC par une carte PiTInfo sur le GPIO

**Statut** : acceptée — 2026-12-07

## Contexte
Il faut une interface électrique entre la sortie TIC du Linky et le Raspberry Pi 3 B+. Une carte PiTInfo (enfichable sur le GPIO) est déjà disponible ; une clé USB TIC coûterait 20 à 30 €.

## Décision
Utiliser le **PiTInfo** sur le port série matériel du Pi (`/dev/ttyAMA0`). Le Bluetooth est désactivé (`dtoverlay=disable-bt`) pour libérer le port PL011.

## Conséquences
- Aucun achat. L'application n'est pas concernée : seul le nom du port change dans la configuration.
- Le compteur ne peut pas être branché sur le poste de dev. On développe avec le simulateur et des trames réelles enregistrées par `energiezh tic-dump --record`.
- À vérifier à la mise en service : la tenue des 9600 bauds du mode standard, grâce au taux d'erreur mesuré par `tic-dump`. Si le taux est trop élevé, on passera à une clé USB TIC, sans changer le code.
