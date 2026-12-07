"""Point d'entrée : ``energiezh [--config fichier.yaml]`` ou ``python -m energiezh``."""

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from energiezh import __version__
from energiezh.adapters.web.app import create_app
from energiezh.bootstrap import build_runtime
from energiezh.core.config import ConfigError, load_config

ENV_CONFIG = "ENERGIEZH_CONFIG"


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="energiezh", description=__doc__)
    default = os.environ.get(ENV_CONFIG)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(default) if default else None,
        help=f"fichier de configuration YAML (ou variable {ENV_CONFIG})",
    )
    parser.add_argument("--version", action="version", version=f"energiezh {__version__}")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    logging.basicConfig(
        level=config.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    uvicorn.run(
        create_app(config, build_runtime(config)),
        host=config.web.host,
        port=config.web.port,
        log_level=config.log_level.lower(),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
