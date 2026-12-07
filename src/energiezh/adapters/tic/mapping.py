"""Conversion d'une trame TIC en mesures."""

import logging
from datetime import datetime

from energiezh.adapters.tic.protocol import TicFrame, TicMode
from energiezh.domain import metrics as m
from energiezh.domain.measurement import Measurement, Unit

log = logging.getLogger(__name__)

# étiquette -> (métrique, unité)
_STANDARD: dict[str, tuple[str, Unit]] = {
    "SINSTS": (m.POWER_IMPORT, Unit.VOLT_AMPERE),
    "SINSTI": (m.POWER_EXPORT, Unit.VOLT_AMPERE),
    "EAST": (m.ENERGY_IMPORT_TOTAL, Unit.WATT_HOUR),
    "EAIT": (m.ENERGY_EXPORT_TOTAL, Unit.WATT_HOUR),
    "URMS1": (m.VOLTAGE, Unit.VOLT),
    "IRMS1": (m.CURRENT, Unit.AMPERE),
}
_HISTORIQUE: dict[str, tuple[str, Unit]] = {
    "PAPP": (m.POWER_IMPORT, Unit.VOLT_AMPERE),
    "IINST": (m.CURRENT, Unit.AMPERE),
}
# Index de soutirage en mode historique : additionnés quelle que soit l'option tarifaire.
_HISTORIQUE_INDEXES = (
    "BASE", "HCHC", "HCHP", "EJPHN", "EJPHPM",
    "BBRHCJB", "BBRHPJB", "BBRHCJW", "BBRHPJW", "BBRHCJR", "BBRHPJR",
)  # fmt: skip


def _to_int(frame: TicFrame, label: str) -> int | None:
    raw = frame.value(label)
    if raw is None:
        return None
    try:
        return int(raw.strip())
    except ValueError:
        log.debug("Valeur non numérique ignorée pour %s", label)
        return None


def frame_to_measurements(frame: TicFrame, ts: datetime, source: str) -> list[Measurement]:
    table = _STANDARD if frame.mode is TicMode.STANDARD else _HISTORIQUE
    result: list[Measurement] = []
    for label, (metric, unit) in table.items():
        value = _to_int(frame, label)
        if value is not None:
            result.append(Measurement(ts, source, metric, float(value), unit))
    if frame.mode is TicMode.HISTORIQUE:
        indexes = [v for label in _HISTORIQUE_INDEXES if (v := _to_int(frame, label)) is not None]
        if indexes:
            result.append(
                Measurement(ts, source, m.ENERGY_IMPORT_TOTAL, float(sum(indexes)), Unit.WATT_HOUR)
            )
    return result
