"""Noms des métriques publiées par les sources (vocabulaire commun à tous les modules)."""

from typing import Final

# Linky (TIC)
POWER_IMPORT: Final = "power_import"  # puissance apparente soutirée (VA)
POWER_EXPORT: Final = "power_export"  # puissance apparente injectée (VA)
ENERGY_IMPORT_TOTAL: Final = "energy_import_total"  # index soutirage (Wh)
ENERGY_EXPORT_TOTAL: Final = "energy_export_total"  # index injection (Wh)
VOLTAGE: Final = "voltage"
CURRENT: Final = "current"

# Onduleur
POWER_AC: Final = "power_ac"  # puissance produite (W)
ENERGY_TODAY: Final = "energy_today"
ENERGY_TOTAL: Final = "energy_total"
GRID_VOLTAGE: Final = "grid_voltage"
GRID_FREQUENCY: Final = "grid_frequency"
TEMPERATURE: Final = "temperature"


def pv_voltage(n: int) -> str:
    return f"pv{n}_voltage"


def pv_current(n: int) -> str:
    return f"pv{n}_current"


# Index (compteurs cumulés) : relevés au quart d'heure, base des bilans d'énergie.
INDEX_METRICS: Final = frozenset({ENERGY_IMPORT_TOTAL, ENERGY_EXPORT_TOTAL, ENERGY_TOTAL})
