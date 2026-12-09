import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "deploy.py"


@pytest.fixture(scope="module")
def deploy() -> ModuleType:
    spec = importlib.util.spec_from_file_location("deploy_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["deploy_script"] = module
    spec.loader.exec_module(module)
    return module


def test_version_par_defaut_issue_du_pyproject(deploy: ModuleType) -> None:
    from fluzh import __version__

    assert deploy.project_version() == __version__


@pytest.mark.spec("FAM-07")
def test_sante_lue_dans_le_conteneur(deploy: ModuleType) -> None:
    command = deploy.health_command()
    assert command.startswith("docker exec fluzh python -c ")
    assert "http://127.0.0.1:8000/health" in command


@pytest.mark.spec("FAM-07")
def test_reponse_de_sante(deploy: ModuleType) -> None:
    assert deploy.is_healthy('{"status": "ok", "version": "0.6.0"}', "0.6.0")
    assert not deploy.is_healthy('{"status": "ok", "version": "0.5.0"}', "0.6.0")
    assert not deploy.is_healthy("pas du json", "0.6.0")
    assert not deploy.is_healthy("[]", "0.6.0")
    assert not deploy.is_healthy(None, "0.6.0")


@pytest.mark.spec("FAM-07")
def test_attente_de_sante(deploy: ModuleType) -> None:
    answers = iter(
        [None, '{"status": "ok", "version": "0.5.0"}', '{"status": "ok", "version": "0.6.0"}']
    )
    sleeps: list[float] = []
    assert deploy.wait_healthy(lambda: next(answers), "0.6.0", sleep=sleeps.append)
    assert sleeps == [3, 3]
    assert not deploy.wait_healthy(lambda: None, "0.6.0", timeout_s=0)


@pytest.mark.spec("FAM-07")
def test_script_distant(deploy: ModuleType) -> None:
    script = deploy.remote_script("fluzh", "0.1.0")
    assert "echo FLUZH_VERSION=0.1.0 >> .env.tmp" in script
    assert "grep -v '^FLUZH_VERSION=' .env" in script  # garde le jeton du tunnel
    assert "grep -q '^CLOUDFLARE_TUNNEL_TOKEN=.' .env" in script
    assert "> .env\n" not in script  # .env n'est jamais écrasé
    assert script.index("CLOUDFLARE_TUNNEL_TOKEN") < script.index("docker compose pull")
    assert script.index("docker compose pull") < script.index("docker compose up -d")
    assert "test -f fluzh.yaml" in script


@pytest.mark.spec("FAM-07")
def test_compose_sans_port_publie_avec_tunnel(deploy: ModuleType) -> None:
    import yaml

    services = yaml.safe_load(deploy.COMPOSE_FILE.read_text(encoding="utf-8"))["services"]
    assert "ports" not in services["fluzh"]
    tunnel = services["cloudflared"]
    assert tunnel["image"].startswith("cloudflare/cloudflared:")
    assert not tunnel["image"].endswith(":latest")
    assert "CLOUDFLARE_TUNNEL_TOKEN" in tunnel["environment"]["TUNNEL_TOKEN"]


def test_valeurs_echappees(deploy: ModuleType) -> None:
    script = deploy.remote_script("mon dossier", "1.0; rm -rf /")
    assert "cd 'mon dossier'" in script
    assert "FLUZH_VERSION='1.0; rm -rf /'" in script


def test_le_fichier_compose_existe(deploy: ModuleType) -> None:
    assert deploy.COMPOSE_FILE.is_file()
