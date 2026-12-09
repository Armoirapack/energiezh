"""Appairage HomeKit du hub Velux (VLX-08) : ``fluzh velux-pair`` et ``fluzh velux-unpair``.

``aiohomekitctl pair`` 4.0.1 écrit un fichier vide : ici, les clés sont enregistrées,
puis relues, avant d'annoncer la réussite. L'appairage a besoin de voir le hub par
mDNS : la commande se lance avec le réseau de l'hôte (voir le guide de déploiement).
"""

import contextlib
import json
import os
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

from fluzh.adapters.velux.homekit import PAIRING_ALIAS, read_pairing_file

PIN_FORMAT = re.compile(r"^\d{3}-\d{2}-\d{3}$")


class PairingError(Exception):
    """Appairage ou retrait impossible ; le message est destiné à l'utilisateur."""


type PairFunction = Callable[[str, str | None], Awaitable[dict[str, Any]]]
type UnpairFunction = Callable[[dict[str, Any]], Awaitable[None]]


def check_pin(pin: str) -> str:
    pin = pin.strip()
    if not PIN_FORMAT.match(pin):
        raise PairingError("Le code doit avoir la forme 123-45-678 (chiffres et tirets).")
    return pin


def save_pairing(path: Path, data: dict[str, Any]) -> None:
    """Écrit les clés (droits 600, sans écraser), puis les relit."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({PAIRING_ALIAS: data}, f, indent=2)
    saved = read_pairing_file(path)
    if not saved.get("AccessoryPairingID"):
        raise PairingError(f"Clés incomplètes dans {path}")


async def pair(
    path: Path, pin: str, device_id: str | None = None, *, do_pair: PairFunction | None = None
) -> None:
    """Appaire Fluzh au hub et enregistre les clés dans ``path``."""
    if path.exists() and path.stat().st_size > 0:
        raise PairingError(
            f"Un appairage existe déjà dans {path} : rien n'est fait. "
            "Retirez-le d'abord avec « fluzh velux-unpair »."
        )
    pin = check_pin(pin)
    data = await (do_pair or _aiohomekit_pair)(pin, device_id)
    save_pairing(path, data)


async def unpair(path: Path, *, do_unpair: UnpairFunction | None = None) -> None:
    """Retire l'appairage côté hub, puis supprime les clés."""
    try:
        data = read_pairing_file(path)
    except FileNotFoundError as exc:
        raise PairingError(f"Aucun appairage dans {path}") from exc
    await (do_unpair or _aiohomekit_unpair)(data)
    path.unlink()


@contextlib.asynccontextmanager
async def _controller() -> AsyncIterator[Any]:  # pragma: no cover - matériel réel
    from aiohomekit import Controller
    from aiohomekit.zeroconf import ZeroconfServiceListener
    from zeroconf.asyncio import AsyncServiceBrowser, AsyncZeroconf

    zc = AsyncZeroconf()
    async with zc:
        browser = AsyncServiceBrowser(
            zc.zeroconf,
            ["_hap._tcp.local.", "_hap._udp.local."],
            listener=ZeroconfServiceListener(),
        )
        try:
            async with Controller(async_zeroconf_instance=zc) as controller:
                yield controller
        finally:
            await browser.async_cancel()


async def _find_unpaired(controller: Any) -> str:  # pragma: no cover - matériel réel
    found = []
    async for discovery in controller.async_discover(timeout=10):
        d = discovery.description
        if d.status_flags & 1 and "VELUX" in d.name.upper():
            found.append(d.id)
    if len(found) != 1:
        raise PairingError(
            f"{len(found)} hub(s) Velux libre(s) trouvé(s) : précisez --device-id. "
            "Le hub doit être retiré de l'app Maison."
        )
    return str(found[0])


async def _aiohomekit_pair(
    pin: str, device_id: str | None
) -> dict[str, Any]:  # pragma: no cover - matériel réel
    from aiohomekit.exceptions import AuthenticationError

    async with _controller() as controller:
        device_id = device_id or await _find_unpaired(controller)
        discovery = await controller.async_find(device_id)
        finish = await discovery.async_start_pairing(PAIRING_ALIAS)
        try:
            pairing = await finish(pin)
        except AuthenticationError as exc:
            raise PairingError("Code refusé par le hub : vérifiez les chiffres.") from exc
        return dict(pairing.pairing_data)


async def _aiohomekit_unpair(data: dict[str, Any]) -> None:  # pragma: no cover - matériel réel
    async with _controller() as controller:
        controller.load_pairing(PAIRING_ALIAS, dict(data))
        await controller.remove_pairing(PAIRING_ALIAS)
