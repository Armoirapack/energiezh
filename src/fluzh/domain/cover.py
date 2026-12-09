"""Volets roulants (spec 007) : état d'un volet et événement de changement."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class CoverMotion(StrEnum):
    STOPPED = "arret"
    OPENING = "ouverture"
    CLOSING = "fermeture"


@dataclass(frozen=True, slots=True)
class CoverState:
    """État d'un volet. Position : 0 = fermé, 100 = ouvert ; ``None`` = inconnue."""

    id: str  # identifiant stable (numéro de série donné par le hub, VLX-03)
    name: str
    position: int | None
    target: int | None
    motion: CoverMotion = CoverMotion.STOPPED
    available: bool = True


@dataclass(frozen=True, slots=True)
class CoverChanged:
    """Un volet a changé (position, mouvement ou disponibilité) : VLX-01."""

    ts: datetime
    cover: CoverState
