"""Port « abonnements aux notifications web » (spec 006, WPN-03)."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class PushSubscription:
    """Abonnement d'un appareil : adresse du service d'envoi et clés du navigateur."""

    endpoint: str
    p256dh: str  # clé publique du navigateur (base64url, point P-256 non compressé)
    auth: str  # secret d'authentification (base64url, 16 octets)
    email: str  # personne connectée au moment de l'abonnement


class PushSubscriptionStore(Protocol):
    def add(self, subscription: PushSubscription) -> None:
        """Ajoute ou remplace l'abonnement de cet ``endpoint``."""
        ...

    def remove(self, endpoint: str, email: str | None = None) -> bool:
        """Supprime l'abonnement (seulement s'il appartient à ``email`` quand il est donné)."""
        ...

    def all(self) -> list[PushSubscription]: ...
