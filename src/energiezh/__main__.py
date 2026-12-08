"""energiezh — cerveau de gestion énergétique de la maison.

Commandes :
  energiezh [--config fichier.yaml]            démarre l'application (par défaut)
  energiezh tic-dump --port /dev/serial0       diagnostic de la liaison TIC du Linky
  energiezh notify-test                        envoie une notification d'essai (ntfy)
"""

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from energiezh import __version__
from energiezh.core.config import ConfigError, load_config

ENV_CONFIG = "ENERGIEZH_CONFIG"


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="energiezh", description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    default = os.environ.get(ENV_CONFIG)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(default) if default else None,
        help=f"fichier de configuration YAML (ou variable {ENV_CONFIG})",
    )
    parser.add_argument("--version", action="version", version=f"energiezh {__version__}")
    commands = parser.add_subparsers(dest="command")
    dump = commands.add_parser("tic-dump", help="diagnostic de la liaison TIC du Linky")
    dump.add_argument("--port", required=True, help="ex. /dev/serial0, /dev/ttyUSB0, COM3")
    dump.add_argument(
        "--mode",
        choices=["auto", "standard", "historique"],
        default="auto",
        help="auto : essaie standard puis historique (défaut)",
    )
    dump.add_argument("--duration", type=float, default=15.0, help="secondes par mode (15)")
    dump.add_argument(
        "--record", type=Path, help="enregistre les trames (anonymisées) dans ce fichier"
    )
    commands.add_parser("notify-test", help="envoie une notification d'essai (ntfy)")
    return parser.parse_args(argv)


def _tic_dump(args: argparse.Namespace) -> int:
    from energiezh.adapters.tic.dump import dump
    from energiezh.adapters.tic.protocol import TicMode
    from energiezh.adapters.tic.serial_source import serial_opener

    modes = [TicMode.STANDARD, TicMode.HISTORIQUE] if args.mode == "auto" else [TicMode(args.mode)]
    try:
        if args.record:
            with args.record.open("wb") as record:
                stats = dump(
                    lambda mode: serial_opener(args.port, mode)(),
                    modes,
                    args.duration,
                    sys.stdout,
                    record,
                )
        else:
            stats = dump(
                lambda mode: serial_opener(args.port, mode)(), modes, args.duration, sys.stdout
            )
    except OSError as exc:
        print(f"Erreur : impossible d'utiliser le port {args.port} ({exc})", file=sys.stderr)
        return 2
    return 0 if stats.frames_ok else 1


def _notify_test(config_path: Path | None) -> int:
    """ALR-09 : 0 envoyé, 1 échec d'envoi, 2 configuration absente ou invalide."""
    from energiezh.bootstrap import build_notifier
    from energiezh.domain.notification import Notification

    try:
        config = load_config(config_path)
    except ConfigError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    notifier = build_notifier(config)
    if notifier is None:
        print("Erreur : aucune section notifications.ntfy dans la configuration.", file=sys.stderr)
        return 2
    try:
        notifier.send(
            Notification(
                "Essai energiezh",
                "Les notifications fonctionnent.",
                tags=("white_check_mark",),
            )
        )
    except OSError as exc:
        print(f"Échec de l'envoi : {exc}", file=sys.stderr)
        return 1
    print("Notification d'essai envoyée.")
    return 0


def _serve(config_path: Path | None) -> int:
    from energiezh.adapters.web.app import create_app
    from energiezh.bootstrap import build_runtime

    try:
        config = load_config(config_path)
    except ConfigError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    logging.basicConfig(
        level=config.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    runtime, history = build_runtime(config)
    uvicorn.run(
        create_app(config, runtime, history=history),
        host=config.web.host,
        port=config.web.port,
        log_level=config.log_level.lower(),
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.command == "tic-dump":
        return _tic_dump(args)
    if args.command == "notify-test":
        return _notify_test(args.config)
    return _serve(args.config)


if __name__ == "__main__":
    sys.exit(main())
