"""Déploie une version de Fluzh sur le Raspberry Pi (image Docker publiée sur GHCR).

Usage, depuis le poste de dev (macOS, Windows ou Linux, avec OpenSSH) :

    uv run scripts/deploy.py                    # version du pyproject.toml
    uv run scripts/deploy.py --version 0.1.0    # version précise (ou retour arrière)

Étapes : copie de docker-compose.yml, choix de la version (.env, sans toucher au
jeton du tunnel), docker compose pull + up -d, puis attente de /health avec la bonne
version. Aucun port n'est publié sur le Pi (spec 005) : /health est interrogé depuis
l'intérieur du conteneur. En cas d'échec, affiche les derniers journaux.
"""

import argparse
import json
import shlex
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILE = ROOT / "deploy" / "docker-compose.yml"
DEFAULT_HOST = "energie@fluzh.local"
DEFAULT_DIR = "fluzh"
SSH_OPTIONS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]


def project_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as f:
        version: str = tomllib.load(f)["project"]["version"]
    return version


CONTAINER = "fluzh"
# Exécuté dans le conteneur : /health y répond sans jeton, depuis 127.0.0.1 (FAM-03).
HEALTH_PROBE = (
    "import urllib.request,sys;"
    "sys.stdout.write(urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=5)"
    ".read().decode())"
)


def health_command(container: str = CONTAINER) -> str:
    """Commande lancée sur le Pi par SSH pour lire /health (FAM-07)."""
    return f"docker exec {shlex.quote(container)} python -c {shlex.quote(HEALTH_PROBE)}"


def remote_script(directory: str, version: str) -> str:
    """Commandes exécutées sur le Pi (après la copie de docker-compose.yml)."""
    d = shlex.quote(directory)
    v = shlex.quote(version)
    return "\n".join(
        [
            "set -e",
            f"cd {d}",
            "test -f fluzh.yaml || { echo 'fluzh.yaml absent sur le Pi' >&2; exit 3; }",
            "mkdir -p data",
            "touch .env && chmod 600 .env",
            # Le jeton du tunnel est exigé (spec 005) ; il n'est jamais affiché.
            "grep -q '^CLOUDFLARE_TUNNEL_TOKEN=.' .env || "
            "{ echo 'CLOUDFLARE_TUNNEL_TOKEN absent de .env sur le Pi' >&2; exit 4; }",
            # Change seulement la version : les autres lignes de .env sont gardées.
            "grep -v '^FLUZH_VERSION=' .env > .env.tmp || true",
            f"echo FLUZH_VERSION={v} >> .env.tmp",
            "chmod 600 .env.tmp && mv .env.tmp .env",
            "docker compose pull --quiet",
            "docker compose up -d --remove-orphans",
        ]
    )


def run(cmd: Sequence[str]) -> int:
    print("$", " ".join(cmd), flush=True)
    return subprocess.call(list(cmd))


def ssh_health(host: str) -> str | None:
    """Réponse de /health lue sur le Pi, ou None si le conteneur ne répond pas."""
    result = subprocess.run(
        ["ssh", *SSH_OPTIONS, host, health_command()],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout if result.returncode == 0 else None


def is_healthy(raw: str | None, version: str) -> bool:
    if not raw:
        return False
    try:
        data = json.loads(raw)
    except ValueError:
        return False
    return isinstance(data, dict) and data.get("status") == "ok" and data.get("version") == version


def wait_healthy(
    probe: Callable[[], str | None],
    version: str,
    timeout_s: float = 120.0,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if is_healthy(probe(), version):
            return True
        sleep(3)
    return False


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--version", default=project_version(), help="ex. 0.1.0 (défaut : pyproject)"
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"cible SSH ({DEFAULT_HOST})")
    parser.add_argument("--dir", default=DEFAULT_DIR, help=f"dossier sur le Pi (~/{DEFAULT_DIR})")
    args = parser.parse_args(argv)

    print(f"→ Déploiement de Fluzh {args.version} sur {args.host}")
    if run(["ssh", *SSH_OPTIONS, args.host, f"mkdir -p {shlex.quote(args.dir)}"]) != 0:
        print("✗ Pi injoignable en SSH.", file=sys.stderr)
        return 1
    target = f"{args.host}:{args.dir}/docker-compose.yml"
    if run(["scp", "-q", *SSH_OPTIONS, str(COMPOSE_FILE), target]) != 0:
        return 1
    if run(["ssh", *SSH_OPTIONS, args.host, remote_script(args.dir, args.version)]) != 0:
        print("✗ Échec sur le Pi (voir ci-dessus).", file=sys.stderr)
        return 1

    print(f"→ Attente de /health dans le conteneur (version {args.version})…", flush=True)
    if not wait_healthy(lambda: ssh_health(args.host), args.version):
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
    print(f"✓ Fluzh {args.version} est en service : https://fluzh.fr")
    return 0


if __name__ == "__main__":
    sys.exit(main())
