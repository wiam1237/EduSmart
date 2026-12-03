"""Tableau de bord : indicateurs Kaggle, importance SHAP globale, statistiques personnelles."""

import json
import shutil
from datetime import datetime, timedelta, timezone

import pytest
from conftest import ROOT, necessite_donnees, necessite_modele

from app.models.prediction import Prediction
from app.services import indicateurs as service
from src.exploratory_analysis import DASHBOARD_INDICATORS

SAISIE = {
    "study_hours_per_day": 5.5,
    "focus_score": 70,
    "sleep_hours": 7,
    "phone_usage_hours": 4,
    "stress_level": 5,
    "attendance_percentage": 85,
}


@pytest.fixture
def etudiant(creer_compte, entetes):
    creer_compte("etudiant@edusmart.fr")
    return entetes("etudiant@edusmart.fr")


def test_routes_du_tableau_de_bord_sans_jeton_401(client) -> None:
    for chemin in ("/api/dashboard/indicators", "/api/dashboard/shap-global", "/api/dashboard/me"):
        assert client.get(chemin).status_code == 401


# --- Indicateurs du jeu Kaggle -------------------------------------------------------------


@necessite_donnees
def test_indicateurs_kaggle(client, etudiant) -> None:
    reponse = client.get("/api/dashboard/indicators", headers=etudiant)
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["source"]["type"] == "jeu_kaggle"
    assert corps["source"]["lignes"] == 12800
    assert "ne décrivent ni les utilisateurs" in corps["avertissement"]

    indicateurs = corps["indicateurs"]
    assert tuple(indicateurs) == DASHBOARD_INDICATORS
    assert indicateurs["nombre_etudiants_analyses"] == 12800
    # Unités d'origine (le jeu préparé est normalisé : sa moyenne serait proche de 0).
    assert 0 < indicateurs["moyenne_heures_etude"] < 24
    assert 0 < indicateurs["moyenne_heures_sommeil"] < 24
    assert 0 <= indicateurs["score_moyen_productivite"] <= 100
    for cle in ("repartition_niveaux_productivite", "repartition_niveaux_concentration"):
        repartition = indicateurs[cle]
        assert sum(n["effectif"] for n in repartition["niveaux"]) == 12800
        assert repartition["valeurs_manquantes"] == 0
    assert indicateurs["repartition_niveaux_productivite"]["seuils"] == {
        "faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0}
    variables = [f["variable"] for f in indicateurs["facteurs_les_plus_associes"]]
    assert variables and "study_hours_per_day" in variables


@necessite_donnees
@pytest.mark.skipif(not (ROOT / "data" / "raw" / "train.csv").is_file(), reason="data/raw absent")
def test_denormalisation_redonne_les_valeurs_de_train_csv() -> None:
    """Le jeu préparé ramené aux unités d'origine est exactement la partie entraînement de train.csv."""
    import pandas as pd

    from src.data_processing.pipeline import COLONNES_NUMERIQUES, preparer
    from src.exploratory_analysis.indicators import calculer_indicateurs

    df, _ = service.charger_jeu_prepare()
    brut = ROOT / "data" / "raw"
    jeux = preparer(pd.read_csv(brut / "train.csv"), pd.read_csv(brut / "test.csv"),
                    pd.read_csv(brut / "sample_submission.csv"), normaliser=False)
    attendu = jeux.X_entrainement_brut[list(COLONNES_NUMERIQUES)].reset_index(drop=True)
    assert (df[list(COLONNES_NUMERIQUES)].to_numpy() == attendu.to_numpy()).all()
    reference = pd.concat([attendu, jeux.y_entrainement.reset_index(drop=True)], axis=1)
    assert service.calculer()["indicateurs"] == calculer_indicateurs(reference)


def test_data_processed_absent_message_clair(tmp_path, monkeypatch) -> None:
    (tmp_path / "src").mkdir()
    monkeypatch.setattr("sys.path", list(__import__("sys").path))
    with pytest.raises(service.IndicateursIndisponibles) as erreur:
        service.charger_jeu_prepare(tmp_path)
    assert erreur.value.status_code == 503
    assert "python -m src.data_processing.pipeline" in erreur.value.message
    assert "X_train.csv" in erreur.value.message


@necessite_donnees
def test_preprocesseur_absent_message_clair(tmp_path, monkeypatch) -> None:
    shutil.copytree(ROOT / "data" / "processed", tmp_path / "data" / "processed")
    monkeypatch.setattr("sys.path", list(__import__("sys").path))
    with pytest.raises(service.IndicateursIndisponibles, match="preprocesseur.joblib"):
        service.charger_jeu_prepare(tmp_path)


def test_indicateurs_indisponibles_503(client, etudiant, monkeypatch) -> None:
    monkeypatch.setattr(service, "_indicateurs", None)
    monkeypatch.setattr(service, "_erreur", "Jeu Kaggle préparé absent. Lancer : python -m src.data_processing.pipeline.")
    reponse = client.get("/api/dashboard/indicators", headers=etudiant)
    assert reponse.status_code == 503
    assert "src.data_processing.pipeline" in reponse.json()["detail"]


def test_echec_au_demarrage_journalise(tmp_path, monkeypatch, caplog) -> None:
    monkeypatch.setattr(service, "_indicateurs", None)
    monkeypatch.setattr(service, "_erreur", None)
    monkeypatch.setattr(service.logger, "disabled", False)
    monkeypatch.setattr("sys.path", list(__import__("sys").path))
    (tmp_path / "src").mkdir()
    service.initialiser(tmp_path)
    assert "data/processed" in caplog.text.replace("\\", "/") or "X_train.csv" in caplog.text
    with pytest.raises(service.IndicateursIndisponibles):
        service.indicateurs_kaggle()


# --- Importance SHAP globale ---------------------------------------------------------------------


@necessite_modele
def test_shap_global(client, etudiant) -> None:
    reponse = client.get("/api/dashboard/shap-global", headers=etudiant)
    assert reponse.status_code == 200
    corps = reponse.json()
    fichier = json.loads((ROOT / "models" / "shap_importance_globale.json").read_text(encoding="utf-8"))

    assert corps["source"] == {"type": "jeu_kaggle", "description": corps["source"]["description"], "lignes": 3200}
    assert corps["variables"] == fichier["variables"]
    assert corps["valeur_de_base"] == fichier["valeur_de_base"]
    assert [v["rang"] for v in corps["variables"]] == list(range(1, len(corps["variables"]) + 1))
    importances = [v["importance_moyenne_abs"] for v in corps["variables"]]
    assert importances == sorted(importances, reverse=True)
    assert abs(sum(v["part_pourcent"] for v in corps["variables"]) - 100) < 1e-6
    assert corps["avertissement"]


# --- Statistiques personnelles ----------------------------------------------------------------------


def test_statistiques_personnelles_sans_prediction(client, etudiant) -> None:
    corps = client.get("/api/dashboard/me", headers=etudiant).json()
    assert corps["source"]["type"] == "historique_personnel"
    assert corps["nombre_predictions"] == 0
    assert corps["dernier_score"] is None and corps["dernier_niveau"] is None
    assert corps["variation_depuis_precedente"] is None and corps["score_moyen"] is None
    assert corps["evolution"] == []


@necessite_modele
def test_statistiques_personnelles(client, creer_compte, entetes, session_factory) -> None:
    creer_compte("alice@edusmart.fr")
    creer_compte("bruno@edusmart.fr")
    alice, bruno = entetes("alice@edusmart.fr"), entetes("bruno@edusmart.fr")
    scores = []
    for heures in (2, 8, 5):
        corps = client.post("/api/predictions", json={**SAISIE, "study_hours_per_day": heures}, headers=alice).json()
        scores.append((corps["id"], corps["score"]))
    client.post("/api/predictions", json={**SAISIE, "study_hours_per_day": 10}, headers=bruno)
    # Dates distinctes et croissantes, pour un ordre sans ambiguïté.
    base = datetime(2026, 12, 1, tzinfo=timezone.utc)
    with session_factory() as session:
        for rang, (identifiant, _) in enumerate(scores):
            session.get(Prediction, identifiant).cree_le = base + timedelta(days=rang)
        session.commit()

    corps = client.get("/api/dashboard/me", headers=alice).json()
    valeurs = [s for _, s in scores]
    assert corps["nombre_predictions"] == 3  # la prédiction de Bruno n'est pas comptée
    assert [p["id"] for p in corps["evolution"]] == [i for i, _ in scores]
    assert [p["score"] for p in corps["evolution"]] == valeurs
    assert corps["dernier_score"] == valeurs[-1]
    assert corps["dernier_niveau"]["code"] in {"faible", "moyen", "eleve"}
    assert corps["variation_depuis_precedente"] == round(valeurs[-1] - valeurs[-2], 2)
    assert corps["score_moyen"] == round(sum(valeurs) / 3, 2)
    assert (corps["meilleur_score"], corps["score_le_plus_bas"]) == (max(valeurs), min(valeurs))
    assert client.get("/api/dashboard/me", headers=bruno).json()["nombre_predictions"] == 1


@necessite_modele
def test_evolution_limitee_aux_dernieres_predictions(client, etudiant, monkeypatch) -> None:
    monkeypatch.setattr(service, "POINTS_EVOLUTION_MAX", 2)
    ids = [client.post("/api/predictions", json=SAISIE, headers=etudiant).json()["id"] for _ in range(3)]
    corps = client.get("/api/dashboard/me", headers=etudiant).json()
    assert corps["nombre_predictions"] == 3
    assert [p["id"] for p in corps["evolution"]] == ids[1:]
