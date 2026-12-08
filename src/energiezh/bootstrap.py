"""Assemblage de l'application à partir de la configuration (seul module qui connaît
tous les adaptateurs)."""

import os
from datetime import timedelta
from pathlib import Path

from energiezh import __version__
from energiezh.adapters.deye.source import DeyeSource, SolarmanReader
from energiezh.adapters.notify.ntfy import NtfyNotifier
from energiezh.adapters.storage.sqlite import SqliteHistoryStore
from energiezh.adapters.tic.protocol import TicMode
from energiezh.adapters.tic.serial_source import TicSerialSource, serial_opener
from energiezh.adapters.tic.simulator import Scenario, TicSimulatorSource
from energiezh.core.alerts import (
    AlertEngine,
    AlertService,
    BackupRule,
    InverterDownRule,
    LinkyDownRule,
    QuietHours,
    Rule,
    SurplusRule,
)
from energiezh.core.backup import BackupService
from energiezh.core.bus import EventBus
from energiezh.core.config import AppConfig
from energiezh.core.history import HistoryService
from energiezh.core.live import LiveState
from energiezh.core.recorder import Recorder
from energiezh.core.runtime import Runtime, Service
from energiezh.domain.clock import utcnow
from energiezh.domain.notification import Notification, Priority
from energiezh.ports.source import Source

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


ENV_DATA_DIR = "ENERGIEZH_DATA_DIR"


def storage_path(config: AppConfig) -> Path:
    if config.storage.path is not None:
        return config.storage.path
    return Path(os.environ.get(ENV_DATA_DIR, "data")) / "energiezh.sqlite"


def backup_dir(config: AppConfig) -> Path:
    if config.storage.backup_dir is not None:
        return config.storage.backup_dir
    return storage_path(config).parent / "backups"


def build_runtime(config: AppConfig) -> tuple[Runtime, HistoryService | None]:
    """Assemble sources, état en direct et, si activé, l'historique (enregistreur + service)."""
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
    if (alerts := build_alerts(config, live)) is not None:
        services.append(alerts)
    return Runtime(build_sources(config), live, bus, services), history


def build_notifier(config: AppConfig) -> NtfyNotifier | None:
    nc = config.notifications
    if nc.ntfy is None:
        return None
    return NtfyNotifier(nc.ntfy.server, nc.ntfy.topic, token=nc.ntfy.token, click_url=nc.click_url)


def build_alerts(config: AppConfig, live: LiveState) -> AlertService | None:
    """Règles d'alerte selon ce qui est configuré (spec 004). ``None`` sans ntfy."""
    notifier = build_notifier(config)
    if notifier is None:
        return None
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
            f"energiezh {__version__} a démarré",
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
