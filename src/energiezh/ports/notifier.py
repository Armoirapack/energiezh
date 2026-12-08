"""Port « notifications » : envoi d'un message à l'utilisateur."""

from typing import Protocol

from energiezh.domain.notification import Notification


class Notifier(Protocol):
    def send(self, notification: Notification) -> None:
        """Envoie le message (appel bloquant). Lève une exception en cas d'échec."""
        ...
