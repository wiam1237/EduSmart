"""Indicateurs du tableau de bord. Ignorés si pandas n'est pas installé (image de l'API)."""

import json

import pytest

pd = pytest.importorskip("pandas")

from src.exploratory_analysis import DASHBOARD_INDICATORS  # noqa: E402
from src.exploratory_analysis.indicators import (  # noqa: E402
    SEUIL_PRODUCTIVITE_ELEVEE,
    SEUIL_PRODUCTIVITE_FAIBLE,
    calculer_indicateurs,
    facteurs_les_plus_associes,
    repartition_niveaux_concentration,
    repartition_niveaux_productivite,
    score_moyen_productivite,
)


def _jeu() -> "pd.DataFrame":
    return pd.DataFrame({
        "id": [0, 1, 2, 3, 4],
        "student_id": [1, 2, 3, 4, 5],
        "gender": ["Male", "Female", "Other", "Male", "Female"],
        "study_hours_per_day": [1.0, 2.0, 3.0, 4.0, 5.0],
        "sleep_hours": [8.0, 7.0, 6.0, 7.0, 8.0],
        "phone_usage_hours": [9.0, 7.0, 5.0, 3.0, 1.0],
        "focus_score": [30, 49, 50, 79, 80],
        "productivity_score": [20.0, 40.0, 50.0, 60.0, 80.0],
    })


def test_cles_identiques_au_contrat_et_resultat_serialisable() -> None:
    indicateurs = calculer_indicateurs(_jeu())
    assert tuple(indicateurs) == DASHBOARD_INDICATORS
    json.dumps(indicateurs)
    assert indicateurs["nombre_etudiants_analyses"] == 5
    assert indicateurs["score_moyen_productivite"] == 50.0
    assert indicateurs["moyenne_heures_etude"] == 3.0


def test_bornes_des_niveaux() -> None:
    assert (SEUIL_PRODUCTIVITE_FAIBLE, SEUIL_PRODUCTIVITE_ELEVEE) == (40.0, 60.0)
    productivite = repartition_niveaux_productivite(_jeu())
    assert [n["effectif"] for n in productivite["niveaux"]] == [1, 2, 2]  # 40 -> moyen, 60 -> élevé
    concentration = repartition_niveaux_concentration(_jeu())
    assert [n["effectif"] for n in concentration["niveaux"]] == [2, 2, 1]  # 50 -> moyen, 80 -> élevé
    assert sum(n["pourcentage"] for n in concentration["niveaux"]) == pytest.approx(100.0)


def test_facteurs_calcules_tries_et_signes() -> None:
    facteurs = facteurs_les_plus_associes(_jeu())
    variables = [f["variable"] for f in facteurs]
    assert "id" not in variables and "student_id" not in variables
    forces = [abs(f["correlation"]) for f in facteurs]
    assert forces == sorted(forces, reverse=True)
    assert {"study_hours_per_day", "phone_usage_hours", "focus_score"} <= set(variables)
    sens = {f["variable"]: f["sens"] for f in facteurs}
    assert sens["study_hours_per_day"] == "positif"
    assert sens["phone_usage_hours"] == "negatif"
    assert "sleep_hours" not in variables  # corrélation nulle, sous le seuil
    assert len(facteurs_les_plus_associes(_jeu(), nombre_max=1)) == 1


def test_donnees_absentes_signalees_sans_valeur_inventee() -> None:
    vide = _jeu().iloc[0:0]
    assert score_moyen_productivite(vide) is None
    assert all(n["pourcentage"] is None for n in repartition_niveaux_productivite(vide)["niveaux"])
    with pytest.raises(KeyError):
        score_moyen_productivite(_jeu().drop(columns="productivity_score"))


def test_le_dataframe_recu_n_est_pas_modifie() -> None:
    jeu = _jeu()
    copie = jeu.copy()
    calculer_indicateurs(jeu)
    pd.testing.assert_frame_equal(jeu, copie)
