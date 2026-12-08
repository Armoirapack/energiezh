"""Chargement et validation de la configuration (fichier YAML)."""

from datetime import time
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class ConfigError(Exception):
    """Configuration absente, illisible ou invalide."""


class _Strict(BaseModel):
    # Refuse les clés inconnues : une faute de frappe dans le YAML doit être signalée.
    model_config = ConfigDict(extra="forbid", frozen=True)


class WebConfig(_Strict):
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)


class LinkyConfig(_Strict):
    source: Literal["simulator", "serial"] = "simulator"
    serial_port: str = "/dev/ttyTIC"
    mode: Literal["auto", "standard", "historique"] = "auto"  # auto : détection (LNK-08)
    scenario: Literal["nuit", "jour", "injection", "cycle"] = "cycle"
    interval_s: float = Field(default=2.0, gt=0)  # simulateur uniquement


class DeyeConfig(_Strict):
    host: str
    logger_serial: int = Field(gt=0, description="n° de série du module WiFi (pas de l'onduleur)")
    port: int = Field(default=8899, ge=1, le=65535)
    poll_interval_s: float = Field(default=60.0, ge=30.0)  # DEY-03
    timeout_s: float = Field(default=10.0, gt=0)


class StorageConfig(_Strict):
    enabled: bool = True
    path: Path | None = None  # défaut : $ENERGIEZH_DATA_DIR/energiezh.sqlite (./data en dev)
    sample_retention_days: int = Field(default=400, ge=1)
    # Sauvegarde nocturne (HIS-07) ; défaut : dossier « backups » à côté de la base
    backup_enabled: bool = True
    backup_dir: Path | None = None
    backup_hour: int = Field(default=3, ge=0, le=23)  # heure locale
    backup_keep: int = Field(default=2, ge=1)


class NtfyConfig(_Strict):
    server: str = "https://ntfy.sh"
    topic: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")  # secret : seulement sur le Pi
    token: str | None = None


def _clock_time(value: object) -> object:
    """Accepte « 22:00 » écrit sans guillemets : le YAML le lit comme 22 * 60 + 0 = 1320."""
    if isinstance(value, int) and not isinstance(value, bool):
        hours, minutes = divmod(value, 60)
        return time(hours, minutes)
    return value


class NotificationsConfig(_Strict):
    ntfy: NtfyConfig | None = None  # sans ntfy : aucune notification
    click_url: str | None = None  # page ouverte en touchant la notification
    quiet_start: time = time(22)
    quiet_end: time = time(7)
    startup: bool = True
    surplus_min_w: float = Field(default=100.0, gt=0)

    _quiet_times = field_validator("quiet_start", "quiet_end", mode="before")(_clock_time)


class AppConfig(_Strict):
    log_level: LogLevel = "INFO"
    timezone: str = "Europe/Paris"
    web: WebConfig = WebConfig()
    storage: StorageConfig = StorageConfig()
    notifications: NotificationsConfig = NotificationsConfig()
    linky: LinkyConfig | None = None
    deye: DeyeConfig | None = None

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"fuseau horaire inconnu : {value}") from exc
        return value

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


def load_config(path: Path | None) -> AppConfig:
    """Charge la configuration.

    Sans chemin, renvoie la configuration par défaut. Un fichier vide est accepté
    (valeurs par défaut).

    Raises:
        ConfigError: fichier introuvable, YAML invalide ou valeurs incorrectes.
    """
    if path is None:
        return AppConfig()
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"Fichier de configuration introuvable : {path}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"YAML invalide dans {path} : {exc}") from exc
    if raw is None:
        return AppConfig()
    if not isinstance(raw, dict):
        raise ConfigError(f"{path} doit contenir un dictionnaire YAML à la racine.")
    try:
        return AppConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"Configuration invalide dans {path} :\n{exc}") from exc
