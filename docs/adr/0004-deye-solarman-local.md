# 0004 — Lecture locale de l'onduleur Deye par Solarman V5

**Statut** : acceptée — 2026-12-07

## Contexte
Le micro-onduleur Deye SUN-M200G4-EU-Q0 dispose d'un module WiFi Solarman (logiciel `MW3_16U_5406_1.62`). Trois voies d'accès existent : l'API cloud Solarman, la page web du module et le protocole local Solarman V5 (TCP 8899).

## Décision
Protocole **Solarman V5 en local** avec `pysolarmanv5`. Test concluant le 2026-12-07 : valeurs identiques à la page web du module.

## Alternatives écartées
- **API cloud** : dépend d'Internet et du fournisseur, ajoute du délai, accès à l'API à demander.
- **Page web du module** : peu de données (puissance, production du jour et totale), lecture fragile du HTML. Gardée comme solution de secours.

## Conséquences
- L'IP du module doit être réservée dans le DHCP de la box (fait).
- Une mise à jour du logiciel du module pourrait fermer le port 8899. On surveille, et on peut retomber sur la page web.
- Interrogation limitée à une fois toutes les 30 s.
