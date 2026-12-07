from pathlib import Path
from typing import Any

import pytest

from energiezh import __main__ as entry
from energiezh.adapters.tic.dump import DumpStats


@pytest.fixture
def uvicorn_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr("energiezh.__main__.uvicorn.run", lambda app, **kw: calls.append(kw))
    return calls


@pytest.mark.spec("SOC-03")
def test_demarre_le_serveur_avec_la_config(
    tmp_path: Path, uvicorn_calls: list[dict[str, Any]]
) -> None:
    f = tmp_path / "c.yaml"
    f.write_text("web:\n  port: 9999\n", encoding="utf-8")
    assert entry.main(["--config", str(f)]) == 0
    assert uvicorn_calls[0]["port"] == 9999


@pytest.mark.spec("SOC-03")
def test_config_via_variable_d_environnement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, uvicorn_calls: list[dict[str, Any]]
) -> None:
    f = tmp_path / "c.yaml"
    f.write_text("web:\n  port: 8123\n", encoding="utf-8")
    monkeypatch.setenv(entry.ENV_CONFIG, str(f))
    assert entry.main([]) == 0
    assert uvicorn_calls[0]["port"] == 8123


@pytest.mark.spec("SOC-03")
def test_config_invalide_code_retour_2(
    tmp_path: Path, uvicorn_calls: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    assert entry.main(["--config", str(tmp_path / "absent.yaml")]) == 2
    assert "introuvable" in capsys.readouterr().err
    assert uvicorn_calls == []


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        entry.main(["--version"])
    assert exc.value.code == 0
    assert "energiezh" in capsys.readouterr().out


@pytest.mark.spec("LNK-07")
def test_commande_tic_dump(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[tuple[object, ...]] = []

    def fake_dump(
        opener: object, modes: object, duration: object, out: object, *rest: object
    ) -> DumpStats:
        calls.append((modes, duration, rest))
        return DumpStats(frames_ok=1)

    monkeypatch.setattr("energiezh.adapters.tic.dump.dump", fake_dump)
    assert entry.main(["tic-dump", "--port", "/dev/null", "--duration", "2"]) == 0
    assert entry.main(["tic-dump", "--port", "x", "--mode", "historique",
                       "--record", str(tmp_path / "r.tic")]) == 0  # fmt: skip
    assert [str(m) for m in calls[0][0]] == ["standard", "historique"]  # type: ignore[attr-defined]
    assert [str(m) for m in calls[1][0]] == ["historique"]  # type: ignore[attr-defined]
    assert (tmp_path / "r.tic").exists()


def test_tic_dump_port_absent(capsys: pytest.CaptureFixture[str]) -> None:
    assert entry.main(["tic-dump", "--port", "/dev/inexistant-xyz", "--duration", "0"]) == 2
    assert "impossible" in capsys.readouterr().err
