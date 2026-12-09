"""Assemblage de l'application à partir de la configuration (seul module qui connaît
tous les adaptateurs)."""

import logging
import os
from datetime import timedelta
from pathlib import Path

from fluzh import __version__
from fluzh.adapters.deye.source import DeyeSource, SolarmanReader
from fluzh.adapters.notify.webpush import VapidKeys, WebPushNotifier
from fluzh.adapters.storage.push_sqlite import SqlitePushStore
from fluzh.adapters.storage.sqlite import SqliteHistoryStore
from fluzh.adapters.tic.protocol import TicMode
from fluzh.adapters.tic.serial_source import TicSerialSource, serial_opener
from fluzh.adapters.tic.simulator import Scenario, TicSimulatorSource
from fluzh.core.alerts import (
    AlertEngine,
    AlertService,
    BackupRule,
    InverterDownRule,
    LinkyDownRule,
    QuietHours,
    Rule,
    SurplusRule,
)
from fluzh.core.backup import BackupService
from fluzh.core.bus import EventBus
from fluzh.core.config import AppConfig
from fluzh.core.history import HistoryService
from fluzh.core.live import LiveState
from fluzh.core.recorder import Recorder
from fluzh.core.runtime import Runtime, Service
from fluzh.domain.clock import utcnow
from fluzh.domain.notification import Notification, Priority
from fluzh.ports.notifier import Notifier
from fluzh.ports.source import Source

log = logging.getLogger(__name__)

LINKY = "linky"
DEYE = "deye"


def build_sources(config: AppConfig) -> list[Source]:
    sources: list[Source] = []
    if config.linky is not None:
        lk = config.linky
        if lk.source == "serial":
            port = lk.serial_port
            modes = (
                [TicMode.STANDARD, TicMode.HISTORIQUE] if lk.mode == "auto" else [TicMode(lk.mode)]
            )
            sources.append(
                TicSerialSource(lambda mode: serial_opener(port, mode)(), modes, name=LINKY)
            )
        else:
            sources.append(
                TicSimulatorSource(Scenario(lk.scenario), name=LINKY, interval_s=lk.interval_s)
            )
    if config.deye is not None:
        dy = config.deye
        reader = SolarmanReader(dy.host, dy.logger_serial, dy.port, dy.timeout_s)
        sources.append(DeyeSource(reader, name=DEYE, poll_interval_s=dy.poll_interval_s))
    return sources


ENV_DATA_DIR = "FLUZH_DATA_DIR"


def storage_path(config: AppConfig) -> Path:
    if config.storage.path is not None:
        return config.storage.path
    return Path(os.environ.get(ENV_DATA_DIR, "data")) / "fluzh.sqlite"


def vapid_dir(config: AppConfig) -> Path:
    """Clés des notifications web, à côté de la base (WPN-06)."""
    return storage_path(config).parent / "vapid"


def backup_dir(config: AppConfig) -> Path:
    if config.storage.backup_dir is not None:
        return config.storage.backup_dir
    return storage_path(config).parent / "backups"


def build_runtime(
    config: AppConfig, push: WebPushNotifier | None = None
) -> tuple[Runtime, HistoryService | None]:
    """Assemble sources, état en direct et, si activé, l'historique (enregistreur + service)
    et les alertes (envoyées par ``push``)."""
    max_age = {LINKY: timedelta(minutes=2)}  # WEB-04
    if config.deye is not None:
        max_age[DEYE] = max(
            timedelta(minutes=3), timedelta(seconds=3 * config.deye.poll_interval_s)
        )
    live = LiveState(max_age=max_age, linky_source=LINKY, production_source=DEYE)
    bus = EventBus()
    services: list[Service] = []
    history: HistoryService | None = None
    if config.storage.enabled:
        store = SqliteHistoryStore(storage_path(config))
        recorder = Recorder(store, retention_days=config.storage.sample_retention_days)
        bus.add_listener(recorder.on_event)
        services.append(recorder)
        if config.storage.backup_enabled:
            services.append(
                BackupService(
                    store,
                    backup_dir(config),
                    config.tz,
                    hour=config.storage.backup_hour,
                    keep=config.storage.backup_keep,
                )
            )
        history = HistoryService(store, config.tz, linky_source=LINKY, production_source=DEYE)
    if push is not None:
        services.append(build_alerts(config, live, push))
    return Runtime(build_sources(config), live, bus, services), history


def build_push(config: AppConfig) -> WebPushNotifier | None:
    """Notifications web (spec 006) ; ``None``, avec un message, si elles sont désactivées."""
    wp = config.notifications.webpush
    if wp is None:
        log.info("Notifications désactivées (pas de section notifications.webpush)")
        return None
    if not config.storage.enabled:
        log.warning("Notifications désactivées : elles demandent storage.enabled: true")
        return None
    keys = VapidKeys.load(vapid_dir(config))
    if keys is None:
        log.warning(
            "Notifications désactivées : clés absentes dans %s. Créez-les avec « fluzh push-keys »",
            vapid_dir(config),
        )
        return None
    return WebPushNotifier(
        SqlitePushStore(storage_path(config)),
        keys,
        wp.contact,
        click_url=config.notifications.click_url,
    )


def build_alerts(config: AppConfig, live: LiveState, notifier: Notifier) -> AlertService:
    """Règles d'alerte selon ce qui est configuré (spec 004)."""
    nc = config.notifications
    rules: list[Rule] = []
    if config.linky is not None:
        rules.append(SurplusRule(nc.surplus_min_w, linky=LINKY, production=DEYE))
        rules.append(LinkyDownRule(LINKY))
    if config.deye is not None:
        rules.append(InverterDownRule(DEYE))
    if config.storage.enabled and config.storage.backup_enabled:
        rules.append(BackupRule(backup_dir(config), started_at=utcnow()))
    startup = (
        Notification(
            f"Fluzh {__version__} a démarré",
            f"{len(rules)} règles d'alerte surveillées.",
            Priority.LOW,
            ("rocket",),
        )
        if nc.startup
        else None
    )
    return AlertService(
        AlertEngine(rules),
        notifier,
        live,
        config.tz,
        quiet=QuietHours(nc.quiet_start, nc.quiet_end),
        startup=startup,
    )
