"""Port « journal des volets » et cache des données lues en ligne (spec 009, CSL-11)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class DecisionRecord:
    ts: datetime  # UTC
    cover_id: str
    cover_name: str
    rule: str  # C1…C4, T1, T2, P1…P3, ou « main » pour un mouvement fait à la main
    action: str  # ouvrir, fermer, position, bloque, main
    position: int | None  # position voulue (ou atteinte, pour « main »)
    reason: str
    applied: bool


class AdvisorStore(Protocol):
    def add(self, record: DecisionRecord, keep_since: datetime) -> None: ...

    def decisions(
        self, start: datetime, end: datetime, cover_id: str | None = None
    ) -> list[DecisionRecord]: ...

    def cache_get(self, key: str) -> tuple[datetime, str] | None: ...

    def cache_put(self, key: str, fetched: datetime, payload: str) -> None: ...
