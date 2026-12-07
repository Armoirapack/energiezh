import pytest

from energiezh.adapters.tic.protocol import (
    EOT,
    ETX,
    STX,
    FrameAssembler,
    TicDecodeError,
    TicGroup,
    TicMode,
    checksum,
    encode_frame,
    encode_group,
    parse_frame,
    parse_group,
)

ADSC = "041876097582"


def test_checksum_calcule_a_la_main() -> None:
    # "IINST 002" : somme = 569 ; 569 & 0x3F = 57 ; 57 + 0x20 = 89 = "Y"
    assert checksum("IINST 002") == "Y"


@pytest.mark.spec("LNK-02")
def test_groupe_historique() -> None:
    assert parse_group("IINST 002 Y") == (TicMode.HISTORIQUE, TicGroup("IINST", "002"))


@pytest.mark.spec("LNK-01")
def test_groupe_standard_sans_horodate() -> None:
    raw = "SINSTS\t01234\t" + checksum("SINSTS\t01234\t")
    assert parse_group(raw) == (TicMode.STANDARD, TicGroup("SINSTS", "01234"))


@pytest.mark.spec("LNK-01")
def test_groupe_standard_avec_horodate_et_donnee_vide() -> None:
    covered = "DATE\tH261207154117\t\t"
    mode, group = parse_group(covered + checksum(covered))
    assert mode is TicMode.STANDARD
    assert group == TicGroup("DATE", "", "H261207154117")


@pytest.mark.spec("LNK-01")
def test_donnee_standard_avec_espaces() -> None:
    covered = "LTARF\t  HEURE  PLEINE  \t"
    assert parse_group(covered + checksum(covered))[1].value == "  HEURE  PLEINE  "


@pytest.mark.spec("LNK-01")
@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("IINST 002 Z", "somme de contrôle"),
        ("SINSTS\t01234\t!", "somme de contrôle"),
        ("IINST;002;Y", "séparateur"),
        ("AB", "trop court"),
        ("a b " + checksum("a b"), "étiquette"),
        ("A\tB\tC\tD\t" + checksum("A\tB\tC\tD\t"), "nombre de champs"),
        ("SINSTS\t01é34\t?", "ASCII"),
        ("IINST002 " + checksum("IINST002"), "donnée absente"),
    ],
)
def test_groupes_invalides(raw: str, message: str) -> None:
    with pytest.raises(TicDecodeError, match=message):
        parse_group(raw)


def _payload(*groups: bytes) -> bytes:
    return b"".join(groups)


@pytest.mark.spec("LNK-01")
def test_trame_standard_ligne_corrompue_ignoree_et_comptee() -> None:
    payload = _payload(
        encode_group("ADSC", ADSC, TicMode.STANDARD),
        b"\nSINSTS\t00999\tX\r",  # checksum faux
        encode_group("SINSTI", "00450", TicMode.STANDARD),
    )
    frame = parse_frame(payload)
    assert frame.mode is TicMode.STANDARD
    assert frame.value("SINSTI") == "00450"
    assert frame.value("SINSTS") is None
    assert frame.invalid_groups == 1


@pytest.mark.spec("LNK-02")
def test_trame_historique() -> None:
    payload = _payload(
        encode_group("ADCO", ADSC, TicMode.HISTORIQUE),
        encode_group("PAPP", "00420", TicMode.HISTORIQUE),
    )
    frame = parse_frame(payload)
    assert frame.mode is TicMode.HISTORIQUE
    assert frame.value("PAPP") == "00420"


def test_trame_sans_groupe_valide() -> None:
    with pytest.raises(TicDecodeError, match="aucun groupe"):
        parse_frame(b"\nn'importe quoi\r")


@pytest.mark.spec("LNK-06")
def test_repr_de_trame_ne_contient_pas_l_identifiant() -> None:
    frame = parse_frame(encode_group("ADSC", ADSC, TicMode.STANDARD))
    assert ADSC not in repr(frame)


def test_encode_frame_aller_retour() -> None:
    groups = [TicGroup("EAST", "000012345"), TicGroup("DATE", "", "E260701120000")]
    data = encode_frame(groups, TicMode.STANDARD)
    assert data[0] == STX
    assert data[-1] == ETX
    frame = parse_frame(data[1:-1])
    assert list(frame.groups.values()) == groups


class TestFrameAssembler:
    FRAME = encode_frame([TicGroup("SINSTS", "00100")], TicMode.STANDARD)

    def test_trame_decoupee_en_morceaux(self) -> None:
        asm = FrameAssembler()
        chunks = [self.FRAME[i : i + 3] for i in range(0, len(self.FRAME), 3)]
        results = [frame for chunk in chunks for frame in asm.feed(chunk)]
        assert results == [self.FRAME[1:-1]]

    def test_octets_avant_le_debut_ignores(self) -> None:
        assert FrameAssembler().feed(b"bruit" + self.FRAME) == [self.FRAME[1:-1]]

    def test_plusieurs_trames(self) -> None:
        assert len(FrameAssembler().feed(self.FRAME * 3)) == 3

    def test_eot_interrompt_la_trame(self) -> None:
        asm = FrameAssembler()
        assert asm.feed(self.FRAME[:5] + bytes([EOT]) + self.FRAME[5:]) == []
        assert asm.feed(self.FRAME) == [self.FRAME[1:-1]]

    def test_bit_de_parite_supprime(self) -> None:
        with_parity = bytes(b | 0x80 for b in self.FRAME)
        assert FrameAssembler().feed(with_parity) == [self.FRAME[1:-1]]

    def test_trame_trop_longue_abandonnee(self) -> None:
        asm = FrameAssembler()
        assert asm.feed(bytes([STX]) + b"x" * 5000 + bytes([ETX])) == []
        assert asm.feed(self.FRAME) == [self.FRAME[1:-1]]
