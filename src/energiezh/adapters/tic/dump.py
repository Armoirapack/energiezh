"""Diagnostic TIC : affiche les trames reçues, détecte le mode, enregistre (LNK-07).

Usage : ``energiezh tic-dump --port /dev/serial0``. Sert à vérifier le câblage, le
mode TIC du compteur et la qualité de réception, puis à enregistrer des trames
réelles (anonymisées) pour les rejouer en développement et dans les tests.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import BinaryIO, TextIO

from energiezh.adapters.tic.protocol import (
    BAUDRATE,
    FrameAssembler,
    TicDecodeError,
    TicFrame,
    TicGroup,
    TicMode,
    encode_frame,
    parse_frame,
)
from energiezh.adapters.tic.serial_source import SerialPort

# Étiquettes identifiant le compteur ou le point de livraison : jamais affichées ni enregistrées.
PRIVATE_LABELS = frozenset({"ADSC", "ADCO", "PRM"})

_SUMMARY: dict[TicMode, tuple[tuple[str, str], ...]] = {
    TicMode.STANDARD: (
        ("SINSTS", "VA"), ("SINSTI", "VA"), ("EAST", "Wh"), ("EAIT", "Wh"), ("URMS1", "V"),
    ),
    TicMode.HISTORIQUE: (("PAPP", "VA"), ("IINST", "A"), ("BASE", "Wh"), ("HCHC", "Wh"),
                         ("HCHP", "Wh")),
}  # fmt: skip


@dataclass
class DumpStats:
    mode: TicMode | None = None
    frames_ok: int = 0
    frames_invalid: int = 0
    groups_ok: int = 0
    groups_invalid: int = 0
    has_export: bool = False


def anonymize(frame: TicFrame) -> TicFrame:
    """Remplace les identifiants du compteur par des zéros."""
    groups = {
        label: TicGroup(label, "0" * len(g.value), g.horodate) if label in PRIVATE_LABELS else g
        for label, g in frame.groups.items()
    }
    return TicFrame(frame.mode, groups, frame.invalid_groups)


def summarize(frame: TicFrame) -> str:
    parts = [
        f"{label}={value.strip()} {unit}"
        for label, unit in _SUMMARY[frame.mode]
        if (value := frame.value(label)) is not None
    ]
    invalid = f", {frame.invalid_groups} invalide(s)" if frame.invalid_groups else ""
    return f"{frame.mode.value:10}  {'  '.join(parts)}  ({len(frame.groups)} groupes{invalid})"


def dump(
    opener: Callable[[TicMode], SerialPort],
    modes: Sequence[TicMode],
    duration_s: float,
    out: TextIO,
    record: BinaryIO | None = None,
    monotonic: Callable[[], float] = time.monotonic,
) -> DumpStats:
    """Lit le port pendant ``duration_s`` par mode essayé ; s'arrête au premier mode qui
    donne des trames valides."""
    stats = DumpStats()
    for mode in modes:
        print(f"→ Écoute en mode {mode.value} ({BAUDRATE[mode]} bauds, 7E1)…", file=out)
        port = opener(mode)
        assembler = FrameAssembler()
        deadline = monotonic() + duration_s
        try:
            while monotonic() < deadline:
                for payload in assembler.feed(port.read(512)):
                    try:
                        frame = parse_frame(payload)
                    except TicDecodeError:
                        stats.frames_invalid += 1
                        print("  trame illisible", file=out)
                        continue
                    stats.mode = frame.mode
                    stats.frames_ok += 1
                    stats.groups_ok += len(frame.groups)
                    stats.groups_invalid += frame.invalid_groups
                    stats.has_export = stats.has_export or "SINSTI" in frame.groups
                    print(f"  {time.strftime('%H:%M:%S')}  {summarize(frame)}", file=out)
                    if record is not None:
                        record.write(encode_frame(anonymize(frame).groups.values(), frame.mode))
        finally:
            port.close()
        if stats.frames_ok:
            break
    _report(stats, out)
    return stats


def _report(stats: DumpStats, out: TextIO) -> None:
    print("\n=== Bilan ===", file=out)
    if not stats.frames_ok:
        print(
            "Aucune trame valide. Vérifier : câblage I1/I2, port série (raspi-config),\n"
            "Bluetooth désactivé (Pi 3), droits d'accès au port (groupe dialout).",
            file=out,
        )
        return
    total = stats.groups_ok + stats.groups_invalid
    rate = 100 * stats.groups_invalid / total if total else 0.0
    assert stats.mode is not None
    print(f"Mode TIC détecté     : {stats.mode.value}", file=out)
    print(
        f"Trames valides       : {stats.frames_ok} (illisibles : {stats.frames_invalid})", file=out
    )
    print(f"Lignes en erreur     : {stats.groups_invalid}/{total} ({rate:.1f} %)", file=out)
    if stats.mode is TicMode.HISTORIQUE:
        print(
            "⚠️  Mode historique : pas de données d'injection. Demander le passage en mode\n"
            "   standard à Enedis via votre fournisseur d'électricité.",
            file=out,
        )
    elif stats.has_export:
        print("✅ Injection disponible (SINSTI présent).", file=out)
    else:
        print(
            "(i) SINSTI absent : compteur non paramétré en producteur "
            "(réglage à demander à Enedis).",
            file=out,
        )
    if rate > 1:
        print("⚠️  Taux d'erreur élevé : câble trop long ou parasité, ou interface trop lente.",
              file=out)  # fmt: skip
