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


NTFY_CONFIG = "notifications:\n  ntfy:\n    topic: energiezh-test\n"


@pytest.mark.spec("ALR-09")
def test_notify_test_envoie(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sent: list[Any] = []
    monkeypatch.setattr(
        "energiezh.adapters.notify.ntfy.NtfyNotifier.send", lambda self, n: sent.append(n)
    )
    f = tmp_path / "c.yaml"
    f.write_text(NTFY_CONFIG, encoding="utf-8")
    assert entry.main(["--config", str(f), "notify-test"]) == 0
    assert sent[0].title == "Essai energiezh"
    assert "envoyée" in capsys.readouterr().out


@pytest.mark.spec("ALR-09")
def test_notify_test_echec(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(self: object, n: object) -> None:
        raise OSError("ntfy injoignable")

    monkeypatch.setattr("energiezh.adapters.notify.ntfy.NtfyNotifier.send", fail)
    f = tmp_path / "c.yaml"
    f.write_text(NTFY_CONFIG, encoding="utf-8")
    assert entry.main(["--config", str(f), "notify-test"]) == 1


@pytest.mark.spec("ALR-09")
@pytest.mark.parametrize("content", ["log_level: INFO\n", "web: [\n"])
def test_notify_test_sans_configuration(
    tmp_path: Path, content: str, capsys: pytest.CaptureFixture[str]
) -> None:
    f = tmp_path / "c.yaml"
    f.write_text(content, encoding="utf-8")
    assert entry.main(["--config", str(f), "notify-test"]) == 2
    assert "Erreur" in capsys.readouterr().err
