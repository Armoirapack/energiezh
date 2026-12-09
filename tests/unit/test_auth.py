"""Vérification des jetons Cloudflare Access (spec 005)."""

import pytest

from fluzh.adapters.web.auth import AccessDeniedError, CloudflareAccessVerifier, token_from
from tests.access import ALLOWED, AUD, OTHER_KEY, TEAM, FakeJwks, token


@pytest.fixture
def verifier() -> CloudflareAccessVerifier:
    return CloudflareAccessVerifier(TEAM, AUD, ALLOWED, jwks=FakeJwks())


@pytest.mark.spec("FAM-01")
def test_jeton_valide(verifier: CloudflareAccessVerifier) -> None:
    assert verifier.verify(token("Alice@Exemple.fr")) == "alice@exemple.fr"


@pytest.mark.spec("FAM-01")
@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (None, "absent"),
        ("", "absent"),
        ("pas-un-jeton", "invalide"),
        (token(key=OTHER_KEY), "invalide"),  # signature d'une autre clé
        (token(kid="inconnue"), "invalide"),  # clé inconnue de l'équipe
        (token(aud="autre-application-0000"), "invalide"),
        (token(iss="https://autre.cloudflareaccess.com"), "invalide"),
        (token(expires_in=-3600), "invalide"),  # expiré (au-delà de la tolérance)
        (token(algorithm="HS256"), "invalide"),  # algorithme non admis
    ],
)
def test_jetons_refuses(verifier: CloudflareAccessVerifier, bad: str | None, reason: str) -> None:
    with pytest.raises(AccessDeniedError, match=reason):
        verifier.verify(bad)


@pytest.mark.spec("FAM-01")
def test_tolerance_d_horloge(verifier: CloudflareAccessVerifier) -> None:
    assert verifier.verify(token(expires_in=-30)) == "alice@exemple.fr"


@pytest.mark.spec("FAM-02")
@pytest.mark.parametrize("email", ["mallory@exemple.fr", None])
def test_adresse_hors_liste(verifier: CloudflareAccessVerifier, email: str | None) -> None:
    with pytest.raises(AccessDeniedError, match="non autorisée"):
        verifier.verify(token(email))


@pytest.mark.spec("FAM-01")
def test_jeton_lu_dans_l_en_tete_puis_le_cookie() -> None:
    def scope(*headers: tuple[bytes, bytes]) -> dict[str, object]:
        return {"type": "http", "headers": list(headers)}

    assert token_from(scope((b"cf-access-jwt-assertion", b"abc"))) == "abc"
    assert token_from(scope((b"cookie", b"x=1; CF_Authorization=def"))) == "def"
    assert token_from(scope((b"cookie", b"x=1"))) is None
    assert token_from(scope()) is None


@pytest.mark.spec("FAM-01")
def test_cles_injoignables_l_acces_reste_ferme() -> None:
    import jwt

    class Unreachable:
        def get_signing_key_from_jwt(self, token: str) -> object:
            raise jwt.PyJWKClientConnectionError("réseau coupé")

    verifier = CloudflareAccessVerifier(TEAM, AUD, ALLOWED, jwks=Unreachable())  # type: ignore[arg-type]
    with pytest.raises(AccessDeniedError, match="injoignables"):
        verifier.verify(token())


@pytest.mark.spec("FAM-01")
def test_cookie_illisible_ignore() -> None:
    assert (
        token_from({"type": "http", "headers": [(b"cookie", b'CF_Authorization="sans fin')]})
        is None
    )
