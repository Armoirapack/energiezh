# 012 — Volets Velux : mode actif, volet par volet

| Statut | Mise à jour | Version cible |
|---|---|---|
| Acceptée, réalisée ; mise en service progressive (ACT-10) | 2026-12-11 | 0.13.0 |

Étape V4 de l'[étude Velux](../etudes/velux.md#8-découpage-proposé). Prérequis : [spec 007](007-volets-pilotage-manuel.md) (pilotage), [spec 008](008-reglages.md) (réglages), [spec 009](009-volets-mode-conseil.md) (règles et journal).

La version 0.11.0, d'abord réservée au mode actif, n'est plus possible : la 0.12.0 est déjà publiée. Le mode actif devient la **0.13.0** ; la pluie dans l'heure ([spec 011](011-pluie-dans-l-heure.md), en pause) passe en 0.14.0, la prévision de la consommation (spec 013) en 0.15.0.

## Objectif

Fluzh **applique lui-même** les décisions du mode conseil, mais **seulement pour les volets choisis** : on commence par des volets sans enjeu (salle vidéo, palier, dressing), puis on ajoute les autres quand la famille est en confiance. Un seul geste repasse toute la maison en conseil.

Décision de l'utilisateur (2026-12-11) : passer au mode actif sans attendre la fin de l'observation de la spec 009 (CSL-15), grâce à cette mise en service progressive. Le bilan de l'observation se fera volet par volet, au fil des activations.

## Parcours

1. Dans la page « Réglages », groupe « Volets » : le **mode des automatismes** passe de « Conseil » à « Actif ».
2. Dans la liste des volets de cette même page, chaque volet a un nouvel interrupteur **« Automatique »**, éteint au départ. On l'allume pour la salle vidéo, le palier et le dressing.
3. Ces volets s'ouvrent et se ferment seuls, selon leurs interrupteurs Programme et Climat (spec 008) ; les autres continuent en conseil.
4. Sur l'accueil, un volet automatique porte la mention « auto » ; sa dernière action dit ce que Fluzh a fait (« Ouvert à 8 h 55 : lever du soleil »).
5. Le journal distingue ce que Fluzh **a fait** de ce qu'il **aurait fait**.
6. Si quelque chose cloche, on remet le mode sur « Conseil » : plus aucun volet ne bouge seul, dans la minute.

## Règles d'application

- **Qui bouge** : un volet bouge seul si, et seulement si, le mode est « Actif » **et** son interrupteur « Automatique » est allumé. Dans tous les autres cas, rien ne change par rapport au mode conseil.
- **Quand** : quand la décision d'un volet automatique change et demande un mouvement, Fluzh envoie la position au hub dans la minute, comme une personne le ferait depuis Fluzh (spec 007 : 3 essais).
- **Mêmes règles** : les décisions sont exactement celles du mode conseil (spec 009). Le quota de mouvements (T2), la neige (C1) et l'arrêt des règles climat quand la météo est inconnue s'appliquent de la même façon.
- **Mouvements de Fluzh et mouvements à la main** : un mouvement commandé par Fluzh n'est pas pris pour un mouvement à la main. Un mouvement fait à la main (télécommande, appli, bouton Fluzh) garde son effet actuel : T1 suspend le programme du volet jusqu'à la prochaine heure programmée.
- **Allumage en cours de journée** : quand on allume un volet (ou le mode actif), la décision du moment s'applique dans la minute, par exemple l'ouverture si c'est le jour. La page le rappelle sous l'interrupteur.
- **Volet injoignable** : pas de commande ; la décision attend que le volet réponde de nouveau, sans rattraper les décisions passées.

## Critères d'acceptation (ACT)

| ID | Critère |
|---|---|
| ACT-01 | **Mode** : le choix « Actif » du réglage `volets.mode` devient disponible. Un interrupteur « Automatique » par volet (réglage du volet, éteint par défaut) s'ajoute à Programme et Climat ; chaque changement est journalisé (spec 008). |
| ACT-02 | **Application** : en mode actif, un volet automatique reçoit la position de chaque nouvelle décision qui le fait bouger, dans la minute, par le service des volets (3 essais). Un volet non automatique, ou n'importe quel volet en mode conseil, ne reçoit aucune commande. |
| ACT-03 | **Journal** : une décision appliquée est notée `appliquée = oui`, avec « Fluzh » comme auteur dans le journal du Pi ; une décision non appliquée (conseil, volet non automatique) reste `appliquée = non`. La page du journal les distingue (« fait » / « conseil »). |
| ACT-04 | **Pas de faux mouvement à la main** : le changement de position qui suit une commande de Fluzh (même cible, dans les 5 minutes) n'est pas compté comme un mouvement à la main (T1). Un mouvement vers une autre position, ou plus tard, l'est. |
| ACT-05 | **Échec** : si le hub ne prend pas la commande après 3 essais, le journal le note (« commande refusée par le hub »), et une **alerte** part sur les téléphones abonnés (spec 006), au plus une par volet et par heure. La décision est retentée à la minute suivante, au plus 3 fois, puis abandonnée jusqu'à la décision suivante. |
| ACT-06 | **Arrêt immédiat** : repasser en mode conseil arrête toute commande dès la minute suivante ; une commande déjà envoyée n'est pas annulée. |
| ACT-07 | **Garde-fous** : jamais plus de mouvements automatiques par volet et par jour que le quota (T2) ; aucune commande vers un volet injoignable ; aucune commande quand la décision est « ne rien faire » ; **aucune commande au premier passage après un démarrage de Fluzh** (il a oublié les mouvements faits à la main : il attend la décision suivante). |
| ACT-08 | **Accueil et réglages** : mention « auto » sur les volets automatiques, dernière action faite par Fluzh avec sa raison ; interrupteur « Automatique » dans la page « Réglages », avec le rappel « la décision du moment s'applique dans la minute ». |
| ACT-09 | **Scénarios testés** (fuseau Europe/Paris) : (a) mode actif, volet automatique, jour d'école : ouverture au lever du soleil, puis fermeture le soir, sans T1 ; (b) même jour, volet non automatique : aucune commande ; (c) mode conseil : aucune commande ; (d) volet automatique ouvert à la main à 22 h : programme suspendu jusqu'au matin (T1), aucune refermeture ; (e) hub qui refuse : journal, une alerte, 3 nouvelles tentatives puis arrêt ; (f) allumage à 14 h : ouverture dans la minute ; (g) passage en conseil pendant la journée : plus rien. |
| ACT-10 | Vérification manuelle, volet par volet : une semaine au moins sur les volets sans enjeu avant d'allumer le bureau et les chambres ; bilan noté dans cette spec. |

## Hors périmètre

- La pluie dans l'heure (spec 011, en pause).
- Les positions intermédiaires autres que celles déjà prévues par les règles.
- Des scènes ou des horaires par volet en plus de ceux des réglages actuels.
