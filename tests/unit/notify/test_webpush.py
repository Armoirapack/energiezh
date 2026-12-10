"""Notifications web : chiffrement, VAPID, envoi (spec 006)."""

import json
import stat
import sys
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from fluzh.adapters.notify.webpush import (
    InvalidSubscriptionError,
    VapidKeys,
    WebPushNotifier,
    b64url_decode,
    b64url_encode,
    check_subscription,
    encrypt,
)
from fluzh.adapters.notify.webpush import http_post as real_http_post
from fluzh.adapters.storage.push_sqlite import SqlitePushStore
from fluzh.domain.notification import Notification, Priority
from tests.push import APPLE, Browser, PushService


def d(text: str) -> bytes:
    return b64url_decode(text)


@pytest.mark.spec("WPN-04")
def test_exemple_de_la_rfc_8291() -> None:
    """Annexe A de la RFC 8291 : même résultat à l'octet près."""
    as_private = ec.derive_private_key(
        int.from_bytes(d("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1()
    )
    body = encrypt(
        b"When I grow up, I want to be a watermelon",
        d(
            "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
        ),
        d("BTBZMqHH6r4Tts7J_aSIgg"),
        as_private=as_private,
        salt=d("DGv6ra1nlYgDCS1FRnbzlw"),
    )
    assert b64url_encode(body) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocIn"
        "mYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNW"
        "QexSgSxsj_Qulcy4a-fN"
    )


@pytest.mark.spec("WPN-04")
def test_chiffrement_aller_retour_et_limites() -> None:
    browser = Browser()
    body = encrypt(b"bonjour", browser.public, browser.auth_secret)
    assert browser.decrypt(body) == b"bonjour"
    assert encrypt(b"x", browser.public, browser.auth_secret) != encrypt(
        b"x", browser.public, browser.auth_secret
    )  # sel et clé éphémère neufs à chaque envoi
    with pytest.raises(ValueError, match="trop longue"):
        encrypt(b"x" * 5000, browser.public, browser.auth_secret)
    with pytest.raises(ValueError, match="16 octets"):
        encrypt(b"x", browser.public, b"court")


@pytest.mark.spec("WPN-06")
def test_cles_vapid_creees_une_fois_droits_600(tmp_path: Path) -> None:
    directory = tmp_path / "vapid"
    assert VapidKeys.load(directory) is None
    keys = VapidKeys.create(directory)
    assert len(d(keys.public_key)) == 65
    assert VapidKeys.load(directory).public_key == keys.public_key  # type: ignore[union-attr]
    if sys.platform != "win32":
        assert stat.S_IMODE((directory / "private_key.pem").stat().st_mode) == 0o600
    with pytest.raises(FileExistsError):
        VapidKeys.create(directory)  # jamais écrasées


def test_cle_vapid_d_un_autre_type_refusee(tmp_path: Path) -> None:
    from cryptography.hazmat.primitives import serialization

    other = ec.generate_private_key(ec.SECP384R1())
    (tmp_path / "private_key.pem").write_bytes(
        other.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    with pytest.raises(ValueError, match="P-256"):
        VapidKeys.load(tmp_path)


@pytest.mark.spec("WPN-04")
def test_en_tete_vapid(tmp_path: Path) -> None:
    keys = VapidKeys.create(tmp_path)
    header = keys.authorization(APPLE + "/x", "mailto:admin@example.org", now=1_000_000)
    token = header.split("t=")[1].split(",")[0]
    assert header.endswith(f"k={keys.public_key}")
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), d(keys.public_key))
    claims = jwt.decode(
        token,
        public,
        algorithms=["ES256"],
        audience="https://web.push.apple.com",
        options={"verify_exp": False},
    )
    assert claims == {
        "aud": "https://web.push.apple.com",
        "exp": 1_000_000 + 12 * 3600,
        "sub": "mailto:admin@example.org",
    }


@pytest.mark.spec("WPN-03")
@pytest.mark.parametrize(
    "endpoint",
    [
        "https://web.push.apple.com/abc",
        "https://fcm.googleapis.com/fcm/send/abc",
        "https://updates.push.services.mozilla.com/wpush/v2/abc",
        "https://wns2-par02p.notify.windows.com/w/?token=abc",
    ],
)
def test_services_d_envoi_connus(endpoint: str) -> None:
    b = Browser().subscription(endpoint)
    check_subscription(b.endpoint, b.p256dh, b.auth)


@pytest.mark.spec("WPN-03")
@pytest.mark.parametrize(
    "endpoint",
    [
        "http://web.push.apple.com/abc",  # pas de HTTPS
        "https://exemple.fr/abc",  # service inconnu
        "https://push.apple.com.exemple.fr/abc",  # faux suffixe
        "https://192.168.86.1/abc",
    ],
)
def test_services_d_envoi_inconnus_refuses(endpoint: str) -> None:
    b = Browser().subscription(endpoint)
    with pytest.raises(InvalidSubscriptionError, match="inconnu"):
        check_subscription(b.endpoint, b.p256dh, b.auth)


@pytest.mark.spec("WPN-03")
def test_cles_d_abonnement_illisibles() -> None:
    good = Browser().subscription()
    with pytest.raises(InvalidSubscriptionError):
        check_subscription(APPLE, "pas-une-cle", good.auth)
    with pytest.raises(InvalidSubscriptionError):
        check_subscription(APPLE, good.p256dh, b64url_encode(b"court"))


def notifier(tmp_path: Path, service: PushService) -> WebPushNotifier:
    store = SqlitePushStore(tmp_path / "f.sqlite")
    return WebPushNotifier(
        store,
        VapidKeys.create(tmp_path / "vapid"),
        "mailto:admin@example.org",
        click_url="https://fluzh.fr",
        post=service,
    )


@pytest.mark.spec("WPN-04")
@pytest.mark.spec("WPN-08")
def test_envoi_chiffre_a_tous_les_abonnes(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO")
    service = PushService()
    wp = notifier(tmp_path, service)
    alice, bob = Browser(), Browser()
    wp.store.add(alice.subscription(APPLE + "/alice"))
    wp.store.add(bob.subscription("https://fcm.googleapis.com/fcm/send/bob"))
    wp.send(Notification("Surplus solaire", "Lancez une machine.", Priority.HIGH, ("sunny",)))
    sent = {url: (body, headers) for url, body, headers in service.requests}
    assert len(sent) == 2
    body, headers = sent[APPLE + "/alice"]
    assert headers["Urgency"] == "high"
    assert headers["TTL"] == "43200"
    assert headers["Content-Encoding"] == "aes128gcm"
    assert headers["Authorization"].startswith("vapid t=")
    assert json.loads(alice.decrypt(body)) == {
        "title": "☀️ Surplus solaire",
        "body": "Lancez une machine.",
        "url": "https://fluzh.fr",
    }
    bob_body = sent["https://fcm.googleapis.com/fcm/send/bob"][0]
    assert json.loads(bob.decrypt(bob_body))["title"] == "☀️ Surplus solaire"
    assert "Notification « Surplus solaire » envoyée à 2 appareil(s)" in caplog.text


@pytest.mark.spec("WPN-04")
def test_urgence_normale_et_titre_sans_icone(tmp_path: Path) -> None:
    service = PushService()
    wp = notifier(tmp_path, service)
    browser = Browser()
    wp.store.add(browser.subscription())
    wp.send(Notification("Info", "…", Priority.DEFAULT, ("inconnu",)))
    _, body, headers = service.requests[0]
    assert headers["Urgency"] == "normal"
    assert json.loads(browser.decrypt(body))["title"] == "Info"


@pytest.mark.spec("WPN-05")
@pytest.mark.parametrize("status", [404, 410])
def test_abonnement_disparu_supprime(tmp_path: Path, status: int) -> None:
    service = PushService(status={APPLE + "/old": status})
    wp = notifier(tmp_path, service)
    wp.store.add(Browser().subscription(APPLE + "/old"))
    wp.store.add(Browser().subscription(APPLE + "/new"))
    report = wp.send_all(Notification("t", "m"))
    assert (report.sent, report.gone, report.failed) == (1, 1, 0)
    assert [s.endpoint for s in wp.store.all()] == [APPLE + "/new"]


@pytest.mark.spec("WPN-05")
def test_echecs_journalises_sans_supprimer(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    service = PushService(status={APPLE: 500})
    wp = notifier(tmp_path, service)
    wp.store.add(Browser().subscription())
    with pytest.raises(OSError, match="aucun envoi réussi"):
        wp.send(Notification("t", "m"))
    assert "réponse 500" in caplog.text
    assert len(wp.store.all()) == 1
    service.error = OSError("réseau coupé")
    assert wp.send_all(Notification("t", "m")).failed == 1
    assert "réseau coupé" in caplog.text


def test_sans_abonne_rien_a_envoyer(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO")
    service = PushService()
    wp = notifier(tmp_path, service)
    wp.send(Notification("Seul", "m"))
    assert service.requests == []
    assert "Aucun appareil abonné" in caplog.text
    assert "envoyée à" not in caplog.text


class _Response:
    status = 201

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *exc: object) -> None:
        pass


def test_http_post(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.error
    import urllib.request

    from fluzh.adapters.notify import webpush

    seen: list[urllib.request.Request] = []

    def ok(request: urllib.request.Request, timeout: float) -> _Response:
        seen.append(request)
        return _Response()

    monkeypatch.setattr(urllib.request, "urlopen", ok)
    assert real_http_post(APPLE, b"x", {"TTL": "1"}, 5) == 201
    assert seen[0].method == "POST"
    assert seen[0].data == b"x"

    def gone(request: urllib.request.Request, timeout: float) -> _Response:
        raise urllib.error.HTTPError(APPLE, 410, "Gone", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(urllib.request, "urlopen", gone)
    assert real_http_post(APPLE, b"x", {}, 5) == 410
    assert webpush.http_post is not real_http_post  # bloqué par conftest
