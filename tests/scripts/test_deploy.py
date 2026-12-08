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
    from energiezh import __version__

    assert deploy.project_version() == __version__


def test_url_de_sante(deploy: ModuleType) -> None:
    assert deploy.health_url("energie@energiezh.local") == "http://energiezh.local:8000/health"
    assert deploy.health_url("192.168.1.5") == "http://192.168.1.5:8000/health"


def test_script_distant(deploy: ModuleType) -> None:
    script = deploy.remote_script("energiezh", "0.1.0")
    assert "echo ENERGIEZH_VERSION=0.1.0 > .env" in script
    assert script.index("docker compose pull") < script.index("docker compose up -d")
    assert "test -f energiezh.yaml" in script


def test_valeurs_echappees(deploy: ModuleType) -> None:
    script = deploy.remote_script("mon dossier", "1.0; rm -rf /")
    assert "cd 'mon dossier'" in script
    assert "ENERGIEZH_VERSION='1.0; rm -rf /'" in script


def test_le_fichier_compose_existe(deploy: ModuleType) -> None:
    assert deploy.COMPOSE_FILE.is_file()
