"""Notification envoyée à l'utilisateur (spec 004)."""

from dataclasses import dataclass
from enum import IntEnum


class Priority(IntEnum):
    """Priorités ntfy : de 1 (discrète) à 5 (urgente)."""

    MIN = 1
    LOW = 2
    DEFAULT = 3
    HIGH = 4
    URGENT = 5


@dataclass(frozen=True, slots=True)
class Notification:
    title: str
    message: str
    priority: Priority = Priority.DEFAULT
    tags: tuple[str, ...] = ()  # noms d'emoji ntfy, ex. « sunny », « warning »
