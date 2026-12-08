import importlib.util
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from types import ModuleType
from zoneinfo import ZoneInfo

import pytest

from energiezh.adapters.storage.sqlite import SqliteHistoryStore
from energiezh.core.history import HistoryService
from energiezh.core.stats import Period

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "demo_history.py"


@pytest.fixture(scope="module")
def demo() -> ModuleType:
    spec = importlib.util.spec_from_file_location("demo_history_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["demo_history_script"] = module
    spec.loader.exec_module(module)
    return module


def test_bilans_coherents(demo: ModuleType) -> None:
    store = SqliteHistoryStore(":memory:")
    until = datetime(2026, 6, 3, 12, tzinfo=UTC)
    demo.generate(store, date(2026, 6, 1), 3, until)
    service = HistoryService(store, ZoneInfo("Europe/Paris"), clock=lambda: until)
    days = service.balances(Period.DAY, date(2026, 6, 1), date(2026, 6, 3))
    full = days[1]
    assert full.import_kwh is not None
    assert full.production_kwh is not None
    assert 1 < full.production_kwh < 15  # une journée de juin, 4 panneaux
    assert 3 < full.house_kwh < 30  # type: ignore[operator]
    assert days[0].partial is False  # premier relevé pile à minuit
    assert days[2].production_kwh is not None  # journée en cours, jusqu'à « until »


def test_ligne_de_commande(demo: ModuleType, tmp_path: Path) -> None:
    out = tmp_path / "demo.sqlite"
    assert demo.main(["--days", "1", "--out", str(out)]) == 0
    assert out.exists()
    assert f"path: {out}" in out.with_suffix(".yaml").read_text(encoding="utf-8")
