"""Réglages modifiables depuis l'interface (spec 008)."""

import json
import logging
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import pytest

from fluzh.adapters.storage.settings_sqlite import SqliteSettingsStore
from fluzh.core.config import AppConfig, NotificationsConfig
from fluzh.core.settings import CoverSettings, SettingsError, SettingsService, catalog
from tests.conftest import NOW, fixed_clock


def service(path: Path | str = ":memory:", config: AppConfig | None = None) -> SettingsService:
    return SettingsService(
        SqliteSettingsStore(path), catalog(config or AppConfig()), clock=fixed_clock
    )


@pytest.mark.spec("REG-01")
def test_catalogue_et_defauts() -> None:
    s = service()
    v = s.values()
    assert v["horaires.ouverture_min"] == "07:30"
    assert v["horaires.ouverture_chambre"] == "12:00"
    assert v["horaires.decalage_fermeture"] == 15
    assert v["climat.chaleur_seuil"] == 24.0
    assert (v["climat.azimut_debut"], v["climat.azimut_fin"]) == (46, 226)
    assert v["climat.pluie_seuil"] == 2.5
    assert v["horaires.jours_sans_ecole"] == ["week-end", "feries", "vacances"]
    assert v["volets.mode"] == "conseil"
    assert len({d.key for d in s.defs}) == len(s.defs)  # clés uniques
    assert s.time("horaires.ouverture_min") == time(7, 30)
    assert s.number("climat.chaleur_seuil") == 24.0


@pytest.mark.spec("REG-07")
def test_valeurs_de_depart_venues_du_fichier() -> None:
    config = AppConfig(
        notifications=NotificationsConfig(
            quiet_start=time(21, 30), quiet_end=time(8), surplus_min_w=250, startup=False
        )
    )
    v = service(config=config).values()
    assert (v["alertes.calme_debut"], v["alertes.calme_fin"]) == ("21:30", "08:00")
    assert (v["alertes.surplus_min"], v["alertes.demarrage"]) == (250, False)


@pytest.mark.spec("REG-01")
@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("horaires.ouverture_min", "4:00", "HH:MM"),
        ("horaires.ouverture_min", "04:30", "entre 05:00 et 11:00"),
        ("horaires.ouverture_min", 730, "heure attendue"),
        ("climat.chaleur_seuil", 41, "entre 15 et 40 °C"),
        ("climat.chaleur_seuil", "24", "nombre attendu"),
        ("climat.chaleur_seuil", True, "nombre attendu"),
        ("horaires.decalage_fermeture", 7.5, "entier"),
        ("alertes.demarrage", "oui", "oui ou non"),
        ("volets.mode", "automatique", "choix possibles : conseil, actif"),
        ("horaires.jours_sans_ecole", ["dimanche"], "choix possibles"),
        ("inconnu", 1, "Réglage inconnu"),
    ],
)
def test_valeurs_refusees(key: str, value: object, message: str) -> None:
    s = service()
    with pytest.raises(SettingsError, match=message):
        s.update({key: value}, "a@b.fr")
    assert s.history() == []


@pytest.mark.spec("REG-01")
@pytest.mark.spec("REG-04")
def test_tout_ou_rien_et_coherence() -> None:
    s = service()
    with pytest.raises(SettingsError, match="début doit être inférieur"):
        s.update({"climat.azimut_debut": 230}, "a@b.fr")
    with pytest.raises(SettingsError):
        s.update({"climat.chaleur_seuil": 26, "climat.pluie_seuil": 99}, "a@b.fr")
    assert s.get("climat.chaleur_seuil") == 24.0
    s.update({"climat.azimut_debut": 230, "climat.azimut_fin": 300}, "a@b.fr")
    assert s.get("climat.azimut_debut") == 230


@pytest.mark.spec("REG-02")
@pytest.mark.spec("REG-03")
def test_enregistre_journalise_et_survit_au_redemarrage(tmp_path: Path) -> None:
    db = tmp_path / "fluzh.sqlite"
    s = service(db)
    s.update({"climat.chaleur_seuil": 26.5, "horaires.jours_sans_ecole": ["vacances"]}, "a@b.fr")
    s.update({"climat.chaleur_seuil": 26.5}, "c@d.fr")  # inchangé : rien de noté
    again = service(db)
    assert again.get("climat.chaleur_seuil") == 26.5
    assert again.get("horaires.jours_sans_ecole") == ["vacances"]
    history = again.history()
    assert {(h.key, h.old, h.new, h.email) for h in history} == {
        ("climat.chaleur_seuil", None, "26.5", "a@b.fr"),
        ("horaires.jours_sans_ecole", None, '["vacances"]', "a@b.fr"),
    }
    assert history[0].ts == NOW
    # Retour à la valeur par défaut : plus rien en base, mais l'historique le note
    again.update({"climat.chaleur_seuil": 24}, "a@b.fr")
    assert "climat.chaleur_seuil" not in SqliteSettingsStore(db).load()
    assert again.history()[0].new is None


@pytest.mark.spec("REG-02")
def test_valeurs_en_base_inconnues_ou_invalides_ignorees(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    db = tmp_path / "f.sqlite"
    store = SqliteSettingsStore(db)
    store._conn.executemany(
        "INSERT INTO settings VALUES (?, ?, 0, 'x')",
        [("ancien.reglage", "1"), ("climat.chaleur_seuil", "99"), ("climat.pluie_seuil", "{")],
    )
    store._conn.commit()
    with caplog.at_level(logging.WARNING):
        s = service(db)
    assert s.get("climat.chaleur_seuil") == 24.0
    assert caplog.text.count("ignoré") == 3


@pytest.mark.spec("REG-03")
def test_historique_garde_deux_ans(tmp_path: Path) -> None:
    store = SqliteSettingsStore(tmp_path / "f.sqlite")
    clock_value = [datetime(2024, 1, 1, tzinfo=UTC)]
    s = SettingsService(store, catalog(AppConfig()), clock=lambda: clock_value[0])
    s.update({"climat.chaleur_seuil": 25}, "a")
    clock_value[0] += timedelta(days=731)
    s.update({"climat.chaleur_seuil": 26}, "a")
    assert [h.new for h in s.history()] == ["26.0"]


@pytest.mark.spec("REG-04")
@pytest.mark.spec("REG-09")
def test_reglages_d_un_volet() -> None:
    s = service()
    assert s.cover("S-1", "Bureau") == CoverSettings("Bureau")
    out = s.update_cover(
        "S-1", {"profile": "chambre", "name": "  Chambre   d'amis "}, "a", "Bureau"
    )
    assert out == CoverSettings("Chambre d'amis", "chambre", True, True)
    out = s.update_cover("S-1", {"programme": False, "climate": False}, "a", "Bureau")
    assert out.manual
    for bad in (
        {"name": ""},
        {"name": "x" * 41},
        {"name": "a\x07b"},
        {"profile": "salon"},
        {"programme": "non"},
        {"couleur": "bleu"},
    ):
        with pytest.raises(SettingsError):
            s.update_cover("S-1", bad, "a", "Bureau")
    with pytest.raises(SettingsError, match="inconnu"):
        s.update_cover("../x", {"profile": "chambre"}, "a", "Bureau")
    s.update_cover("S-1", {"name": "Bureau"}, "a", "Bureau")  # nom par défaut : effacé
    assert "volet.S-1.nom" not in s.store.load()
    assert s.label("volet.S-1.profil", {"S-1": "Bureau"}) == "Volet « Bureau » : profil"
    assert s.label("climat.chaleur_seuil").startswith("Seuil de chaleur")
    assert json.loads(s.store.load()["volet.S-1.profil"]) == "chambre"
