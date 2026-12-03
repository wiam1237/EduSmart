"""Chargement du modèle au démarrage de l'API (app.services.prediction)."""

import shutil
from pathlib import Path

import pytest
from conftest import ROOT, necessite_modele

from app.services import prediction


@pytest.fixture
def etat_isole(monkeypatch):
    """Les tests qui modifient l'état chargé le retrouvent intact ensuite."""
    monkeypatch.setattr(prediction, "_modele", prediction._modele)
    monkeypatch.setattr(prediction, "_erreur", prediction._erreur)


def test_racine_du_projet_trouvee_depuis_le_backend() -> None:
    assert prediction.trouver_racine_projet() == ROOT


def test_racine_introuvable_donne_un_message_clair(tmp_path: Path) -> None:
    with pytest.raises(prediction.ModeleIndisponible, match="src/paths.py"):
        prediction.trouver_racine_projet(tmp_path / "a" / "b.py")


def test_dossier_models_vide_message_clair(tmp_path: Path) -> None:
    with pytest.raises(prediction.ModeleIndisponible) as erreur:
        prediction.charger(tmp_path)
    assert erreur.value.status_code == 503
    assert "vide ou absent" in erreur.value.message
    assert "python -m src.machine_learning.model_store" in erreur.value.message


def test_dossier_models_absent_message_clair(tmp_path: Path) -> None:
    with pytest.raises(prediction.ModeleIndisponible, match="vide ou absent"):
        prediction.charger(tmp_path / "inexistant")


@necessite_modele
def test_reference_shap_manquante(tmp_path: Path) -> None:
    for nom in ("modele_final.joblib", "modele_final.json"):
        shutil.copy(ROOT / "models" / nom, tmp_path / nom)
    with pytest.raises(prediction.ModeleIndisponible, match="shap_reference.json"):
        prediction.charger(tmp_path)


@necessite_modele
def test_modele_modifie_refuse(tmp_path: Path) -> None:
    for fichier in (ROOT / "models").iterdir():
        shutil.copy(fichier, tmp_path / fichier.name)
    (tmp_path / "modele_final.joblib").write_bytes(b"autre contenu")
    with pytest.raises(prediction.ModeleIndisponible, match="empreinte"):
        prediction.charger(tmp_path)


@necessite_modele
def test_chargement_complet() -> None:
    charge = prediction.charger()
    assert [v["nom"] for v in charge.variables] == list(prediction.VARIABLES_SAISIES)
    assert len(charge.version) == 64
    assert charge.version == prediction.empreinte_fichier(ROOT / "models" / "modele_final.json")
    assert charge.reference_shap["fichier_modele"] == charge.metadonnees["fichier_modele"]
    assert charge.importance_globale["variables"]


def test_echec_au_demarrage_journalise_puis_503(tmp_path: Path, etat_isole, caplog, monkeypatch) -> None:
    # fileConfig d'Alembic (tests de migration) désactive les journaux déjà créés.
    monkeypatch.setattr(prediction.logger, "disabled", False)
    prediction.initialiser(tmp_path, forcer=True)
    assert prediction.etat_modele() == "down"
    assert "vide ou absent" in caplog.text
    with pytest.raises(prediction.ModeleIndisponible) as erreur:
        prediction.obtenir_modele()
    assert "vide ou absent" in erreur.value.message


@necessite_modele
def test_demarrage_de_l_api_charge_le_modele(client) -> None:
    corps = client.get("/api/health").json()
    assert corps["modele"] == "up"
    assert prediction.obtenir_modele().metadonnees["nom_modele"] == "linear_regression"
