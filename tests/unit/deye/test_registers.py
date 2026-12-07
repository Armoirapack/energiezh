import pytest

from energiezh.adapters.deye.registers import BLOCKS, decode
from energiezh.domain import metrics as m
from tests.conftest import NOW, deye_registers


@pytest.mark.spec("DEY-01")
def test_decodage_d_une_lecture_reelle() -> None:
    values = {x.metric: x.value for x in decode(deye_registers(), NOW, "deye")}
    assert values[m.POWER_AC] == pytest.approx(47.4)
    assert values[m.ENERGY_TODAY] == pytest.approx(0.5)
    assert values[m.ENERGY_TOTAL] == pytest.approx(3814.8)
    assert values[m.GRID_VOLTAGE] == pytest.approx(223.0)
    assert values[m.GRID_FREQUENCY] == pytest.approx(50.0)
    assert values[m.TEMPERATURE] == pytest.approx(12.2)
    assert values[m.pv_voltage(1)] == pytest.approx(29.3)
    assert values[m.pv_current(1)] == pytest.approx(0.4)
    assert values[m.pv_voltage(4)] == pytest.approx(30.0)


@pytest.mark.spec("DEY-01")
def test_valeurs_32_bits_mot_faible_d_abord() -> None:
    regs = deye_registers() | {0x0056: 0x0001, 0x0057: 0x0001, 0x003F: 0, 0x0040: 1}
    values = {x.metric: x.value for x in decode(regs, NOW, "deye")}
    assert values[m.POWER_AC] == pytest.approx(65537 / 10)
    assert values[m.ENERGY_TOTAL] == pytest.approx(65536 / 10)


def test_registre_manquant() -> None:
    regs = deye_registers()
    del regs[0x0049]
    with pytest.raises(KeyError):
        decode(regs, NOW, "deye")


def test_les_blocs_couvrent_tous_les_registres_decodes() -> None:
    lus = {start + i for start, n in BLOCKS for i in range(n)}
    assert set(deye_registers()) <= lus
