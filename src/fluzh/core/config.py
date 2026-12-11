"""Chargement et validation de la configuration (fichier YAML)."""

from datetime import time
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class ConfigError(Exception):
    """Configuration absente, illisible ou invalide."""


class _Strict(BaseModel):
    # Refuse les clés inconnues : une faute de frappe dans le YAML doit être signalée.
    model_config = ConfigDict(extra="forbid", frozen=True)


class WebConfig(_Strict):
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)


def _normalized_emails(value: tuple[str, ...]) -> tuple[str, ...]:
    emails = tuple(e.strip().lower() for e in value)
    bad = [e for e in emails if "@" not in e or e.startswith("@") or e.endswith("@")]
    if bad:
        raise ValueError(f"adresses invalides : {', '.join(bad)}")
    return emails


class AuthConfig(_Strict):
    """Contrôle d'accès (spec 005). ``none`` : développement uniquement (FAM-04)."""

    mode: Literal["none", "cloudflare_access"] = "none"
    team_domain: str | None = Field(
        default=None, pattern=r"^[a-z0-9-]+\.cloudflareaccess\.com$"
    )  # ex. maison.cloudflareaccess.com
    audience: str | None = Field(default=None, min_length=16)  # étiquette AUD de l'application
    allowed_emails: tuple[str, ...] = ()  # mêmes adresses que la règle Access (FAM-02)

    _emails = field_validator("allowed_emails")(_normalized_emails)

    @model_validator(mode="after")
    def _complete_when_enabled(self) -> "AuthConfig":
        if self.mode == "cloudflare_access":
            missing = [
                name
                for name, val in (
                    ("team_domain", self.team_domain),
                    ("audience", self.audience),
                    ("allowed_emails", self.allowed_emails),
                )
                if not val
            ]
            if missing:
                raise ValueError(
                    f"auth.mode cloudflare_access : à renseigner : {', '.join(missing)}"
                )
        return self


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
    path: Path | None = None  # défaut : $FLUZH_DATA_DIR/fluzh.sqlite (./data en dev)
    sample_retention_days: int = Field(default=400, ge=1)
    # Sauvegarde nocturne (HIS-07) ; défaut : dossier « backups » à côté de la base
    backup_enabled: bool = True
    backup_dir: Path | None = None
    backup_hour: int = Field(default=3, ge=0, le=23)  # heure locale
    backup_keep: int = Field(default=2, ge=1)


class WebPushConfig(_Strict):
    """Notifications web (spec 006). Chacun les active lui-même sur ses appareils (WPN-11)."""

    contact: str = Field(pattern=r"^(mailto:[^@\s]+@[^@\s]+|https://\S+)$")  # exigé (VAPID)


def _clock_time(value: object) -> object:
    """Accepte « 22:00 » écrit sans guillemets : le YAML le lit comme 22 * 60 + 0 = 1320."""
    if isinstance(value, int) and not isinstance(value, bool):
        hours, minutes = divmod(value, 60)
        return time(hours, minutes)
    return value


class NotificationsConfig(_Strict):
    webpush: WebPushConfig | None = None  # sans cette section : aucune notification
    click_url: str = "/"  # page ouverte en touchant la notification (WPN-08)
    quiet_start: time = time(22)
    quiet_end: time = time(7)
    startup: bool = True
    surplus_min_w: float = Field(default=100.0, gt=0)

    _quiet_times = field_validator("quiet_start", "quiet_end", mode="before")(_clock_time)


class VeluxConfig(_Strict):
    """Volets Velux (spec 007). Sans cette section, pas de volets (VLX-09)."""

    mode: Literal["homekit", "simulator"] = "homekit"
    pairing_file: Path | None = None  # défaut : velux/pairing.json à côté de la base (VLX-08)
    # numéro de série → nom affiché, dans l'ordre d'affichage (VLX-03) ; jamais dans le dépôt
    volets: dict[str, str] = Field(default_factory=dict)


class LocationConfig(_Strict):
    """Coordonnées de la maison (spec 009, CSL-14) ; dans fluzh.yaml seulement, jamais dans
    le dépôt. Arrondies à 0,01° avant tout envoi à Open-Meteo."""

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class MeteoFranceConfig(_Strict):
    """Pluie dans l'heure (spec 011). La clé est un secret, rangée dans un fichier à part,
    jamais dans fluzh.yaml (PLU-01)."""

    key_file: Path | None = None  # défaut : meteofrance.key à côté de la base


class AppConfig(_Strict):
    log_level: LogLevel = "INFO"
    timezone: str = "Europe/Paris"
    web: WebConfig = WebConfig()
    auth: AuthConfig = AuthConfig()
    storage: StorageConfig = StorageConfig()
    notifications: NotificationsConfig = NotificationsConfig()
    linky: LinkyConfig | None = None
    deye: DeyeConfig | None = None
    velux: VeluxConfig | None = None
    location: LocationConfig | None = None  # sans coordonnées : pas de mode conseil
    meteofrance: MeteoFranceConfig = MeteoFranceConfig()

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
