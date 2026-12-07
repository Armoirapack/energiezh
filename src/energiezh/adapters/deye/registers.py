"""Table des registres Modbus du micro-onduleur Deye et décodage (DEY-01).

Registres « holding » (fonction 0x03), validés sur un SUN-M200G4-EU-Q0 (spec 001).
"""

from collections.abc import Mapping
from datetime import datetime

from energiezh.domain import metrics as m
from energiezh.domain.measurement import Measurement, Unit

PV_INPUTS = 4

# Blocs lus en une requête chacun : (premier registre, nombre de registres)
BLOCKS: tuple[tuple[int, int], ...] = ((0x003B, 0x20), (0x006D, 2 * PV_INPUTS))

REG_RUNNING_STATE = 0x003B
REG_ENERGY_TODAY = 0x003C  # 0,1 kWh
REG_ENERGY_TOTAL = 0x003F  # 32 bits, mot faible d'abord, 0,1 kWh
REG_GRID_VOLTAGE = 0x0049  # 0,1 V
REG_GRID_FREQUENCY = 0x004F  # 0,01 Hz
REG_POWER_AC = 0x0056  # 32 bits, mot faible d'abord, 0,1 W
REG_TEMPERATURE = 0x005A  # (brut - 1000) / 100 °C
REG_PV_FIRST = 0x006D  # PVn : tension (0,1 V) puis courant (0,1 A)


def _u32(regs: Mapping[int, int], low: int) -> int:
    return regs[low] | (regs[low + 1] << 16)


def decode(regs: Mapping[int, int], ts: datetime, source: str) -> list[Measurement]:
    """Convertit les registres lus en mesures. Lève ``KeyError`` si un registre manque."""

    def meas(metric: str, value: float, unit: Unit) -> Measurement:
        return Measurement(ts, source, metric, round(value, 3), unit)

    result = [
        meas(m.POWER_AC, _u32(regs, REG_POWER_AC) / 10, Unit.WATT),
        meas(m.ENERGY_TODAY, regs[REG_ENERGY_TODAY] / 10, Unit.KILOWATT_HOUR),
        meas(m.ENERGY_TOTAL, _u32(regs, REG_ENERGY_TOTAL) / 10, Unit.KILOWATT_HOUR),
        meas(m.GRID_VOLTAGE, regs[REG_GRID_VOLTAGE] / 10, Unit.VOLT),
        meas(m.GRID_FREQUENCY, regs[REG_GRID_FREQUENCY] / 100, Unit.HERTZ),
        meas(m.TEMPERATURE, (regs[REG_TEMPERATURE] - 1000) / 100, Unit.CELSIUS),
    ]
    for n in range(1, PV_INPUTS + 1):
        reg = REG_PV_FIRST + 2 * (n - 1)
        result.append(meas(m.pv_voltage(n), regs[reg] / 10, Unit.VOLT))
        result.append(meas(m.pv_current(n), regs[reg + 1] / 10, Unit.AMPERE))
    return result
