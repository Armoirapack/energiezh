"""Décodage / encodage des trames TIC.

Une trame : ``STX`` (0x02) puis des groupes ``LF … CR``, puis ``ETX`` (0x03).
Un groupe :

- mode **standard** : ``étiquette HT [horodate HT] donnée HT checksum`` ;
  le checksum porte sur tout ce qui précède, **HT final compris** ;
- mode **historique** : ``étiquette SP donnée SP checksum`` ;
  le checksum porte sur ``étiquette SP donnée`` (sans l'espace final).

checksum = (somme des octets & 0x3F) + 0x20.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

STX = 0x02
ETX = 0x03
EOT = 0x04  # interruption de trame

_GROUP_RE = re.compile(r"\n([^\n\r]*)\r")
_LABEL_RE = re.compile(r"^[A-Z0-9+\-]{1,8}$")
MAX_FRAME_BYTES = 4096


class TicMode(StrEnum):
    STANDARD = "standard"
    HISTORIQUE = "historique"


BAUDRATE: dict[TicMode, int] = {TicMode.STANDARD: 9600, TicMode.HISTORIQUE: 1200}


class TicDecodeError(ValueError):
    """Groupe ou trame TIC invalide."""


@dataclass(frozen=True, slots=True)
class TicGroup:
    label: str
    value: str
    horodate: str | None = None


@dataclass(frozen=True, slots=True)
class TicFrame:
    mode: TicMode
    # repr=False : la trame contient l'identifiant du compteur (ADSC/ADCO), à ne pas journaliser.
    groups: dict[str, TicGroup] = field(repr=False)
    invalid_groups: int = 0

    def value(self, label: str) -> str | None:
        group = self.groups.get(label)
        return group.value if group else None


def checksum(payload: str) -> str:
    return chr((sum(payload.encode("ascii")) & 0x3F) + 0x20)


def parse_group(raw: str) -> tuple[TicMode, TicGroup]:
    """Décode un groupe (sans LF ni CR). Lève ``TicDecodeError`` si invalide."""
    if len(raw) < 4:
        raise TicDecodeError("groupe trop court")
    received, separator = raw[-1], raw[-2]
    if separator == "\t":
        mode, covered = TicMode.STANDARD, raw[:-1]
    elif separator == " ":
        mode, covered = TicMode.HISTORIQUE, raw[:-2]
    else:
        raise TicDecodeError("séparateur inconnu")
    try:
        expected = checksum(covered)
    except UnicodeEncodeError as exc:
        raise TicDecodeError("caractère non ASCII") from exc
    if received != expected:
        raise TicDecodeError("somme de contrôle incorrecte")

    body = raw[:-2]
    horodate: str | None = None
    if mode is TicMode.STANDARD:
        parts = body.split("\t")
        if len(parts) == 2:
            label, value = parts
        elif len(parts) == 3:
            label, horodate, value = parts
        else:
            raise TicDecodeError("nombre de champs incorrect")
    else:
        label, sep, value = body.partition(" ")
        if not sep:
            raise TicDecodeError("donnée absente")
    if not _LABEL_RE.match(label):
        raise TicDecodeError("étiquette invalide")
    return mode, TicGroup(label=label, value=value, horodate=horodate)


def parse_frame(payload: bytes) -> TicFrame:
    """Décode le contenu d'une trame (entre STX et ETX, exclus).

    Les groupes invalides sont ignorés et comptés. Lève ``TicDecodeError`` si
    aucun groupe n'est valide.
    """
    text = payload.decode("ascii", errors="replace")
    groups: dict[str, TicGroup] = {}
    modes: list[TicMode] = []
    invalid = 0
    for raw in _GROUP_RE.findall(text):
        try:
            mode, group = parse_group(raw)
        except TicDecodeError:
            invalid += 1
            continue
        modes.append(mode)
        groups[group.label] = group
    if not groups:
        raise TicDecodeError("aucun groupe valide dans la trame")
    mode = max(set(modes), key=modes.count)
    return TicFrame(mode=mode, groups=groups, invalid_groups=invalid)


def encode_group(label: str, value: str, mode: TicMode, horodate: str | None = None) -> bytes:
    """Encode un groupe avec son LF, son CR et sa somme de contrôle (simulateur, tests)."""
    if mode is TicMode.STANDARD:
        covered = f"{label}\t{horodate}\t{value}\t" if horodate else f"{label}\t{value}\t"
        text = covered + checksum(covered)
    else:
        covered = f"{label} {value}"
        text = f"{covered} {checksum(covered)}"
    return b"\n" + text.encode("ascii") + b"\r"


def encode_frame(groups: Iterable[TicGroup], mode: TicMode) -> bytes:
    body = b"".join(encode_group(g.label, g.value, mode, g.horodate) for g in groups)
    return bytes([STX]) + body + bytes([ETX])


class FrameAssembler:
    """Reconstitue les trames à partir d'un flux d'octets découpé arbitrairement."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._in_frame = False

    def feed(self, data: bytes) -> list[bytes]:
        """Ajoute des octets ; renvoie le contenu des trames complètes reçues."""
        frames: list[bytes] = []
        for byte in data:
            byte &= 0x7F  # 7 bits de données (7E1)
            if byte == STX:
                self._buffer.clear()
                self._in_frame = True
            elif not self._in_frame:
                continue
            elif byte == ETX:
                frames.append(bytes(self._buffer))
                self._buffer.clear()
                self._in_frame = False
            elif byte == EOT:
                self._buffer.clear()
                self._in_frame = False
            else:
                self._buffer.append(byte)
                if len(self._buffer) > MAX_FRAME_BYTES:
                    self._buffer.clear()
                    self._in_frame = False
        return frames
