"""Port « prévisions de production » (spec 010, PRD-05)."""

from datetime import date, datetime
from typing import Protocol

from fluzh.domain.weather import HourForecast


class ForecastStore(Protocol):
    def save_snapshot(
        self, day: date, hours: list[HourForecast], made_at: datetime, keep_since: date
    ) -> None:
        """Garde la prévision d'un jour telle qu'elle était la veille au soir."""
        ...

    def snapshot(self, day: date) -> list[HourForecast]: ...

    def snapshot_days(self, start: date, end: date) -> dict[date, list[HourForecast]]: ...

    def cache_get(self, key: str) -> tuple[datetime, str] | None: ...

    def cache_put(self, key: str, fetched: datetime, payload: str) -> None: ...
