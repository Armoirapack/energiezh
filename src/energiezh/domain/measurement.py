"""Mesure élémentaire produite par une source (Linky, onduleur, capteur...)."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Unit(StrEnum):
    """Unités physiques manipulées par l'application."""

    WATT = "W"
    VOLT_AMPERE = "VA"
    WATT_HOUR = "Wh"
    KILOWATT_HOUR = "kWh"
    VOLT = "V"
    AMPERE = "A"
    HERTZ = "Hz"
    CELSIUS = "°C"


@dataclass(frozen=True, slots=True)
class Measurement:
    """Une valeur mesurée à un instant donné.

    Attributes:
        ts: horodatage avec fuseau horaire (obligatoire, pour éviter toute ambiguïté
            lors des changements d'heure).
        source: identifiant de la source, ex. ``"linky"`` ou ``"deye"``.
        metric: nom de la grandeur, ex. ``"power_import"``.
        value: valeur numérique.
        unit: unité de ``value``.
    """

    ts: datetime
    source: str
    metric: str
    value: float
    unit: Unit

    def __post_init__(self) -> None:
        if self.ts.tzinfo is None or self.ts.utcoffset() is None:
            raise ValueError("Measurement.ts doit avoir un fuseau horaire (datetime 'aware').")
        if not self.source.strip():
            raise ValueError("Measurement.source ne peut pas être vide.")
        if not self.metric.strip():
            raise ValueError("Measurement.metric ne peut pas être vide.")
