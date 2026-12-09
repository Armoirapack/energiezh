"""Section ``auth`` de la configuration (spec 005)."""

import pytest
from pydantic import ValidationError

from fluzh.core.config import AppConfig, AuthConfig

TEAM = "maison.cloudflareaccess.com"
AUD = "a" * 64


@pytest.mark.spec("FAM-04")
def test_par_defaut_aucun_controle() -> None:
    assert AppConfig().auth.mode == "none"


@pytest.mark.spec("FAM-02")
def test_configuration_complete_et_adresses_normalisees() -> None:
    auth = AuthConfig(
        mode="cloudflare_access",
        team_domain=TEAM,
        audience=AUD,
        allowed_emails=(" Alice@Exemple.FR ", "bob@exemple.fr"),
    )
    assert auth.allowed_emails == ("alice@exemple.fr", "bob@exemple.fr")


@pytest.mark.spec("FAM-02")
def test_liste_vide_refusee() -> None:
    with pytest.raises(ValidationError, match="allowed_emails"):
        AuthConfig(mode="cloudflare_access", team_domain=TEAM, audience=AUD)


@pytest.mark.spec("FAM-01")
@pytest.mark.parametrize("missing", ["team_domain", "audience"])
def test_reglages_obligatoires(missing: str) -> None:
    values: dict[str, object] = {
        "mode": "cloudflare_access",
        "team_domain": TEAM,
        "audience": AUD,
        "allowed_emails": ("alice@exemple.fr",),
    }
    del values[missing]
    with pytest.raises(ValidationError, match=missing):
        AuthConfig.model_validate(values)


@pytest.mark.spec("FAM-01")
def test_domaine_d_equipe_verifie() -> None:
    with pytest.raises(ValidationError):
        AuthConfig(team_domain="exemple.com")


@pytest.mark.spec("FAM-02")
def test_adresse_invalide_refusee() -> None:
    with pytest.raises(ValidationError, match="adresses invalides"):
        AuthConfig(allowed_emails=("pas-une-adresse",))


def test_contact_des_notifications_obligatoire() -> None:
    wp = AppConfig.model_validate(
        {"notifications": {"webpush": {"contact": "mailto:a@exemple.fr"}}}
    ).notifications.webpush
    assert wp is not None
    with pytest.raises(ValidationError, match="contact"):
        AppConfig.model_validate({"notifications": {"webpush": {"contact": "admin"}}})
