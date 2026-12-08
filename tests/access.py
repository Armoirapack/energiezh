"""Jetons Cloudflare Access de test : vraies signatures RSA, clés publiques en mémoire."""

import time
from dataclasses import dataclass
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey, RSAPublicKey

TEAM = "maison.cloudflareaccess.com"
ISSUER = f"https://{TEAM}"
AUD = "0123456789abcdef" * 4
ALLOWED = ("alice@exemple.fr", "bob@exemple.fr")


def new_key() -> RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


KEY = new_key()
OTHER_KEY = new_key()  # clé qui n'appartient pas à l'équipe


@dataclass
class _Signing:
    key: Any


class FakeJwks:
    """Comme ``jwt.PyJWKClient`` : renvoie la clé publique citée par le jeton (``kid``)."""

    def __init__(self, keys: dict[str, RSAPublicKey] | None = None) -> None:
        self.keys = keys if keys is not None else {"k1": KEY.public_key()}
        self.calls = 0

    def get_signing_key_from_jwt(self, token: str) -> _Signing:
        self.calls += 1
        kid = jwt.get_unverified_header(token).get("kid")
        if kid not in self.keys:
            raise jwt.PyJWKClientError(f"clé inconnue : {kid}")
        return _Signing(self.keys[kid])


def token(
    email: str | None = "alice@exemple.fr",
    *,
    key: RSAPrivateKey = KEY,
    kid: str = "k1",
    aud: str = AUD,
    iss: str = ISSUER,
    expires_in: float = 3600,
    algorithm: str = "RS256",
) -> str:
    now = time.time()
    claims: dict[str, Any] = {
        "aud": [aud],
        "iss": iss,
        "iat": int(now),
        "exp": int(now + expires_in),
    }
    if email is not None:
        claims["email"] = email
    signing_key: Any = key if algorithm == "RS256" else "secret-partage-hs256-pour-le-test!"
    return jwt.encode(claims, signing_key, algorithm=algorithm, headers={"kid": kid})
