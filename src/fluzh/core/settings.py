"""Réglages d'usage modifiables depuis l'interface (spec 008, ADR 0011).

Le catalogue (clés, bornes, défauts) est défini ici et nulle part ailleurs (REG-01).
Les valeurs circulent au format JSON de l'API : heure « HH:MM », nombres, booléens,
texte, liste de jours. Une valeur égale à son défaut n'est pas gardée en base : un
changement de défaut dans une version future s'applique donc aussi.
"""

import json
import logging
import re
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from typing import Any, Literal

from fluzh.core.config import AppConfig
from fluzh.domain.clock import Clock, utcnow
from fluzh.ports.settings import SettingChange, SettingsStore

log = logging.getLogger(__name__)

type Json = str | int | float | bool | list[str] | list[dict[str, Any]]
Kind = Literal["time", "int", "float", "bool", "choice", "days", "tariffs"]

TIME_FORMAT = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
COVER_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
NAME_MAX = 40
TARIFF_LABEL_MAX = 60
TARIFF_PRICE_MAX = 2.0  # €/kWh : au-delà, faute de frappe
HISTORY_KEEP = timedelta(days=730)  # REG-03 : 2 ans

PROFILES = (("normal", "Normal"), ("chambre", "Chambre"))
NO_SCHOOL_DAYS = (
    ("week-end", "Week-end"),
    ("feries", "Jours fériés"),
    ("vacances", "Vacances scolaires (zone B)"),
)


class SettingsError(ValueError):
    """Valeur refusée ; le message est destiné à l'utilisateur (REG-01)."""


@dataclass(frozen=True, slots=True)
class SettingDef:
    key: str
    group: str
    label: str
    kind: Kind
    default: Json
    unit: str = ""
    min: float | None = None
    max: float | None = None
    step: float | None = None
    options: tuple[tuple[str, str], ...] = ()
    help: str = ""
    disabled: tuple[str, ...] = ()  # options visibles mais pas encore disponibles


def _hm(t: time) -> str:
    return f"{t.hour:02d}:{t.minute:02d}"


def parse_time(value: str) -> time:
    m = TIME_FORMAT.match(value)
    if not m:
        raise SettingsError(f"heure attendue au format HH:MM : {value!r}")
    return time(int(m[1]), int(m[2]))


def catalog(config: AppConfig) -> list[SettingDef]:
    """Tous les réglages généraux. Alertes : valeurs de ``fluzh.yaml`` comme défauts (REG-07)."""
    nc = config.notifications
    return [
        SettingDef(
            "volets.mode",
            "Volets",
            "Mode des automatismes",
            "choice",
            "conseil",
            options=(
                ("conseil", "Conseil : Fluzh note ce qu'il ferait"),
                ("actif", "Actif : les volets « Automatique » bougent seuls"),
            ),
            help="En mode conseil, Fluzh note dans le journal ce qu'il ferait, sans bouger "
            "les volets. En mode actif, seuls les volets dont l'interrupteur « Automatique » "
            "est allumé bougent seuls ; repasser en conseil arrête tout dans la minute.",
        ),
        SettingDef(
            "horaires.ouverture_min",
            "Horaires",
            "Ouverture le matin, pas avant (P1)",
            "time",
            "07:30",
            min=5 * 60,
            max=11 * 60,
            help="Les volets s'ouvrent au lever du soleil, mais pas avant cette heure.",
        ),
        SettingDef(
            "horaires.ouverture_chambre",
            "Horaires",
            "Ouverture des chambres les jours sans école (P2)",
            "time",
            "12:00",
            min=7 * 60,
            max=15 * 60,
        ),
        SettingDef(
            "horaires.jours_sans_ecole",
            "Horaires",
            "Jours sans école pour le profil chambre (P2)",
            "days",
            [k for k, _ in NO_SCHOOL_DAYS],
            options=NO_SCHOOL_DAYS,
        ),
        SettingDef(
            "horaires.decalage_fermeture",
            "Horaires",
            "Fermeture le soir, après le coucher du soleil (P3)",
            "int",
            15,
            unit="min",
            min=-60,
            max=120,
            step=5,
        ),
        SettingDef(
            "climat.chaleur_seuil",
            "Climat",
            "Seuil de chaleur : température maximale prévue (C4)",
            "float",
            24.0,
            unit="°C",
            min=15,
            max=40,
            step=0.5,
        ),
        SettingDef(
            "climat.ensoleillement_min",
            "Climat",
            "Journée ensoleillée : ensoleillement prévu minimal (C4)",
            "float",
            4.0,
            unit="h",
            min=0,
            max=12,
            step=0.5,
        ),
        SettingDef(
            "climat.soleil_panneaux",
            "Climat",
            "Plein soleil : production des panneaux à partir de (C4)",
            "int",
            1200,
            unit="W",
            min=100,
            max=5000,
            step=50,
            help="Moyenne sur 15 minutes. Les panneaux, orientés comme les Velux, "
            "mesurent le soleil réel. Sans mesure (nuit, onduleur muet), Fluzh suit "
            "la prévision d'ensoleillement.",
        ),
        SettingDef(
            "climat.azimut_debut",
            "Climat",
            "Façade au soleil : azimut du soleil, début (C4)",
            "int",
            46,
            unit="°",
            min=0,
            max=360,
            help="Pan des Velux tourné vers 136° (sud-est) : soleil sur la façade de 46° à 226°.",
        ),
        SettingDef(
            "climat.azimut_fin",
            "Climat",
            "Façade au soleil : azimut du soleil, fin (C4)",
            "int",
            226,
            unit="°",
            min=0,
            max=360,
        ),
        SettingDef(
            "climat.hauteur_min",
            "Climat",
            "Façade au soleil : hauteur minimale du soleil (C4)",
            "int",
            5,
            unit="°",
            min=0,
            max=30,
        ),
        SettingDef(
            "climat.pluie_seuil",
            "Climat",
            "Pluie moyenne ou forte, à partir de (C3)",
            "float",
            2.5,
            unit="mm/h",
            min=0.5,
            max=20,
            step=0.5,
        ),
        SettingDef(
            "climat.pluie_delai",
            "Climat",
            "Réouverture après la fin de la pluie (C3)",
            "int",
            60,
            unit="min",
            min=15,
            max=240,
            step=15,
        ),
        SettingDef(
            "climat.orage_horizon",
            "Climat",
            "Orage ou grêle : fermer s'ils sont prévus dans les (C2)",
            "int",
            3,
            unit="h",
            min=1,
            max=6,
        ),
        SettingDef(
            "climat.gel_seuil",
            "Climat",
            "Gel : température à partir de laquelle on ne bouge plus (C1)",
            "float",
            1.0,
            unit="°C",
            min=-5,
            max=5,
            step=0.5,
        ),
        SettingDef(
            "climat.respect_main",
            "Climat",
            "Réouverture à la main pendant une protection : respectée pendant",
            "int",
            60,
            unit="min",
            min=0,
            max=240,
            step=15,
        ),
        SettingDef(
            "batterie.quota_ete",
            "Batterie",
            "Mouvements automatiques par volet et par jour, d'avril à septembre (T2)",
            "int",
            6,
            min=2,
            max=20,
        ),
        SettingDef(
            "batterie.quota_hiver",
            "Batterie",
            "Mouvements automatiques par volet et par jour, d'octobre à mars (T2)",
            "int",
            4,
            min=2,
            max=20,
        ),
        SettingDef(
            "panneaux.puissance_crete",
            "Panneaux",
            "Puissance crête des panneaux",
            "float",
            2.0,
            unit="kWc",
            min=0.1,
            max=20,
            step=0.1,
            help="4 panneaux de 500 Wc : 2 kWc.",
        ),
        SettingDef(
            "panneaux.inclinaison",
            "Panneaux",
            "Inclinaison des panneaux",
            "int",
            45,
            unit="°",
            min=0,
            max=90,
            help="0° : à plat ; 90° : à la verticale.",
        ),
        SettingDef(
            "panneaux.orientation",
            "Panneaux",
            "Orientation des panneaux (azimut)",
            "int",
            136,
            unit="°",
            min=0,
            max=359,
            help="90° : est ; 180° : sud ; 270° : ouest. Alignés sur la maison : 136°.",
        ),
        SettingDef(
            "panneaux.onduleur_max",
            "Panneaux",
            "Puissance maximale de l'onduleur",
            "int",
            2000,
            unit="W",
            min=100,
            max=20000,
            step=50,
        ),
        SettingDef(
            "tarifs.liste",
            "Tarifs",
            "Prix du kWh TTC, par période",
            "tariffs",
            [],
            help="Ajoutez une ligne à chaque changement de fournisseur, d'offre ou de taxes. "
            "Un tarif vaut jusqu'au début du suivant ; les bilans passés gardent le prix "
            "de leur époque. Seul le prix du kWh compte (pas l'abonnement).",
        ),
        SettingDef(
            "alertes.calme_debut",
            "Alertes",
            "Heures calmes : début",
            "time",
            _hm(nc.quiet_start),
            help="Pendant les heures calmes, aucune alerte n'est envoyée.",
        ),
        SettingDef(
            "alertes.calme_fin", "Alertes", "Heures calmes : fin", "time", _hm(nc.quiet_end)
        ),
        SettingDef(
            "alertes.surplus_min",
            "Alertes",
            "Alerte de surplus solaire à partir de",
            "int",
            round(nc.surplus_min_w),
            unit="W",
            min=10,
            max=3000,
            step=10,
        ),
        SettingDef(
            "alertes.demarrage", "Alertes", "Notification au démarrage de Fluzh", "bool", nc.startup
        ),
    ]


def _check(d: SettingDef, value: Any) -> Json:
    """Contrôle une valeur venue de l'API et la rend sous sa forme canonique."""
    label = f"« {d.label} »"
    match d.kind:
        case "time":
            if not isinstance(value, str):
                raise SettingsError(f"{label} : heure attendue (HH:MM)")
            t = parse_time(value)
            minutes = t.hour * 60 + t.minute
            if (d.min is not None and minutes < d.min) or (d.max is not None and minutes > d.max):
                lo = _hm(time(*divmod(int(d.min or 0), 60)))
                hi = _hm(time(*divmod(int(d.max or 0), 60)))
                raise SettingsError(f"{label} : entre {lo} et {hi}")
            return _hm(t)
        case "int" | "float":
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise SettingsError(f"{label} : nombre attendu")
            if d.kind == "int" and value != int(value):
                raise SettingsError(f"{label} : nombre entier attendu")
            number: int | float = int(value) if d.kind == "int" else round(float(value), 2)
            if (d.min is not None and number < d.min) or (d.max is not None and number > d.max):
                raise SettingsError(f"{label} : entre {d.min:g} et {d.max:g} {d.unit}".rstrip())
            return number
        case "bool":
            if not isinstance(value, bool):
                raise SettingsError(f"{label} : oui ou non attendu")
            return value
        case "choice":
            allowed = [k for k, _ in d.options if k not in d.disabled]
            if value not in allowed:
                raise SettingsError(f"{label} : choix possibles : {', '.join(allowed)}")
            return str(value)
        case "days":
            keys = [k for k, _ in d.options]
            if not isinstance(value, list) or any(v not in keys for v in value):
                raise SettingsError(f"{label} : choix possibles : {', '.join(keys)}")
            return [k for k in keys if k in value]
        case "tariffs":
            return _check_tariffs(value)


def _check_tariffs(value: Any) -> list[dict[str, Any]]:
    """Tarifs datés (spec 010, EUR-01) : rendus triés par date de début."""
    if not isinstance(value, list):
        raise SettingsError("Tarifs : liste attendue")
    out: list[dict[str, Any]] = []
    for row in value:
        if not isinstance(row, dict) or set(row) - {"start", "price", "label"}:
            raise SettingsError("Tarifs : chaque ligne a une date de début, un prix et un libellé")
        try:
            start = date.fromisoformat(str(row.get("start")))
        except ValueError as exc:
            raise SettingsError("Tarifs : date de début au format AAAA-MM-JJ") from exc
        price = row.get("price")
        if isinstance(price, bool) or not isinstance(price, int | float):
            raise SettingsError("Tarifs : prix du kWh attendu (nombre)")
        if not 0 < price <= TARIFF_PRICE_MAX:
            raise SettingsError(f"Tarifs : prix du kWh entre 0 et {TARIFF_PRICE_MAX:g} €")
        label = " ".join(str(row.get("label") or "").split())
        if len(label) > TARIFF_LABEL_MAX or any(not c.isprintable() for c in label):
            raise SettingsError(f"Tarifs : libellé de {TARIFF_LABEL_MAX} caractères au plus")
        out.append({"start": start.isoformat(), "price": round(float(price), 5), "label": label})
    out.sort(key=lambda r: str(r["start"]))
    starts = [r["start"] for r in out]
    if len(set(starts)) != len(starts):
        raise SettingsError("Tarifs : deux tarifs ne peuvent pas commencer le même jour")
    return out


def _cross_check(values: Mapping[str, Json]) -> None:
    start, end = values.get("climat.azimut_debut"), values.get("climat.azimut_fin")
    if isinstance(start, int) and isinstance(end, int) and not start < end:
        raise SettingsError("Façade au soleil : le début doit être inférieur à la fin")


# ---- réglages des volets (REG-09) ---------------------------------------------


@dataclass(frozen=True, slots=True)
class CoverSettings:
    name: str
    profile: str = "normal"
    programme: bool = True
    climate: bool = True
    auto: bool = False  # ACT-01 : bouge seul en mode actif

    @property
    def manual(self) -> bool:
        """Manuel complet : ni programme ni climat (EX-12)."""
        return not (self.programme or self.climate)


COVER_FIELDS: dict[str, tuple[str, str]] = {
    "name": ("nom", "nom"),
    "profile": ("profil", "profil"),
    "programme": ("programme", "programme"),
    "climate": ("climat", "climat"),
    "auto": ("automatique", "automatique"),
}


def cover_key(cover_id: str, fld: str) -> str:
    return f"volet.{cover_id}.{COVER_FIELDS[fld][0]}"


def _check_cover(fld: str, value: Any) -> Json:
    match fld:
        case "name":
            if not isinstance(value, str):
                raise SettingsError("Nom du volet : texte attendu")
            name = " ".join(value.split())
            if not 1 <= len(name) <= NAME_MAX or any(not c.isprintable() for c in name):
                raise SettingsError(f"Nom du volet : 1 à {NAME_MAX} caractères")
            return name
        case "profile":
            keys = [k for k, _ in PROFILES]
            if value not in keys:
                raise SettingsError(f"Profil : choix possibles : {', '.join(keys)}")
            return str(value)
        case "programme" | "climate" | "auto":
            if not isinstance(value, bool):
                raise SettingsError("Interrupteur : oui ou non attendu")
            return value
    raise SettingsError(f"Réglage de volet inconnu : {fld}")


# ---- service -------------------------------------------------------------------


@dataclass
class SettingsService:
    """Valeurs courantes (en mémoire), écrites en base à chaque changement (REG-02, REG-06)."""

    store: SettingsStore
    defs: Sequence[SettingDef]
    clock: Clock = utcnow
    _by_key: dict[str, SettingDef] = field(init=False)
    _stored: dict[str, Json] = field(init=False)
    _lock: threading.Lock = field(init=False, default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self._by_key = {d.key: d for d in self.defs}
        self._stored = {}
        for key, raw in self.store.load().items():
            try:
                self._stored[key] = self._check_key(key, json.loads(raw))
            except (SettingsError, ValueError) as exc:
                log.warning("Réglage « %s » ignoré (%s)", key, exc)

    def _check_key(self, key: str, value: Any) -> Json:
        if key in self._by_key:
            return _check(self._by_key[key], value)
        parts = key.split(".")
        if len(parts) == 3 and parts[0] == "volet" and COVER_ID.match(parts[1]):
            for fld, (suffix, _) in COVER_FIELDS.items():
                if parts[2] == suffix:
                    return _check_cover(fld, value)
        raise SettingsError("réglage inconnu")

    # -- lecture -------------------------------------------------------------------

    def values(self) -> dict[str, Json]:
        with self._lock:
            return {d.key: self._stored.get(d.key, d.default) for d in self.defs}

    def get(self, key: str) -> Json:
        d = self._by_key[key]
        with self._lock:
            return self._stored.get(key, d.default)

    def number(self, key: str) -> float:
        value = self.get(key)
        assert isinstance(value, int | float)
        return float(value)

    def time(self, key: str) -> time:
        value = self.get(key)
        assert isinstance(value, str)
        return parse_time(value)

    def cover(self, cover_id: str, default_name: str) -> CoverSettings:
        with self._lock:
            s = self._stored
            name = s.get(cover_key(cover_id, "name"), default_name)
            profile = s.get(cover_key(cover_id, "profile"), "normal")
            programme = s.get(cover_key(cover_id, "programme"), True)
            climate = s.get(cover_key(cover_id, "climate"), True)
            auto = s.get(cover_key(cover_id, "auto"), False)
        return CoverSettings(str(name), str(profile), bool(programme), bool(climate), bool(auto))

    def history(self, limit: int = 100) -> list[SettingChange]:
        return self.store.history(limit)

    def label(self, key: str, names: Mapping[str, str] | None = None) -> str:
        """Libellé lisible d'une clé, pour l'historique (``names`` : volet → nom affiché)."""
        if key in self._by_key:
            return self._by_key[key].label
        parts = key.split(".")
        if len(parts) == 3 and parts[0] == "volet":
            name = (names or {}).get(parts[1], parts[1])
            return f"Volet « {name} » : {parts[2]}"
        return key

    # -- écriture --------------------------------------------------------------------

    def _commit(self, updates: dict[str, tuple[Json, Json]], who: str) -> None:
        """``updates`` : clé → (nouvelle valeur, défaut). Tout ou rien (REG-04)."""
        now = self.clock()
        changes = []
        for key, (value, default) in updates.items():
            old = self._stored.get(key)
            new = None if value == default else value
            if old == new:
                continue
            changes.append(
                SettingChange(
                    now,
                    who,
                    key,
                    None if old is None else json.dumps(old, ensure_ascii=False),
                    None if new is None else json.dumps(new, ensure_ascii=False),
                )
            )
        if not changes:
            return
        self.store.save(changes, keep_since=now - HISTORY_KEEP)
        for key, (value, default) in updates.items():
            if value == default:
                self._stored.pop(key, None)
            else:
                self._stored[key] = value
        for c in changes:
            log.info(
                "Réglage « %s » : %s → %s (par %s)",
                self.label(c.key),
                c.old or "défaut",
                c.new or "défaut",
                who,
            )

    def update(self, changes: Mapping[str, Any], who: str) -> dict[str, Json]:
        """Modifie des réglages généraux, tous ou aucun. Rend les valeurs à jour."""
        checked: dict[str, Json] = {}
        for key, value in changes.items():
            if key not in self._by_key:
                raise SettingsError(f"Réglage inconnu : {key}")
            checked[key] = _check(self._by_key[key], value)
        with self._lock:
            merged = {d.key: self._stored.get(d.key, d.default) for d in self.defs} | checked
            _cross_check(merged)
            self._commit({k: (v, self._by_key[k].default) for k, v in checked.items()}, who)
        return self.values()

    def update_cover(
        self, cover_id: str, changes: Mapping[str, Any], who: str, default_name: str
    ) -> CoverSettings:
        """Modifie le nom, le profil ou les interrupteurs d'un volet (REG-04)."""
        if not COVER_ID.match(cover_id):
            raise SettingsError("Volet inconnu")
        defaults: dict[str, Json] = {
            "name": default_name,
            "profile": "normal",
            "programme": True,
            "climate": True,
            "auto": False,
        }
        updates: dict[str, tuple[Json, Json]] = {}
        for fld, value in changes.items():
            if fld not in COVER_FIELDS:
                raise SettingsError(f"Réglage de volet inconnu : {fld}")
            updates[cover_key(cover_id, fld)] = (_check_cover(fld, value), defaults[fld])
        with self._lock:
            self._commit(updates, who)
        return self.cover(cover_id, default_name)
