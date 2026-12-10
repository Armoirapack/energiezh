"""Vacances scolaires : jeu de données « Calendrier scolaire » de data.education.gouv.fr
(spec 009, CSL-03). Aucune donnée de la maison n'est envoyée."""

from datetime import date, datetime
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fluzh.adapters.http import JsonGetter, json_getter
from fluzh.domain.school import Holiday

BASE_URL = (
    "https://data.education.gouv.fr/api/explore/v2.1/catalog/datasets/"
    "fr-en-calendrier-scolaire/records"
)
PAGE = 100


def calendar_url(zone: str, since: date, offset: int = 0) -> str:
    query = {
        "where": f'zones="{zone}" and end_date>="{since.isoformat()}"',
        "order_by": "start_date",
        "limit": PAGE,
        "offset": offset,
    }
    return f"{BASE_URL}?{urlencode(query)}"


def _local_day(value: str, tz: ZoneInfo) -> date:
    return datetime.fromisoformat(value).astimezone(tz).date()


def parse_holidays(rows: list[Any], tz: ZoneInfo) -> list[Holiday]:
    """Une période par vacances ; les lignes « Enseignants » sont ignorées. Les dates du
    jeu sont des minuits locaux écrits en UTC : début inclus, reprise exclue."""
    seen: set[Holiday] = set()
    for row in rows:
        if row.get("population") == "Enseignants":
            continue
        start, end = row.get("start_date"), row.get("end_date")
        if not (start and end):
            continue
        h = Holiday(_local_day(start, tz), _local_day(end, tz), str(row.get("description", "")))
        if h.start < h.end:
            seen.add(h)
    return sorted(seen, key=lambda h: (h.start, h.end))


class EducationCalendar:
    """Implémente ``SchoolCalendarProvider``."""

    def __init__(
        self,
        tz: ZoneInfo,
        *,
        zone: str = "Zone B",
        get: JsonGetter | None = None,
        today: date | None = None,
    ) -> None:
        self._tz = tz
        self._zone = zone
        self._get = get or json_getter()
        self._today = today

    async def fetch(self) -> list[Holiday]:
        today = self._today or datetime.now(self._tz).date()
        since = date(today.year - 1, 9, 1)
        rows: list[Any] = []
        for page in range(10):
            data = await self._get(calendar_url(self._zone, since, page * PAGE))
            batch = data.get("results", []) if isinstance(data, dict) else []
            rows.extend(batch)
            if len(batch) < PAGE:
                break
        return parse_holidays(rows, self._tz)
