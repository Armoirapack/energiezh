"""Chargement et validation de la configuration (fichier YAML)."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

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


class AppConfig(_Strict):
    log_level: LogLevel = "INFO"
    web: WebConfig = WebConfig()
    linky: LinkyConfig | None = None
    deye: DeyeConfig | None = None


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
