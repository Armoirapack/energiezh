"""Déploie une version d'energiezh sur le Raspberry Pi (image Docker publiée sur GHCR).

Usage, depuis le poste de dev (macOS, Windows ou Linux, avec OpenSSH) :

    uv run scripts/deploy.py                    # version du pyproject.toml
    uv run scripts/deploy.py --version 0.1.0    # version précise (ou retour arrière)

Étapes : copie de docker-compose.yml, choix de la version (.env), docker compose
pull + up -d, puis attente de /health avec la bonne version. En cas d'échec,
affiche les derniers journaux du conteneur.
"""

import argparse
import json
import shlex
import subprocess
import sys
import time
import tomllib
import urllib.request
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILE = ROOT / "deploy" / "docker-compose.yml"
DEFAULT_HOST = "energie@energiezh.local"
DEFAULT_DIR = "energiezh"
SSH_OPTIONS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]


def project_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as f:
        version: str = tomllib.load(f)["project"]["version"]
    return version


def health_url(host: str, port: int = 8000) -> str:
    """``energie@energiezh.local`` -> ``http://energiezh.local:8000/health``."""
    return f"http://{host.rsplit('@', 1)[-1]}:{port}/health"


def remote_script(directory: str, version: str) -> str:
    """Commandes exécutées sur le Pi (après la copie de docker-compose.yml)."""
    d = shlex.quote(directory)
    v = shlex.quote(version)
    return "\n".join(
        [
            "set -e",
            f"cd {d}",
            "test -f energiezh.yaml || { echo 'energiezh.yaml absent sur le Pi' >&2; exit 3; }",
            "mkdir -p data",
            f"echo ENERGIEZH_VERSION={v} > .env",
            "docker compose pull --quiet",
            "docker compose up -d --remove-orphans",
        ]
    )


def run(cmd: Sequence[str]) -> int:
    print("$", " ".join(cmd), flush=True)
    return subprocess.call(list(cmd))


def wait_healthy(url: str, version: str, timeout_s: float = 120.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                data = json.load(response)
            if data.get("status") == "ok" and data.get("version") == version:
                return True
        except (OSError, ValueError):
            pass
        time.sleep(3)
    return False


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--version", default=project_version(), help="ex. 0.1.0 (défaut : pyproject)"
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"cible SSH ({DEFAULT_HOST})")
    parser.add_argument("--dir", default=DEFAULT_DIR, help=f"dossier sur le Pi (~/{DEFAULT_DIR})")
    args = parser.parse_args(argv)

    print(f"→ Déploiement d'energiezh {args.version} sur {args.host}")
    if run(["ssh", *SSH_OPTIONS, args.host, f"mkdir -p {shlex.quote(args.dir)}"]) != 0:
        print("✗ Pi injoignable en SSH.", file=sys.stderr)
        return 1
    target = f"{args.host}:{args.dir}/docker-compose.yml"
    if run(["scp", "-q", *SSH_OPTIONS, str(COMPOSE_FILE), target]) != 0:
        return 1
    if run(["ssh", *SSH_OPTIONS, args.host, remote_script(args.dir, args.version)]) != 0:
        print("✗ Échec sur le Pi (voir ci-dessus).", file=sys.stderr)
        return 1

    url = health_url(args.host)
    print(f"→ Attente de {url} (version {args.version})…", flush=True)
    if not wait_healthy(url, args.version):
        print("✗ L'application ne répond pas avec la bonne version. Derniers journaux :")
        run(
            [
                "ssh",
                *SSH_OPTIONS,
                args.host,
                f"cd {shlex.quote(args.dir)} && docker compose logs --tail 30",
            ]
        )
        return 1
    print(f"✓ energiezh {args.version} est en service : {url.removesuffix('/health')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
