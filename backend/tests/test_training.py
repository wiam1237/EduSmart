"""Entraînement et comparaison des modèles, sur un petit jeu synthétique."""

import json
import math

import pytest

pytest.importorskip("sklearn")
pytest.importorskip("xgboost")
pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")

from src.machine_learning.registry import CANDIDATE_MODELS, EVALUATION_METRICS  # noqa: E402
from src.machine_learning.training import (  # noqa: E402
    NOM_COMPARAISON,
    DonneesPreparees,
    charger_donnees_preparees,
    comparer_modeles,
    construire_modeles,
    entrainer_et_evaluer,
    tableau_resume,
)


def _donnees(n_ent: int = 160, n_val: int = 40, graine: int = 0, bruit_val: bool = False) -> DonneesPreparees:
    """Cible linéaire exacte de deux variables sur quatre, comme dans le jeu réel."""
    rng = np.random.default_rng(graine)
    colonnes = ["a", "b", "c", "d"]
    X = pd.DataFrame(rng.normal(size=(n_ent + n_val, 4)), columns=colonnes)
    y = pd.Series(3 * X["a"] - 2 * X["b"] + 50, name="productivity_score")
    X_val, y_val = X.iloc[n_ent:].reset_index(drop=True), y.iloc[n_ent:].reset_index(drop=True)
    if bruit_val:
        y_val = pd.Series(rng.uniform(0, 100, n_val), name="productivity_score")
    return DonneesPreparees(X.iloc[:n_ent].reset_index(drop=True), y.iloc[:n_ent].reset_index(drop=True), X_val, y_val)


def _modeles_legers() -> dict:
    """Les quatre modèles réels, avec moins d'arbres pour que les tests restent rapides."""
    modeles = construire_modeles()
    modeles["random_forest_regressor"].set_params(n_estimators=20)
    modeles["xgboost_regressor"].set_params(n_estimators=50)
    return modeles


def _sans_temps(tableau: dict) -> dict:
    """Copie du tableau sans les durées, qui varient d'une exécution à l'autre."""
    copie = json.loads(json.dumps(tableau))
    for r in copie["modeles"].values():
        r.pop("temps")
        r["validation_croisee"].pop("duree_totale_s")
    return copie


def _proches(a, b, tolerance: float = 1e-12) -> bool:
    """Égalité récursive, à une tolérance relative près pour les flottants.

    La forêt aléatoire additionne ses arbres dans des threads parallèles : l'ordre de la
    somme varie, et ses prédictions peuvent différer d'environ 1e-14 d'une exécution à l'autre.
    """
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_proches(a[k], b[k], tolerance) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_proches(x, y, tolerance) for x, y in zip(a, b))
    if isinstance(a, float):
        return math.isclose(a, b, rel_tol=tolerance, abs_tol=tolerance)
    return a == b


@pytest.fixture(scope="module")
def resultat():
    return entrainer_et_evaluer(_donnees(), _modeles_legers())


def test_les_quatre_modeles_du_registre() -> None:
    modeles = construire_modeles(random_state=7)
    assert tuple(modeles) == CANDIDATE_MODELS
    for nom, modele in modeles.items():
        if nom != "linear_regression":
            assert modele.get_params()["random_state"] == 7


def test_structure_du_tableau(resultat) -> None:
    tableau = resultat.tableau
    json.dumps(tableau)
    assert set(tableau["classement"]) == set(CANDIDATE_MODELS)
    for r in tableau["modeles"].values():
        assert len(r["validation_croisee"]["par_pli"]) == 5
        for section in ("moyenne", "ecart_type"):
            assert tuple(r["validation_croisee"][section]) == EVALUATION_METRICS
        assert tuple(r["validation"]) == EVALUATION_METRICS
        assert r["temps"]["entrainement_s"] >= 0 and r["temps"]["prediction_par_ligne_ms"] >= 0
    assert set(tableau_resume(tableau).index) == set(CANDIDATE_MODELS)


def test_regression_lineaire_retrouve_une_cible_lineaire(resultat) -> None:
    lineaire = resultat.tableau["modeles"]["linear_regression"]
    assert lineaire["validation"]["r2"] == pytest.approx(1.0, abs=1e-9)
    assert lineaire["validation_croisee"]["moyenne"]["rmse"] < 1e-9
    assert resultat.tableau["classement"][0] == "linear_regression"


def test_classement_par_rmse_de_validation_croisee(resultat) -> None:
    rmse = [resultat.tableau["modeles"][n]["validation_croisee"]["moyenne"]["rmse"]
            for n in resultat.tableau["classement"]]
    assert rmse == sorted(rmse)


def test_le_jeu_de_validation_ne_sert_pas_a_ajuster() -> None:
    # Même entraînement, cibles de validation remplacées par du bruit :
    # modèles, prédictions et validation croisée doivent rester identiques.
    propre = entrainer_et_evaluer(_donnees(), _modeles_legers())
    bruite = entrainer_et_evaluer(_donnees(bruit_val=True), _modeles_legers())
    for nom in CANDIDATE_MODELS:
        np.testing.assert_allclose(
            propre.predictions_validation[nom], bruite.predictions_validation[nom], rtol=1e-12, atol=1e-12
        )
        assert _proches(propre.tableau["modeles"][nom]["validation_croisee"]["par_pli"],
                        bruite.tableau["modeles"][nom]["validation_croisee"]["par_pli"])
        # Seule la mesure sur la validation change : elle reflète bien les cibles bruitées.
        assert bruite.tableau["modeles"][nom]["validation"]["r2"] < 0.5
    assert propre.tableau["classement"] == bruite.tableau["classement"]


def test_resultats_reproductibles() -> None:
    a = entrainer_et_evaluer(_donnees(), _modeles_legers())
    b = entrainer_et_evaluer(_donnees(), _modeles_legers())
    assert _proches(_sans_temps(a.tableau), _sans_temps(b.tableau))
    np.testing.assert_array_equal(  # modèles déterministes : égalité exacte
        a.predictions_validation["xgboost_regressor"], b.predictions_validation["xgboost_regressor"]
    )


def test_lecture_des_fichiers_et_ecriture_du_json(tmp_path) -> None:
    donnees = _donnees()
    prepare = tmp_path / "processed"
    prepare.mkdir()
    donnees.X_entrainement.to_csv(prepare / "X_train.csv", index=False)
    donnees.y_entrainement.to_frame().to_csv(prepare / "y_train.csv", index=False)
    donnees.X_validation.to_csv(prepare / "X_validation.csv", index=False)
    donnees.y_validation.to_frame().to_csv(prepare / "y_validation.csv", index=False)

    comparer_modeles(prepare, tmp_path / "models", modeles=_modeles_legers())

    ecrit = json.loads((tmp_path / "models" / NOM_COMPARAISON).read_text(encoding="utf-8"))
    assert ecrit["classement"][0] == "linear_regression"
    assert list((tmp_path / "models").iterdir()) == [tmp_path / "models" / NOM_COMPARAISON]  # aucun modèle sauvegardé


def test_fichiers_absents_ou_colonnes_interdites(tmp_path) -> None:
    with pytest.raises(FileNotFoundError, match="pipeline"):
        charger_donnees_preparees(tmp_path)
    donnees = _donnees()
    donnees.X_entrainement.assign(final_grade=1.0).to_csv(tmp_path / "X_train.csv", index=False)
    donnees.X_validation.assign(final_grade=1.0).to_csv(tmp_path / "X_validation.csv", index=False)
    donnees.y_entrainement.to_frame().to_csv(tmp_path / "y_train.csv", index=False)
    donnees.y_validation.to_frame().to_csv(tmp_path / "y_validation.csv", index=False)
    with pytest.raises(ValueError, match="interdites"):
        charger_donnees_preparees(tmp_path)
