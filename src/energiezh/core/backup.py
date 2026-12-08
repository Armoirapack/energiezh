"""Sauvegarde nocturne de l'historique (HIS-07).

Chaque nuit, à l'heure choisie, une copie cohérente de la base est compressée dans un
dossier, et seules les plus récentes sont gardées. La copie hors du Pi (Google Drive)
est faite par le système, à partir de ce dossier (guide de déploiement, § 10).
"""

import asyncio
import gzip
import logging
import shutil
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from energiezh.domain.clock import Clock, utcnow
from energiezh.ports.store import SupportsBackup

log = logging.getLogger(__name__)

PREFIX = "energiezh-"
SUFFIX = ".sqlite.gz"


class BackupService:
    name = "sauvegarde"

    def __init__(
        self,
        store: SupportsBackup,
        directory: Path,
        tz: ZoneInfo,
        *,
        hour: int = 3,
        keep: int = 2,
        clock: Clock = utcnow,
    ) -> None:
        self._store = store
        self.directory = directory
        self._tz = tz
        self._at = time(hour, 15)
        self._keep = keep
        self._clock = clock

    def next_run(self, now: datetime) -> datetime:
        """Prochain passage, en heure locale (changements d'heure compris)."""
        local = now.astimezone(self._tz)
        candidate = datetime.combine(local.date(), self._at, self._tz)
        if candidate <= local:
            candidate = datetime.combine(local.date() + timedelta(days=1), self._at, self._tz)
        return candidate

    def backups(self) -> list[Path]:
        """Sauvegardes présentes, de la plus ancienne à la plus récente."""
        return sorted(self.directory.glob(f"{PREFIX}*{SUFFIX}"))

    def backup_now(self, now: datetime) -> Path:
        """Écrit ``energiezh-AAAA-MM-JJ.sqlite.gz`` (date locale), puis fait le ménage."""
        self.directory.mkdir(parents=True, exist_ok=True)
        day = now.astimezone(self._tz).date().isoformat()
        final = self.directory / f"{PREFIX}{day}{SUFFIX}"
        raw = self.directory / f".{PREFIX}{day}.sqlite.tmp"
        part = self.directory / f".{PREFIX}{day}{SUFFIX}.part"
        try:
            self._store.backup(raw)
            with raw.open("rb") as src, gzip.open(part, "wb", compresslevel=6) as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            part.replace(final)  # jamais de fichier à moitié écrit sous le nom final
        finally:
            raw.unlink(missing_ok=True)
            part.unlink(missing_ok=True)
        for old in self.backups()[: -self._keep]:
            old.unlink()
        return final

    async def run(self) -> None:
        while True:
            now = self._clock()
            await asyncio.sleep(max((self.next_run(now) - now).total_seconds(), 1.0))
            try:
                path = await asyncio.to_thread(self.backup_now, self._clock())
                log.info("Sauvegarde : %s (%d Ko)", path.name, path.stat().st_size // 1024)
            except Exception:
                log.exception("Sauvegarde impossible, nouvel essai la nuit prochaine")
