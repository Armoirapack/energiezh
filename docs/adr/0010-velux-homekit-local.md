# 0010 — Volets Velux pilotés en HomeKit local (aiohomekit)

**Statut** : proposée — 2026-12-09. Voir l'[étude Velux](../etudes/velux.md) et la [spec 007](../spec/007-volets-pilotage-manuel.md).

## Contexte
Les 8 volets roulants Velux solaires sont reliés à un hub VELUX ACTIVE with NETATMO. Ce hub peut être piloté de trois façons : par HomeKit sur le réseau local, par l'interface en ligne du fabricant (non officielle), ou par un boîtier VELUX KLF 200 à acheter. Le test de connexion du 2026-12-09 a montré qu'en HomeKit, Fluzh voit les 8 volets un par un, lit leur position et les pilote depuis le Pi, sans Internet.

## Décision
- Fluzh devient **le contrôleur HomeKit du hub**, avec la bibliothèque Python `aiohomekit` (celle de Home Assistant), version **4.x**. Elle devient une dépendance de Fluzh.
- Fluzh se connecte au hub à l'**adresse mémorisée lors de l'appairage**. Le conteneur reste sur le réseau Docker habituel : pas de réseau `host`, pas de port publié. L'adresse IP du hub est réservée dans la box.
- Tout ce qui touche à HomeKit reste dans un adaptateur du port `Cover` (ADR 0002). Un simulateur sert au développement et aux tests.
- Les clés d'appairage sont un secret du Pi (`/data/velux/pairing.json`, droits 600). Elles ne vont ni dans le dépôt, ni dans les sauvegardes.

## Conséquences
- Le hub n'est plus dans l'app Maison : Siri et l'app Maison ne pilotent plus les volets. Les télécommandes fonctionnent toujours, même si Fluzh est arrêté. Fluzh peut retirer son appairage pour rendre le hub à l'app Maison.
- `aiohomekit` ajoute une dizaine de dépendances (dont `zeroconf`, `aiocoap`, `bleak`, `orjson`), qui grossissent l'image Docker. Elles s'installent sur le Pi (`aarch64`, vérifié pendant le test V1) ; la CI multi-OS vérifiera les autres plateformes.
- Si les clés d'appairage sont perdues, il faut réinitialiser HomeKit sur le hub et appairer de nouveau.
- Alternatives écartées : l'interface en ligne Velux/Netatmo (non officielle, dépend d'Internet) ; le KLF 200 (150 à 200 €), gardé comme repli si l'appairage se révélait instable.
