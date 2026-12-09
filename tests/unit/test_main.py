from pathlib import Path
from typing import Any

import pytest

from fluzh import __main__ as entry
from fluzh.adapters.tic.dump import DumpStats


@pytest.fixture
def uvicorn_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr("fluzh.__main__.uvicorn.run", lambda app, **kw: calls.append(kw))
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
    assert "fluzh" in capsys.readouterr().out


@pytest.mark.spec("LNK-07")
def test_commande_tic_dump(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[tuple[object, ...]] = []

    def fake_dump(
        opener: object, modes: object, duration: object, out: object, *rest: object
    ) -> DumpStats:
        calls.append((modes, duration, rest))
        return DumpStats(frames_ok=1)

    monkeypatch.setattr("fluzh.adapters.tic.dump.dump", fake_dump)
    assert entry.main(["tic-dump", "--port", "/dev/null", "--duration", "2"]) == 0
    assert entry.main(["tic-dump", "--port", "x", "--mode", "historique",
                       "--record", str(tmp_path / "r.tic")]) == 0  # fmt: skip
    assert [str(m) for m in calls[0][0]] == ["standard", "historique"]  # type: ignore[attr-defined]
    assert [str(m) for m in calls[1][0]] == ["historique"]  # type: ignore[attr-defined]
    assert (tmp_path / "r.tic").exists()


def test_tic_dump_port_absent(capsys: pytest.CaptureFixture[str]) -> None:
    assert entry.main(["tic-dump", "--port", "/dev/inexistant-xyz", "--duration", "0"]) == 2
    assert "impossible" in capsys.readouterr().err


def push_config(tmp_path: Path) -> Path:
    f = tmp_path / "c.yaml"
    f.write_text(
        f"storage:\n  path: {tmp_path / 'f.sqlite'}\n"
        "notifications:\n  webpush:\n    contact: mailto:admin@example.org\n",
        encoding="utf-8",
    )
    return f


@pytest.mark.spec("WPN-06")
def test_push_keys_cree_puis_refuse_de_remplacer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    f = push_config(tmp_path)
    assert entry.main(["--config", str(f), "push-keys"]) == 0
    assert "Clé publique" in capsys.readouterr().out
    key = (tmp_path / "vapid" / "private_key.pem").read_bytes()
    assert entry.main(["--config", str(f), "push-keys"]) == 1
    assert "existent déjà" in capsys.readouterr().err
    assert (tmp_path / "vapid" / "private_key.pem").read_bytes() == key


def test_push_keys_configuration_invalide(tmp_path: Path) -> None:
    f = tmp_path / "c.yaml"
    f.write_text("web: [\n", encoding="utf-8")
    assert entry.main(["--config", str(f), "push-keys"]) == 2


def subscribe(tmp_path: Path) -> None:
    from fluzh.adapters.storage.push_sqlite import SqlitePushStore
    from tests.push import Browser

    SqlitePushStore(tmp_path / "f.sqlite").add(Browser().subscription())


@pytest.mark.spec("WPN-07")
def test_notify_test_envoie(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tests.push import PushService

    service = PushService()
    monkeypatch.setattr("fluzh.adapters.notify.webpush.http_post", service)
    f = push_config(tmp_path)
    entry.main(["--config", str(f), "push-keys"])
    assert entry.main(["--config", str(f), "notify-test"]) == 2  # personne d'abonné
    assert "aucun appareil" in capsys.readouterr().err
    subscribe(tmp_path)
    assert entry.main(["--config", str(f), "notify-test"]) == 0
    assert "Envoyée à 1 appareil(s) sur 1" in capsys.readouterr().out
    assert len(service.requests) == 1


@pytest.mark.spec("WPN-07")
def test_notify_test_echec(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.push import APPLE, PushService

    service = PushService(status={APPLE: 500})
    monkeypatch.setattr("fluzh.adapters.notify.webpush.http_post", service)
    f = push_config(tmp_path)
    entry.main(["--config", str(f), "push-keys"])
    subscribe(tmp_path)
    assert entry.main(["--config", str(f), "notify-test"]) == 1


@pytest.mark.spec("WPN-07")
def test_notify_test_sans_cles(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    f = push_config(tmp_path)
    assert entry.main(["--config", str(f), "notify-test"]) == 2
    assert "push-keys" in capsys.readouterr().err


@pytest.mark.spec("WPN-07")
@pytest.mark.parametrize("content", ["log_level: INFO\n", "web: [\n"])
def test_notify_test_sans_configuration(
    tmp_path: Path, content: str, capsys: pytest.CaptureFixture[str]
) -> None:
    f = tmp_path / "c.yaml"
    f.write_text(content, encoding="utf-8")
    assert entry.main(["--config", str(f), "notify-test"]) == 2
    assert "Erreur" in capsys.readouterr().err


# --- Appairage du hub Velux (VLX-08) ------------------------------------------


@pytest.fixture
def velux_config(tmp_path: Path) -> Path:
    f = tmp_path / "c.yaml"
    f.write_text(f"storage:\n  path: {tmp_path / 'fluzh.sqlite'}\nvelux: {{}}\n", encoding="utf-8")
    return f


@pytest.mark.spec("VLX-08")
def test_velux_pair_lit_le_code_sur_l_entree_standard(
    velux_config: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import io

    from fluzh.adapters.velux import pairing

    seen: list[tuple[str, str | None]] = []

    async def fake(pin: str, device_id: str | None) -> dict[str, Any]:
        seen.append((pin, device_id))
        return {"iOSDeviceLTSK": "k", "AccessoryPairingID": "h"}

    monkeypatch.setattr(pairing, "_aiohomekit_pair", fake)
    monkeypatch.setattr("sys.stdin", io.StringIO("123-45-678\n"))
    assert entry.main(["--config", str(velux_config), "velux-pair", "--device-id", "AA"]) == 0
    assert seen == [("123-45-678", "AA")]
    out = capsys.readouterr()
    assert "Appairage réussi" in out.out
    assert "123-45-678" not in out.out + out.err
    # Un second appairage est refusé
    monkeypatch.setattr("sys.stdin", io.StringIO("123-45-678\n"))
    assert entry.main(["--config", str(velux_config), "velux-pair"]) == 1
    assert "existe déjà" in capsys.readouterr().err


@pytest.mark.spec("VLX-08")
def test_velux_pair_code_refuse_ou_invalide(
    velux_config: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import io

    from fluzh.adapters.velux import pairing

    async def refused(pin: str, device_id: str | None) -> dict[str, Any]:
        raise RuntimeError("step 4")

    monkeypatch.setattr(pairing, "_aiohomekit_pair", refused)
    monkeypatch.setattr("sys.stdin", io.StringIO("12345678\n"))
    assert entry.main(["--config", str(velux_config), "velux-pair"]) == 1
    assert "123-45-678" in capsys.readouterr().err
    monkeypatch.setattr("sys.stdin", io.StringIO("123-45-678\n"))
    assert entry.main(["--config", str(velux_config), "velux-pair"]) == 1
    assert "step 4" in capsys.readouterr().err


@pytest.mark.spec("VLX-08")
def test_velux_unpair(
    velux_config: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from fluzh.adapters.velux import pairing

    removed: list[object] = []

    async def fake(data: dict[str, Any]) -> None:
        removed.append(data)

    monkeypatch.setattr(pairing, "_aiohomekit_unpair", fake)
    assert entry.main(["--config", str(velux_config), "velux-unpair"]) == 1
    f = tmp_path / "velux" / "pairing.json"
    f.parent.mkdir()
    f.write_text('{"velux": {"iOSDeviceLTSK": "k"}}')
    assert entry.main(["--config", str(velux_config), "velux-unpair"]) == 0
    assert removed
    assert not f.exists()
    assert "app Maison" in capsys.readouterr().out


def test_velux_config_invalide(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    f = tmp_path / "c.yaml"
    f.write_text("velux:\n  mode: cloud\n", encoding="utf-8")
    assert entry.main(["--config", str(f), "velux-unpair"]) == 2
