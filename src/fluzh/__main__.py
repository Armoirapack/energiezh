"""fluzh — cerveau de gestion énergétique de la maison.

Commandes :
  fluzh [--config fichier.yaml]            démarre l'application (par défaut)
  fluzh tic-dump --port /dev/serial0       diagnostic de la liaison TIC du Linky
  fluzh push-keys                          crée les clés des notifications web (une fois)
  fluzh notify-test                        envoie une notification d'essai aux appareils abonnés
  fluzh velux-pair [--device-id ID]        appaire Fluzh au hub Velux (code lu au clavier)
  fluzh velux-unpair                       retire l'appairage du hub Velux
"""

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from fluzh import __version__
from fluzh.core.config import ConfigError, load_config

ENV_CONFIG = "FLUZH_CONFIG"


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fluzh", description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    default = os.environ.get(ENV_CONFIG)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(default) if default else None,
        help=f"fichier de configuration YAML (ou variable {ENV_CONFIG})",
    )
    parser.add_argument("--version", action="version", version=f"fluzh {__version__}")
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
    commands.add_parser("push-keys", help="crée les clés des notifications web (une fois)")
    commands.add_parser("notify-test", help="envoie une notification d'essai aux appareils abonnés")
    vpair = commands.add_parser("velux-pair", help="appaire Fluzh au hub Velux (VLX-08)")
    vpair.add_argument("--device-id", help="identifiant HomeKit du hub (sinon : recherche)")
    commands.add_parser("velux-unpair", help="retire l'appairage du hub Velux (VLX-08)")
    return parser.parse_args(argv)


def _tic_dump(args: argparse.Namespace) -> int:
    from fluzh.adapters.tic.dump import dump
    from fluzh.adapters.tic.protocol import TicMode
    from fluzh.adapters.tic.serial_source import serial_opener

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


def _push_keys(config_path: Path | None) -> int:
    """WPN-06 : crée les clés VAPID ; refuse de remplacer des clés existantes."""
    from fluzh.adapters.notify.webpush import VapidKeys
    from fluzh.bootstrap import vapid_dir

    try:
        config = load_config(config_path)
    except ConfigError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    directory = vapid_dir(config)
    if VapidKeys.load(directory) is not None:
        print(
            f"Les clés existent déjà dans {directory} : rien n'est changé. Les remplacer "
            "obligerait chaque appareil à réactiver les alertes.",
            file=sys.stderr,
        )
        return 1
    keys = VapidKeys.create(directory)
    print(f"Clés créées dans {directory}. Clé publique : {keys.public_key}")
    print("Redémarrez Fluzh pour activer les notifications.")
    return 0


def _notify_test(config_path: Path | None) -> int:
    """WPN-07 : 0 au moins un envoi réussi, 1 aucun, 2 notifications indisponibles."""
    from fluzh.bootstrap import build_push
    from fluzh.domain.notification import Notification

    try:
        config = load_config(config_path)
    except ConfigError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    push = build_push(config)
    if push is None:
        print(
            "Erreur : notifications désactivées (section notifications.webpush, adresses "
            "ou clés manquantes : voir « fluzh push-keys »).",
            file=sys.stderr,
        )
        return 2
    report = push.send_all(
        Notification("Essai Fluzh", "Les notifications fonctionnent.", tags=("white_check_mark",))
    )
    if report.total == 0:
        print("Erreur : aucun appareil abonné. Activez les alertes dans Fluzh.", file=sys.stderr)
        return 2
    print(
        f"Envoyée à {report.sent} appareil(s) sur {report.total}"
        f" ({report.gone} abonnement(s) disparu(s), {report.failed} échec(s))."
    )
    return 0 if report.sent else 1


def _read_pin() -> str:
    """Code de l'étiquette : saisi sans écho, ou lu sur l'entrée standard (VLX-08)."""
    if sys.stdin.isatty():
        import getpass

        return getpass.getpass("Code du hub (format 123-45-678) : ")
    return sys.stdin.readline()


def _velux(command: str, config_path: Path | None, device_id: str | None = None) -> int:
    """VLX-08 : 0 réussi, 1 refusé ou échoué, 2 configuration invalide."""
    import asyncio

    from fluzh.adapters.velux.pairing import PairingError, pair, unpair
    from fluzh.bootstrap import pairing_file

    try:
        config = load_config(config_path)
    except ConfigError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    path = pairing_file(config)
    try:
        if command == "velux-pair":
            asyncio.run(pair(path, _read_pin(), device_id))
            print(f"Appairage réussi : clés enregistrées dans {path}. Redémarrez Fluzh.")
        else:
            asyncio.run(unpair(path))
            print("Appairage retiré : le hub peut être ajouté à l'app Maison.")
    except PairingError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Erreur : {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


def _serve(config_path: Path | None) -> int:
    from fluzh.adapters.web.app import create_app
    from fluzh.bootstrap import build_cover_driver, build_push, build_runtime, build_settings

    try:
        config = load_config(config_path)
    except ConfigError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    logging.basicConfig(
        level=config.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    push = build_push(config)
    settings = build_settings(config)
    runtime, history = build_runtime(config, push, build_cover_driver(config), settings)
    uvicorn.run(
        create_app(config, runtime, history=history, push=push, settings=settings),
        host=config.web.host,
        port=config.web.port,
        log_level=config.log_level.lower(),
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.command == "tic-dump":
        return _tic_dump(args)
    if args.command == "push-keys":
        return _push_keys(args.config)
    if args.command == "notify-test":
        return _notify_test(args.config)
    if args.command == "velux-pair":
        return _velux(args.command, args.config, args.device_id)
    if args.command == "velux-unpair":
        return _velux(args.command, args.config)
    return _serve(args.config)


if __name__ == "__main__":
    sys.exit(main())
