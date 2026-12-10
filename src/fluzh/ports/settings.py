"""Port « réglages » : valeurs modifiées depuis l'interface et leur historique (spec 008)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class SettingChange:
    """Une ligne de l'historique (REG-03). Valeurs en JSON ; ``None`` = valeur par défaut."""

    ts: datetime
    email: str
    key: str
    old: str | None
    new: str | None


class SettingsStore(Protocol):
    def load(self) -> dict[str, str]:
        """Valeurs enregistrées (clé → JSON). Une clé absente prend sa valeur par défaut."""
        ...

    def save(self, changes: list[SettingChange], keep_since: datetime) -> None:
        """Enregistre les changements et leur historique, tous ou aucun.

        ``new = None`` efface la valeur enregistrée (retour à la valeur par défaut).
        L'historique antérieur à ``keep_since`` est supprimé.
        """
        ...

    def history(self, limit: int) -> list[SettingChange]:
        """Derniers changements, du plus récent au plus ancien."""
        ...
