"""Événements circulant sur le bus."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from energiezh.domain.measurement import Measurement


class SourceState(StrEnum):
    """État de fonctionnement d'une source de données."""

    OK = "ok"
    STANDBY = "veille"  # éteinte normalement (ex. onduleur la nuit)
    ERROR = "erreur"  # injoignable ou données invalides


@dataclass(frozen=True, slots=True)
class SourceStatus:
    """Changement d'état d'une source."""

    ts: datetime
    source: str
    state: SourceState
    detail: str = ""


type Event = Measurement | SourceStatus
