"""Appairage du hub Velux (VLX-08), sans matériel."""

import json
import stat
import sys
from pathlib import Path
from typing import Any

import pytest

from fluzh.adapters.velux.pairing import PairingError, check_pin, pair, unpair

KEYS = {"iOSDeviceLTSK": "secret", "AccessoryPairingID": "hub", "AccessoryIP": "h"}


async def fake_pair(pin: str, device_id: str | None) -> dict[str, Any]:
    assert pin == "123-45-678"
    return dict(KEYS)


@pytest.mark.spec("VLX-08")
def test_format_du_code() -> None:
    assert check_pin(" 123-45-678\n") == "123-45-678"
    for bad in ("12345678", "3LG-E01-EU", ""):
        with pytest.raises(PairingError, match="123-45-678"):
            check_pin(bad)


@pytest.mark.spec("VLX-08")
async def test_enregistre_les_cles_en_600_puis_les_relit(tmp_path: Path) -> None:
    f = tmp_path / "velux" / "pairing.json"
    await pair(f, "123-45-678", do_pair=fake_pair)
    assert json.loads(f.read_text()) == {"velux": KEYS}
    if sys.platform != "win32":  # Windows n'a pas les droits POSIX
        assert stat.S_IMODE(f.stat().st_mode) == 0o600
        assert stat.S_IMODE(f.parent.stat().st_mode) == 0o700


@pytest.mark.spec("VLX-08")
async def test_refuse_d_ecraser_un_appairage(tmp_path: Path) -> None:
    f = tmp_path / "pairing.json"
    f.write_text('{"velux": {}}')
    with pytest.raises(PairingError, match="existe déjà"):
        await pair(f, "123-45-678", do_pair=fake_pair)
    assert f.read_text() == '{"velux": {}}'


@pytest.mark.spec("VLX-08")
async def test_cles_incompletes(tmp_path: Path) -> None:
    async def incomplete(pin: str, device_id: str | None) -> dict[str, Any]:
        return {"iOSDeviceLTSK": "secret"}

    with pytest.raises(PairingError, match="incomplètes"):
        await pair(tmp_path / "p.json", "123-45-678", do_pair=incomplete)


@pytest.mark.spec("VLX-08")
async def test_retrait(tmp_path: Path) -> None:
    f = tmp_path / "pairing.json"
    removed: list[dict[str, Any]] = []

    async def fake_unpair(data: dict[str, Any]) -> None:
        removed.append(data)

    with pytest.raises(PairingError, match="Aucun appairage"):
        await unpair(f, do_unpair=fake_unpair)
    f.write_text(json.dumps({"velux": KEYS}))
    await unpair(f, do_unpair=fake_unpair)
    assert removed == [KEYS]
    assert not f.exists()
