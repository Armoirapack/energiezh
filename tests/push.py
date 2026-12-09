"""Navigateur et service d'envoi factices pour les notifications web (spec 006)."""

import os
from dataclasses import dataclass, field

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from fluzh.adapters.notify.webpush import b64url_decode, b64url_encode
from fluzh.ports.push import PushSubscription

APPLE = "https://web.push.apple.com/QGuQyavXutnMH"


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


@dataclass
class Browser:
    """Clés d'un navigateur abonné ; sait déchiffrer ce que Fluzh lui envoie (RFC 8291)."""

    key: ec.EllipticCurvePrivateKey = field(
        default_factory=lambda: ec.generate_private_key(ec.SECP256R1())
    )
    auth_secret: bytes = field(default_factory=lambda: os.urandom(16))

    @property
    def public(self) -> bytes:
        return self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )

    def subscription(self, endpoint: str = APPLE, email: str = "a@example.org") -> PushSubscription:
        return PushSubscription(
            endpoint, b64url_encode(self.public), b64url_encode(self.auth_secret), email
        )

    def json(self, endpoint: str = APPLE) -> dict[str, object]:
        s = self.subscription(endpoint)
        return {
            "endpoint": endpoint,
            "expirationTime": None,
            "keys": {"p256dh": s.p256dh, "auth": s.auth},
        }

    def decrypt(self, body: bytes) -> bytes:
        salt, idlen = body[:16], body[20]
        as_public = body[21 : 21 + idlen]
        peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public)
        secret = self.key.exchange(ec.ECDH(), peer)
        ikm = _hkdf(self.auth_secret, secret, b"WebPush: info\x00" + self.public + as_public, 32)
        cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
        nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
        padded = AESGCM(cek).decrypt(nonce, body[21 + idlen :], None)
        assert padded.endswith(b"\x02")
        return padded[:-1]


@dataclass
class PushService:
    """Service d'envoi factice : garde les requêtes, répond ``status`` (par endpoint)."""

    status: dict[str, int] = field(default_factory=dict)
    error: OSError | None = None
    requests: list[tuple[str, bytes, dict[str, str]]] = field(default_factory=list)

    def __call__(self, url: str, body: bytes, headers: dict[str, str], timeout: float) -> int:
        if self.error is not None:
            raise self.error
        self.requests.append((url, body, headers))
        return self.status.get(url, 201)


__all__ = ["APPLE", "Browser", "PushService", "b64url_decode"]
