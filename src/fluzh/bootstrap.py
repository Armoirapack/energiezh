"""Assemblage de l'application à partir de la configuration (seul module qui connaît
tous les adaptateurs)."""

import logging
import os
from datetime import timedelta
from pathlib import Path

from fluzh import __version__
from fluzh.adapters.deye.source import DeyeSource, SolarmanReader
from fluzh.adapters.notify.webpush import VapidKeys, WebPushNotifier
from fluzh.adapters.school.education import EducationCalendar
from fluzh.adapters.storage.advisor_sqlite import SqliteAdvisorStore
from fluzh.adapters.storage.forecast_sqlite import SqliteForecastStore
from fluzh.adapters.storage.push_sqlite import SqlitePushStore
from fluzh.adapters.storage.settings_sqlite import SqliteSettingsStore
from fluzh.adapters.storage.sqlite import SqliteHistoryStore
from fluzh.adapters.tic.protocol import TicMode
from fluzh.adapters.tic.serial_source import TicSerialSource, serial_opener
from fluzh.adapters.tic.simulator import Scenario, TicSimulatorSource
from fluzh.adapters.velux.homekit import HomeKitCovers, aiohomekit_opener, read_pairing_file
from fluzh.adapters.velux.simulator import SimulatedCovers
from fluzh.adapters.weather.openmeteo import OpenMeteo, OpenMeteoIrradiance
from fluzh.adapters.weather.piaf import PiafNowcast
from fluzh.core.advisor import CoverAdvisor, SchoolCalendarService, WeatherService
from fluzh.core.alerts import (
    AlertEngine,
    AlertService,
    BackupRule,
    InverterDownRule,
    LinkyDownRule,
    QuietHours,
    Rule,
    SurplusRule,
    WeatherDownRule,
)
from fluzh.core.backup import BackupService
from fluzh.core.bus import EventBus
from fluzh.core.config import AppConfig
from fluzh.core.covers import CoverService
from fluzh.core.forecast import ProductionForecastService
from fluzh.core.history import HistoryService
from fluzh.core.live import LiveState
from fluzh.core.nowcast import RainNowcastService
from fluzh.core.recorder import Recorder
from fluzh.core.rules import Place
from fluzh.core.runtime import Runtime, Service
from fluzh.core.settings import SettingsService, catalog
from fluzh.domain.clock import utcnow
from fluzh.domain.notification import Notification, Priority
from fluzh.ports.advisor import AdvisorStore
from fluzh.ports.cover import CoverDriver
from fluzh.ports.forecast import ForecastStore
from fluzh.ports.notifier import Notifier
from fluzh.ports.source import Source
from fluzh.ports.weather import (
    IrradianceProvider,
    RainNowcastProvider,
    SchoolCalendarProvider,
    WeatherProvider,
)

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


def pairing_file(config: AppConfig) -> Path:
    """Clés d'appairage du hub Velux, à côté de la base (VLX-08)."""
    if config.velux is not None and config.velux.pairing_file is not None:
        return config.velux.pairing_file
    return storage_path(config).parent / "velux" / "pairing.json"


def meteofrance_key_file(config: AppConfig) -> Path:
    """Clé du portail Météo-France, à côté de la base (PLU-01)."""
    if config.meteofrance.key_file is not None:
        return config.meteofrance.key_file
    return storage_path(config).parent / "meteofrance.key"


def build_rain(config: AppConfig) -> PiafNowcast | None:
    """Pluie dans l'heure Météo-France (spec 011) ; ``None``, avec un message, sans clé.
    La clé n'apparaît jamais dans les journaux (PLU-01)."""
    path = meteofrance_key_file(config)
    try:
        key = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        log.info("Pluie dans l'heure désactivée : pas de clé Météo-France (%s absent)", path)
        return None
    except (OSError, UnicodeDecodeError) as exc:
        log.warning(
            "Pluie dans l'heure désactivée : clé Météo-France illisible (%s : %s)",
            path,
            type(exc).__name__,
        )
        return None
    try:
        provider = PiafNowcast(key)
    except ValueError as exc:
        log.warning("Pluie dans l'heure désactivée : %s (%s)", exc, path)
        return None
    if provider.expires is None:
        log.info("Pluie dans l'heure : clé Météo-France lue (date d'expiration inconnue)")
    else:
        log.info(
            "Pluie dans l'heure : clé Météo-France lue, valable jusqu'au %s",
            provider.expires.astimezone(config.tz).strftime("%d/%m/%Y"),
        )
    return provider


def build_cover_driver(config: AppConfig) -> CoverDriver | None:
    """Volets (spec 007) ; ``None``, avec un message, s'ils ne sont pas utilisables (VLX-09)."""
    vc = config.velux
    if vc is None:
        log.info("Volets désactivés (pas de section velux)")
        return None
    if vc.mode == "simulator":
        return SimulatedCovers(vc.volets)
    path = pairing_file(config)
    try:
        pairing = read_pairing_file(path)
    except FileNotFoundError:
        log.warning("Volets désactivés : pas d'appairage dans %s (« fluzh velux-pair »)", path)
        return None
    except (OSError, ValueError) as exc:
        log.warning("Volets désactivés : appairage illisible dans %s (%s)", path, exc)
        return None
    return HomeKitCovers(aiohomekit_opener(pairing), vc.volets)


def build_settings(config: AppConfig) -> SettingsService:
    """Réglages d'usage (spec 008), dans la base ; en mémoire si le stockage est désactivé."""
    if config.storage.enabled:
        return SettingsService(SqliteSettingsStore(storage_path(config)), catalog(config))
    log.warning("Réglages non conservés : storage.enabled est à false (perdus au redémarrage)")
    return SettingsService(SqliteSettingsStore(":memory:"), catalog(config))


def build_runtime(
    config: AppConfig,
    push: WebPushNotifier | None = None,
    covers: CoverDriver | None = None,
    settings: SettingsService | None = None,
) -> tuple[Runtime, HistoryService | None]:
    """Assemble sources, état en direct et, si activé, l'historique (enregistreur + service),
    les alertes (envoyées par ``push``) et les volets (``covers``)."""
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
    cover_service = None
    advisor = None
    if covers is not None:
        names = (lambda cid, name: settings.cover(cid, name).name) if settings else None
        cover_service = CoverService(covers, bus, names=names)
        if settings is not None:
            advisor = build_advisor(
                config, cover_service, settings, notifier=push, rain=build_rain(config)
            )
    if advisor is not None:
        bus.add_listener(advisor.on_event)
        services.extend([advisor.weather, advisor.calendar, advisor])
        if advisor.rain is not None:
            services.append(advisor.rain)
    forecast = build_forecast(config, settings, history) if settings is not None else None
    if forecast is not None:
        services.append(forecast)
    if push is not None:
        services.append(build_alerts(config, live, push, settings, advisor))
    runtime = Runtime(build_sources(config), live, bus, services, cover_service, advisor, forecast)
    return runtime, history


def build_advisor(
    config: AppConfig,
    covers: CoverService,
    settings: SettingsService,
    *,
    store: AdvisorStore | None = None,
    weather: WeatherProvider | None = None,
    school: SchoolCalendarProvider | None = None,
    notifier: Notifier | None = None,
    rain: RainNowcastProvider | None = None,
) -> CoverAdvisor | None:
    """Mode conseil des volets (spec 009) ; ``None``, avec un message, sans coordonnées."""
    if config.location is None:
        log.warning(
            "Mode conseil des volets désactivé : pas de coordonnées (section location "
            "de fluzh.yaml). Le pilotage manuel continue."
        )
        return None
    if store is None:
        if config.storage.enabled:
            store = SqliteAdvisorStore(storage_path(config))
        else:
            log.warning("Journal des volets non conservé : storage.enabled est à false")
            store = SqliteAdvisorStore(":memory:")
    loc = config.location
    weather_service = WeatherService(
        weather or OpenMeteo(config.timezone), store, loc.latitude, loc.longitude
    )
    calendar = SchoolCalendarService(school or EducationCalendar(config.tz), store)
    nowcast = None
    if rain is not None:
        nowcast = RainNowcastService(rain, store, loc.latitude, loc.longitude, expires=rain.expires)
    return CoverAdvisor(
        covers,
        settings,
        weather_service,
        calendar,
        store,
        Place(loc.latitude, loc.longitude, config.tz),
        production_source=DEYE if config.deye is not None else None,
        notifier=notifier,
        rain=nowcast,
    )


def build_forecast(
    config: AppConfig,
    settings: SettingsService,
    history: HistoryService | None,
    *,
    store: ForecastStore | None = None,
    provider: IrradianceProvider | None = None,
) -> ProductionForecastService | None:
    """Prévisions de production (spec 010) ; ``None``, avec un message, sans coordonnées
    (PRD-09)."""
    if config.location is None:
        log.warning(
            "Prévisions de production désactivées : pas de coordonnées (section location "
            "de fluzh.yaml)."
        )
        return None
    if store is None:
        if config.storage.enabled:
            store = SqliteForecastStore(storage_path(config))
        else:
            log.warning("Prévisions non conservées : storage.enabled est à false")
            store = SqliteForecastStore(":memory:")
    loc = config.location
    return ProductionForecastService(
        provider or OpenMeteoIrradiance(),
        store,
        settings,
        Place(loc.latitude, loc.longitude, config.tz),
        history,
        production_source=DEYE,
    )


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


def build_alerts(
    config: AppConfig,
    live: LiveState,
    notifier: Notifier,
    settings: SettingsService | None = None,
    advisor: CoverAdvisor | None = None,
) -> AlertService:
    """Règles d'alerte selon ce qui est configuré (spec 004) ; réglages à chaud (REG-06)."""
    nc = config.notifications
    rules: list[Rule] = []
    if config.linky is not None:
        rules.append(
            SurplusRule(
                nc.surplus_min_w,
                linky=LINKY,
                production=DEYE,
                min_w_source=(
                    (lambda: settings.number("alertes.surplus_min")) if settings else None
                ),
            )
        )
        rules.append(LinkyDownRule(LINKY))
    if config.deye is not None:
        rules.append(InverterDownRule(DEYE))
    if config.storage.enabled and config.storage.backup_enabled:
        rules.append(BackupRule(backup_dir(config), started_at=utcnow()))
    if advisor is not None:
        rules.append(WeatherDownRule(advisor.weather.age))
    startup = Notification(
        f"Fluzh {__version__} a démarré",
        f"{len(rules)} règles d'alerte surveillées.",
        Priority.LOW,
        ("rocket",),
    )
    if settings is None:
        return AlertService(
            AlertEngine(rules),
            notifier,
            live,
            config.tz,
            quiet=QuietHours(nc.quiet_start, nc.quiet_end),
            startup=startup if nc.startup else None,
        )
    s = settings
    return AlertService(
        AlertEngine(rules),
        notifier,
        live,
        config.tz,
        quiet=lambda: QuietHours(s.time("alertes.calme_debut"), s.time("alertes.calme_fin")),
        startup=startup,
        startup_enabled=lambda: bool(s.get("alertes.demarrage")),
    )
