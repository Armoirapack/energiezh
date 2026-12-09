"""Hub VELUX ACTIVE en HomeKit local, avec aiohomekit (spec 007, ADR 0010).

Seul module qui connaît HomeKit. Le hub présente chaque volet comme un accessoire
« Window Covering » : position réelle (6D), position voulue (7C), état du mouvement (72).
Il ne transmet pas les noms : chaque volet est reconnu par son numéro de série (VLX-03).
"""

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

from fluzh.domain.cover import CoverMotion, CoverState
from fluzh.ports.cover import CoverUnavailableError, with_retries

log = logging.getLogger(__name__)

PAIRING_ALIAS = "velux"
HAP_BASE = "-0000-1000-8000-0026BB765291"
SERVICE_INFO = "3E"
SERVICE_WINDOW_COVERING = "8C"
CHAR_SERIAL = "30"
CHAR_CURRENT = "6D"
CHAR_TARGET = "7C"
CHAR_STATE = "72"
MOTION = {0: CoverMotion.CLOSING, 1: CoverMotion.OPENING, 2: CoverMotion.STOPPED}

type Iid = tuple[int, int]


def short_type(uuid: str) -> str:
    """« 0000008C-0000-1000-8000-0026BB765291 » ou « 8C » → « 8C »."""
    u = uuid.upper()
    if u.endswith(HAP_BASE):
        u = u[: -len(HAP_BASE)]
    return u.lstrip("0") or "0"


@dataclass(frozen=True, slots=True)
class CoverChars:
    """Où lire et écrire un volet dans le hub."""

    aid: int
    serial: str
    current: int
    target: int
    state: int | None


def parse_covers(accessories: Iterable[dict[str, Any]]) -> list[tuple[CoverChars, dict[int, Any]]]:
    """Repère les volets dans la liste des accessoires du hub, avec leurs valeurs lues."""
    found = []
    for acc in accessories:
        aid = acc["aid"]
        chars: dict[str, dict[str, Any]] = {}
        covering = False
        for service in acc.get("services", []):
            stype = short_type(service["type"])
            if stype == SERVICE_WINDOW_COVERING:
                covering = True
            if stype in (SERVICE_INFO, SERVICE_WINDOW_COVERING):
                for ch in service.get("characteristics", []):
                    chars.setdefault(short_type(ch["type"]), ch)
        if not covering or CHAR_CURRENT not in chars or CHAR_TARGET not in chars:
            continue
        serial = str(chars.get(CHAR_SERIAL, {}).get("value") or f"aid-{aid}")
        state = chars.get(CHAR_STATE)
        cc = CoverChars(
            aid,
            serial,
            chars[CHAR_CURRENT]["iid"],
            chars[CHAR_TARGET]["iid"],
            state["iid"] if state else None,
        )
        values = {
            ch["iid"]: ch["value"]
            for ch in (chars[CHAR_CURRENT], chars[CHAR_TARGET], state)
            if ch is not None and "value" in ch
        }
        found.append((cc, values))
    return found


class Pairing(Protocol):
    """Ce que Fluzh utilise d'un appairage aiohomekit (``IpPairing``)."""

    async def list_accessories_and_characteristics(self) -> list[dict[str, Any]]: ...

    async def get_characteristics(
        self, characteristics: Iterable[Iid]
    ) -> dict[Iid, dict[str, Any]]: ...

    async def put_characteristics(
        self, characteristics: Iterable[tuple[int, int, Any]]
    ) -> dict[Iid, dict[str, Any]]: ...

    async def subscribe(self, characteristics: Iterable[Iid]) -> Any: ...

    def dispatcher_connect(self, callback: Callable[[dict[Iid, Any]], None]) -> Any: ...


type PairingOpener = Callable[[], contextlib.AbstractAsyncContextManager[Pairing]]


def read_pairing_file(path: Path) -> dict[str, Any]:
    """Clés d'appairage enregistrées par ``fluzh velux-pair`` (``{"velux": {...}}``)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    pairing = data.get(PAIRING_ALIAS) if isinstance(data, dict) else None
    if not isinstance(pairing, dict) or not pairing.get("iOSDeviceLTSK"):
        raise ValueError(f"{path} ne contient pas d'appairage « {PAIRING_ALIAS} » complet")
    return pairing


def aiohomekit_opener(pairing_data: dict[str, Any]) -> PairingOpener:
    """Ouvre l'appairage comme ``aiohomekitctl`` : contrôleur, zeroconf (HAP en TCP et UDP).

    Dans le réseau Docker habituel, zeroconf ne voit pas le hub : la connexion se fait
    à l'adresse mémorisée lors de l'appairage (ADR 0010).
    """

    @contextlib.asynccontextmanager
    async def open_pairing() -> AsyncIterator[Pairing]:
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
                    pairing = controller.load_pairing(PAIRING_ALIAS, dict(pairing_data))
                    try:
                        yield pairing
                    finally:
                        await pairing.close()
            finally:
                await browser.async_cancel()

    return open_pairing


def _unavailable(exc: BaseException) -> CoverUnavailableError:
    return CoverUnavailableError(f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__)


class HomeKitCovers:
    """Volets du hub Velux (VLX-02 à VLX-04).

    ``names`` : numéro de série → nom affiché, dans l'ordre voulu (configuration du Pi).
    """

    name = "hub Velux (HomeKit)"

    def __init__(
        self,
        opener: PairingOpener,
        names: dict[str, str] | None = None,
        *,
        poll_s: float = 300.0,
        min_backoff_s: float = 5.0,
        max_backoff_s: float = 300.0,
        timeout_s: float = 15.0,
        retry_delay_s: float = 2.0,
    ) -> None:
        self._open = opener
        self._names = dict(names or {})
        self._poll = poll_s
        self._min_backoff = min_backoff_s
        self._max_backoff = max_backoff_s
        self._timeout = timeout_s
        self._retry_delay = retry_delay_s
        self._chars: dict[str, CoverChars] = {}
        self._states: dict[str, CoverState] = {}
        self._pairing: Pairing | None = None
        self._on_change: Callable[[CoverState], None] = lambda _: None
        self._warned: set[str] = set()

    # -- lecture de l'état ---------------------------------------------------------

    def covers(self) -> list[CoverState]:
        order = {serial: i for i, serial in enumerate(self._names)}
        return sorted(
            self._states.values(),
            key=lambda s: (order.get(s.id, len(order)), self._chars[s.id].aid),
        )

    def _display_name(self, cc: CoverChars) -> str:
        name = self._names.get(cc.serial)
        if name:
            return name
        if cc.serial not in self._warned:
            self._warned.add(cc.serial)
            log.warning(
                "Volet n°%d (numéro de série %s) absent de velux.volets : nom par défaut",
                cc.aid,
                cc.serial,
            )
        return f"Volet n°{cc.aid}"

    def _set(self, state: CoverState) -> None:
        if self._states.get(state.id) != state:
            self._states[state.id] = state
            self._on_change(state)

    def _apply(self, values: dict[Iid, Any]) -> None:
        """Applique des valeurs lues ou notifiées (``{(aid, iid): valeur}``)."""
        for cc in self._chars.values():
            state = self._states[cc.serial]
            new = state
            if (v := values.get((cc.aid, cc.current))) is not None:
                new = replace(new, position=int(v))
            if (v := values.get((cc.aid, cc.target))) is not None:
                new = replace(new, target=int(v))
            if cc.state is not None and (v := values.get((cc.aid, cc.state))) is not None:
                new = replace(new, motion=MOTION.get(int(v), CoverMotion.STOPPED))
            self._set(replace(new, available=True))

    def _on_event(self, event: dict[Iid, Any]) -> None:
        values = {k: v["value"] for k, v in event.items() if isinstance(v, dict) and "value" in v}
        if values:
            self._apply(values)

    def _mark_unavailable(self) -> None:
        for state in list(self._states.values()):
            self._set(replace(state, available=False, motion=CoverMotion.STOPPED))

    def _all_iids(self) -> list[Iid]:
        return [
            (cc.aid, iid)
            for cc in self._chars.values()
            for iid in (cc.current, cc.target, cc.state)
            if iid is not None
        ]

    async def _setup(self, pairing: Pairing) -> None:
        accessories = await pairing.list_accessories_and_characteristics()
        found = parse_covers(accessories)
        if not found:
            raise CoverUnavailableError("aucun volet dans la liste des accessoires du hub")
        self._chars = {cc.serial: cc for cc, _ in found}
        for cc, _ in found:
            if cc.serial not in self._states:
                self._states[cc.serial] = CoverState(
                    cc.serial, self._display_name(cc), None, None, available=False
                )
        self._apply({(cc.aid, iid): v for cc, values in found for iid, v in values.items()})
        log.info("Hub Velux : %d volets trouvés", len(found))
        pairing.dispatcher_connect(self._on_event)
        await pairing.subscribe(self._all_iids())

    async def _poll_once(self, pairing: Pairing) -> None:
        """Relit toutes les positions (VLX-02), avec nouvelles tentatives (VLX-04)."""

        async def read() -> dict[Iid, dict[str, Any]]:
            try:
                async with asyncio.timeout(self._timeout):
                    result = await pairing.get_characteristics(self._all_iids())
            except Exception as exc:
                raise _unavailable(exc) from exc
            if not any("value" in v for v in result.values()):
                raise CoverUnavailableError("aucune valeur lue")
            return result

        result = await with_retries(read, delay_s=self._retry_delay)
        self._apply({k: v["value"] for k, v in result.items() if "value" in v})

    # -- boucle de fond ------------------------------------------------------------

    async def run(self, on_change: Callable[[CoverState], None]) -> None:
        self._on_change = on_change
        backoff = self._min_backoff
        while True:
            try:
                async with self._open() as pairing:
                    async with asyncio.timeout(self._timeout * 2):
                        await self._setup(pairing)
                    self._pairing = pairing
                    backoff = self._min_backoff
                    while True:
                        await asyncio.sleep(self._poll if self._available() else backoff)
                        try:
                            await self._poll_once(pairing)
                            backoff = self._min_backoff
                        except CoverUnavailableError as exc:
                            log.warning("Hub Velux injoignable (%s)", exc)
                            self._mark_unavailable()
                            backoff = min(backoff * 2, self._max_backoff)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning(
                    "Hub Velux : connexion impossible (%s) ; nouvel essai dans %.0f s",
                    _unavailable(exc),
                    backoff,
                )
            self._pairing = None
            self._mark_unavailable()
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, self._max_backoff)

    def _available(self) -> bool:
        return any(s.available for s in self._states.values())

    # -- commandes -------------------------------------------------------------------

    async def set_position(self, cover_id: str, position: int) -> None:
        cc = self._chars[cover_id]
        pairing = self._pairing
        if pairing is None:
            raise CoverUnavailableError("hub Velux non connecté")
        try:
            async with asyncio.timeout(self._timeout):
                status = await pairing.put_characteristics([(cc.aid, cc.target, position)])
        except Exception as exc:
            raise _unavailable(exc) from exc
        errors = [v for v in status.values() if v.get("status", 0) != 0]
        if errors:
            raise CoverUnavailableError(str(errors[0].get("description", errors[0])))
