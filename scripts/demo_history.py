"""Crée une base d'historique SIMULÉE, pour mettre au point les pages sans vraies données.

Usage :

    uv run scripts/demo_history.py              # 60 jours dans data/demo.sqlite
    uv run scripts/demo_history.py --days 400   # plus d'un an (vue Année)

Puis lancer l'application sur cette base avec le fichier de configuration indiqué à
la fin (sans source : rien ne s'ajoute à la base simulée).

Modèle (volontairement simple) : production solaire en cloche selon la saison et
la nébulosité du jour ; consommation de fond, pics du matin et du soir, appareils
au hasard. Soutirage = consommation - production si positif, injection sinon.
Ces données sont fictives : la base n'est jamais déployée.
"""

import argparse
import math
import random
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from energiezh.adapters.storage.sqlite import SqliteHistoryStore
from energiezh.domain import metrics as m
from energiezh.ports.store import Reading, Sample

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "data" / "demo.sqlite"
TZ = ZoneInfo("Europe/Paris")
PEAK_W = 1700  # crête de production en été, ciel clair
VA_PER_W = 1.05  # le Linky mesure des VA


def solar_w(local: datetime, clearness: float) -> float:
    """Production à un instant (heure locale), selon la saison et la nébulosité."""
    season = math.cos(2 * math.pi * (local.timetuple().tm_yday - 172) / 365)  # 1 l'été
    day_length = 12 + 4 * season
    solar_noon = 13.5 if local.dst() else 12.5
    hour = local.hour + local.minute / 60
    x = (hour - solar_noon) / (day_length / 2)
    if abs(x) >= 1:
        return 0.0
    return float(PEAK_W * (0.65 + 0.35 * season) * clearness * math.cos(x * math.pi / 2) ** 1.5)


def house_w(local: datetime, rng: random.Random) -> float:
    hour = local.hour + local.minute / 60
    load = 280.0
    load += 900 * math.exp(-(((hour - 7.5) / 0.8) ** 2))  # petit déjeuner
    load += 1400 * math.exp(-(((hour - 19.5) / 1.2) ** 2))  # soirée
    if rng.random() < 0.02:
        load += rng.choice([1800, 2200, 2500])  # four, lave-linge, bouilloire
    return load * rng.uniform(0.9, 1.1)


def generate(
    store: SqliteHistoryStore, start: date, days: int, until: datetime, seed: int = 42
) -> None:
    """Simule ``days`` jours à partir de ``start``, sans dépasser ``until``."""
    rng = random.Random(seed)
    totals = {m.ENERGY_IMPORT_TOTAL: 126_000_000.0, m.ENERGY_EXPORT_TOTAL: 1_400_000.0}
    production_kwh = 3_700.0
    for offset in range(days):
        day = start + timedelta(days=offset)
        clearness = rng.choice([0.15, 0.3, 0.6, 0.9, 1.0])
        t = datetime(day.year, day.month, day.day, tzinfo=TZ).astimezone(UTC)
        end = datetime.combine(day + timedelta(days=1), datetime.min.time(), TZ).astimezone(UTC)
        samples: list[Sample] = []
        readings: list[Reading] = []
        while t < min(end, until):
            local = t.astimezone(TZ)
            prod = solar_w(local, clearness * rng.uniform(0.7, 1.0))
            net = house_w(local, rng) - prod
            imp, exp = max(net, 0.0), max(-net, 0.0)
            for source, metric, watts, unit in (
                ("linky", m.POWER_IMPORT, imp * VA_PER_W, "VA"),
                ("linky", m.POWER_EXPORT, exp * VA_PER_W, "VA"),
                ("deye", m.POWER_AC, prod, "W"),
            ):
                samples.append(Sample(t, source, metric, watts, watts * 0.9, watts * 1.1, 30, unit))
            totals[m.ENERGY_IMPORT_TOTAL] += imp / 60
            totals[m.ENERGY_EXPORT_TOTAL] += exp / 60
            production_kwh += prod / 60 / 1000
            if local.minute % 15 == 0:
                readings += [
                    Reading(t, "linky", metric, round(value), "Wh")
                    for metric, value in totals.items()
                ]
                readings.append(Reading(t, "deye", m.ENERGY_TOTAL, round(production_kwh, 1), "kWh"))
            t += timedelta(minutes=1)
        store.write(samples, readings)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    args.out.unlink(missing_ok=True)
    store = SqliteHistoryStore(args.out)
    today = datetime.now(TZ).date()
    generate(store, today - timedelta(days=args.days - 1), args.days, datetime.now(UTC))
    store.close()
    config = args.out.with_suffix(".yaml")
    config.write_text(
        f"web:\n  port: 8001\nstorage:\n  path: {args.out}\n",  # sans source : base figée
        encoding="utf-8",
    )
    print(f"Base simulée : {args.out} ({args.days} jours, jusqu'à aujourd'hui inclus)")
    print(f"Lancer : uv run energiezh --config {config}")
    print("Puis ouvrir http://127.0.0.1:8001/historique")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
