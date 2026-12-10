"""Notifications web (Web Push) : spec 006, ADR 0009.

- chiffrement du contenu de bout en bout, RFC 8291 (``aes128gcm``, RFC 8188) ;
- identification du serveur auprès du service d'envoi par VAPID, RFC 8292 ;
- envoi direct depuis le Pi vers le service d'envoi (Apple, Google, Mozilla, Microsoft).
"""

import base64
import json
import logging
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from fluzh.domain.notification import Notification, Priority
from fluzh.ports.push import PushSubscription, PushSubscriptionStore

log = logging.getLogger(__name__)

TTL_S = 12 * 3600  # WPN-04
RECORD_SIZE = 4096
VAPID_VALIDITY_S = 12 * 3600  # au plus 24 h (RFC 8292)
PRIVATE_KEY_FILE = "private_key.pem"

# Services d'envoi acceptés (WPN-03) : Fluzh n'envoie rien ailleurs.
PUSH_SERVICE_HOSTS = (
    "push.apple.com",
    "fcm.googleapis.com",
    "push.services.mozilla.com",
    "notify.windows.com",
)

# Noms d'icône des notifications (domain.notification) → emoji affiché devant le titre.
EMOJI = {
    "sunny": "☀️",
    "warning": "⚠️",
    "rocket": "🚀",
    "white_check_mark": "✅",
}


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _public_bytes(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(
    plaintext: bytes,
    ua_public: bytes,
    auth_secret: bytes,
    *,
    as_private: ec.EllipticCurvePrivateKey | None = None,
    salt: bytes | None = None,
) -> bytes:
    """Chiffre ``plaintext`` pour un navigateur (RFC 8291, un seul enregistrement).

    ``as_private`` et ``salt`` sont tirés au hasard à chaque envoi ; ils ne sont donnés
    que pour vérifier l'exemple de la RFC.
    """
    if as_private is None:
        as_private = ec.generate_private_key(ec.SECP256R1())
    if salt is None:
        salt = os.urandom(16)
    if len(salt) != 16 or len(auth_secret) != 16:
        raise ValueError("sel et secret d'authentification : 16 octets")
    as_public = _public_bytes(as_private.public_key())
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    ecdh_secret = as_private.exchange(ec.ECDH(), peer)
    ikm = _hkdf(auth_secret, ecdh_secret, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    if len(plaintext) + 1 + 16 > RECORD_SIZE:
        raise ValueError("notification trop longue")
    ciphertext = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(as_public)]) + as_public
    return header + ciphertext


# ---- clés VAPID (WPN-06) -----------------------------------------------------------------
class VapidKeys:
    def __init__(self, private_key: ec.EllipticCurvePrivateKey) -> None:
        self._key = private_key
        self.public_key = b64url_encode(_public_bytes(private_key.public_key()))

    @classmethod
    def load(cls, directory: Path) -> "VapidKeys | None":
        """Lit la clé privée ; ``None`` si elle n'a pas encore été créée."""
        path = directory / PRIVATE_KEY_FILE
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return None
        key = serialization.load_pem_private_key(data, password=None)
        if not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != "secp256r1":
            raise ValueError(f"{path} : clé P-256 attendue")
        return cls(key)

    @classmethod
    def create(cls, directory: Path) -> "VapidKeys":
        """Crée la clé privée (droits 600). Refuse d'écraser une clé existante."""
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        fd = os.open(directory / PRIVATE_KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(pem)
        return cls(key)

    def authorization(self, endpoint: str, contact: str, now: float | None = None) -> str:
        """En-tête ``Authorization`` VAPID pour le service d'envoi de ``endpoint``."""
        parts = urlsplit(endpoint)
        claims = {
            "aud": f"{parts.scheme}://{parts.netloc}",
            "exp": int((time.time() if now is None else now) + VAPID_VALIDITY_S),
            "sub": contact,
        }
        token = jwt.encode(claims, self._key, algorithm="ES256")
        return f"vapid t={token}, k={self.public_key}"


# ---- validation des abonnements (WPN-03) --------------------------------------------------
class InvalidSubscriptionError(ValueError):
    pass


def check_subscription(endpoint: str, p256dh: str, auth: str) -> None:
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not any(
        host == h or host.endswith("." + h) for h in PUSH_SERVICE_HOSTS
    ):
        raise InvalidSubscriptionError("service d'envoi inconnu")
    try:
        key = b64url_decode(p256dh)
        secret = b64url_decode(auth)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key)
    except ValueError as exc:
        raise InvalidSubscriptionError("clés de l'abonnement illisibles") from exc
    if len(key) != 65 or len(secret) != 16:
        raise InvalidSubscriptionError("clés de l'abonnement de taille inattendue")


# ---- envoi --------------------------------------------------------------------------------
type Poster = Callable[[str, bytes, dict[str, str], float], int]


def http_post(url: str, body: bytes, headers: dict[str, str], timeout: float) -> int:
    """POST ; renvoie le code HTTP. Lève ``OSError`` si le service est injoignable."""
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status: int = response.status
            return status
    except urllib.error.HTTPError as exc:
        return exc.code


@dataclass(frozen=True, slots=True)
class DeliveryReport:
    sent: int = 0
    gone: int = 0  # abonnements disparus, supprimés (WPN-05)
    failed: int = 0

    @property
    def total(self) -> int:
        return self.sent + self.gone + self.failed


class WebPushNotifier:
    """Implémente ``Notifier`` : envoie chaque notification à tous les abonnements."""

    def __init__(
        self,
        store: PushSubscriptionStore,
        keys: VapidKeys,
        contact: str,
        *,
        click_url: str = "/",
        timeout_s: float = 10.0,
        post: Poster | None = None,  # défaut : http_post
    ) -> None:
        self.store = store
        self.keys = keys
        self._contact = contact
        self._click = click_url
        self._timeout = timeout_s
        self._post = post

    def payload(self, n: Notification) -> bytes:
        emoji = next((EMOJI[t] for t in n.tags if t in EMOJI), "")
        title = f"{emoji} {n.title}" if emoji else n.title
        return json.dumps(
            {"title": title, "body": n.message, "url": self._click}, ensure_ascii=False
        ).encode("utf-8")

    def deliver(self, sub: PushSubscription, n: Notification) -> DeliveryReport:
        """Envoie à un seul appareil (essai à l'abonnement, WPN-03)."""
        try:
            body = encrypt(self.payload(n), b64url_decode(sub.p256dh), b64url_decode(sub.auth))
            headers = {
                "Authorization": self.keys.authorization(sub.endpoint, self._contact),
                "Content-Encoding": "aes128gcm",
                "Content-Type": "application/octet-stream",
                "TTL": str(TTL_S),
                "Urgency": "high" if n.priority >= Priority.HIGH else "normal",
            }
            post = self._post or http_post
            status = post(sub.endpoint, body, headers, self._timeout)
        except (OSError, ValueError) as exc:
            log.warning("Notification web vers %s : %s", sub.email, exc)
            return DeliveryReport(failed=1)
        if 200 <= status < 300:
            return DeliveryReport(sent=1)
        if status in (404, 410):
            self.store.remove(sub.endpoint)
            log.info("Abonnement de %s disparu (%s) : supprimé", sub.email, status)
            return DeliveryReport(gone=1)
        log.warning("Notification web vers %s : réponse %s", sub.email, status)
        return DeliveryReport(failed=1)

    def send_all(self, notification: Notification) -> DeliveryReport:
        sent = gone = failed = 0
        for sub in self.store.all():
            r = self.deliver(sub, notification)
            sent, gone, failed = sent + r.sent, gone + r.gone, failed + r.failed
        return DeliveryReport(sent, gone, failed)

    def send(self, notification: Notification) -> None:
        report = self.send_all(notification)
        if report.total == 0:
            log.info("Aucun appareil abonné : « %s » non envoyée", notification.title)
        elif report.sent == 0 and report.failed:
            raise OSError(f"aucun envoi réussi ({report.failed} échecs)")
        else:
            log.info(
                "Notification « %s » envoyée à %d appareil(s)", notification.title, report.sent
            )
