"""Contrôle d'accès par Cloudflare Access et en-têtes de sécurité (spec 005).

Cloudflare Access laisse passer seulement les adresses autorisées, puis ajoute à
chaque requête un jeton signé (``Cf-Access-Jwt-Assertion``). Fluzh le vérifie
lui-même (signature, audience, émetteur, expiration) et contrôle l'adresse avec
sa propre liste : une erreur de réglage chez Cloudflare ne suffit pas à ouvrir
l'accès (ADR 0008).
"""

import logging
from http.cookies import CookieError, SimpleCookie
from typing import Any, Protocol

import anyio
import jwt
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger(__name__)

TOKEN_HEADER = b"cf-access-jwt-assertion"
TOKEN_COOKIE = "CF_Authorization"
LOGOUT_URL = "/cdn-cgi/access/logout"
LOOPBACK = frozenset({"127.0.0.1", "::1"})
LEEWAY_S = 60  # tolérance d'horloge entre Cloudflare et le Pi

SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"cache-control", b"no-store"),
    (b"strict-transport-security", b"max-age=31536000"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
)


class AccessDeniedError(Exception):
    """Jeton absent, invalide ou adresse non autorisée."""


class SigningKey(Protocol):
    key: Any


class JwksClient(Protocol):
    """Fournit la clé publique qui a signé un jeton (``jwt.PyJWKClient``)."""

    def get_signing_key_from_jwt(self, token: str) -> SigningKey: ...


class AccessVerifier(Protocol):
    def verify(self, token: str | None) -> str:
        """Renvoie l'adresse mail de la personne, ou lève ``AccessDeniedError``."""
        ...


class CloudflareAccessVerifier:
    """Vérifie un jeton Cloudflare Access (FAM-01) et l'adresse qu'il porte (FAM-02)."""

    def __init__(
        self,
        team_domain: str,
        audience: str,
        allowed_emails: tuple[str, ...],
        jwks: JwksClient | None = None,
    ) -> None:
        self._issuer = f"https://{team_domain}"
        self._audience = audience
        self._allowed = frozenset(e.lower() for e in allowed_emails)
        # Clés mises en cache une heure ; rechargées si le jeton cite une clé inconnue.
        self._jwks: JwksClient = jwks or jwt.PyJWKClient(
            f"{self._issuer}/cdn-cgi/access/certs", cache_jwk_set=True, lifespan=3600
        )

    def verify(self, token: str | None) -> str:
        if not token:
            raise AccessDeniedError("jeton absent")
        try:
            key = self._jwks.get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                audience=self._audience,
                issuer=self._issuer,
                leeway=LEEWAY_S,
                options={"require": ["exp", "iat", "aud", "iss"]},
            )
        except jwt.PyJWKClientConnectionError as exc:
            raise AccessDeniedError(f"clés Cloudflare injoignables : {exc}") from exc
        except (jwt.PyJWKClientError, jwt.InvalidTokenError) as exc:
            raise AccessDeniedError(f"jeton invalide : {exc}") from exc
        email = claims.get("email")
        if not isinstance(email, str) or email.lower() not in self._allowed:
            raise AccessDeniedError("adresse non autorisée")
        return email.lower()


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", ()):
        if key == name:
            return str(value.decode("latin-1"))
    return None


def token_from(scope: Scope) -> str | None:
    """Le jeton est dans l'en-tête ajouté par Cloudflare, sinon dans son cookie."""
    token = _header(scope, TOKEN_HEADER)
    if token:
        return token
    raw_cookie = _header(scope, b"cookie")
    if not raw_cookie:
        return None
    cookies: SimpleCookie = SimpleCookie()
    try:
        cookies.load(raw_cookie)
    except CookieError:
        return None
    morsel = cookies.get(TOKEN_COOKIE)
    return morsel.value if morsel else None


def is_local_health(scope: Scope) -> bool:
    """``/health`` depuis le conteneur lui-même (Docker, deploy.py) : sans jeton (FAM-03)."""
    client = scope.get("client")
    return (
        scope["type"] == "http"
        and scope.get("path") == "/health"
        and client is not None
        and client[0] in LOOPBACK
    )


class AccessMiddleware:
    """Refuse toute requête HTTP ou WebSocket sans jeton valide (FAM-01 à FAM-03)."""

    def __init__(self, app: ASGIApp, verifier: AccessVerifier) -> None:
        self.app = app
        self.verifier = verifier

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket") or is_local_health(scope):
            await self.app(scope, receive, send)
            return
        try:
            email = await anyio.to_thread.run_sync(self.verifier.verify, token_from(scope))
        except AccessDeniedError as exc:
            client = scope.get("client")
            log.warning(
                "Accès refusé (%s %s, client %s) : %s",
                scope["type"],
                scope.get("path"),
                client[0] if client else "?",
                exc,
            )
            if scope["type"] == "websocket":
                # Fermer avant d'accepter : le serveur répond 403 à la demande de connexion.
                await send({"type": "websocket.close", "code": 1008})
            else:
                await PlainTextResponse("Accès refusé", status_code=403)(scope, receive, send)
            return
        scope.setdefault("state", {})["user_email"] = email
        await self.app(scope, receive, send)


class SecurityHeadersMiddleware:
    """Ajoute à chaque réponse HTTP l'interdiction du cache et les en-têtes de sécurité (FAM-06)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                ours = {k for k, _ in SECURITY_HEADERS}
                kept = [(k, v) for k, v in message.get("headers", []) if k.lower() not in ours]
                message["headers"] = [*kept, *SECURITY_HEADERS]
            await send(message)

        await self.app(scope, receive, send_with_headers)
