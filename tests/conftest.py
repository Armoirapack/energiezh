import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from fluzh.domain.events import Event, SourceStatus
from fluzh.domain.measurement import Measurement

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 7, 14, 41, 17, tzinfo=UTC)


class Collector:
    """Publisher de test : garde tous les événements publiés."""

    def __init__(self) -> None:
        self.events: list[Event] = []

    def publish(self, event: Event) -> None:
        self.events.append(event)

    @property
    def measurements(self) -> list[Measurement]:
        return [e for e in self.events if isinstance(e, Measurement)]

    @property
    def statuses(self) -> list[SourceStatus]:
        return [e for e in self.events if isinstance(e, SourceStatus)]

    def last(self, metric: str) -> float:
        return [m.value for m in self.measurements if m.metric == metric][-1]


@pytest.fixture
def collector() -> Collector:
    return Collector()


def fixed_clock() -> datetime:
    return NOW


def deye_registers() -> dict[int, int]:
    raw = json.loads((FIXTURES / "deye_registers_2026-12-07.json").read_text(encoding="utf-8"))
    return {int(k, 16): v for k, v in raw.items()}


async def wait_until(condition: Callable[[], bool], timeout: float = 3.0) -> None:
    """Attend qu'une condition soit vraie (tests de boucles asynchrones)."""
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.005)


@pytest.fixture(autouse=True)
def _no_real_push(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aucun test n'envoie de vraie notification web (Apple, Google…)."""

    def refuse(url: str, *args: object) -> int:
        raise AssertionError(f"envoi réseau interdit pendant les tests : {url}")

    monkeypatch.setattr("fluzh.adapters.notify.webpush.http_post", refuse)
