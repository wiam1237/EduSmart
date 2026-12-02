"""Optimisation des hyperparamètres, sur un petit jeu synthétique et des grilles réduites."""

import inspect
import json

import pytest

pytest.importorskip("sklearn")
pytest.importorskip("xgboost")
pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")

from sklearn.ensemble import RandomForestRegressor  # noqa: E402
from sklearn.linear_model import Lasso, LinearRegression, Ridge  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402
from sklearn.tree import DecisionTreeRegressor  # noqa: E402
from xgboost import XGBRegressor  # noqa: E402

from src.machine_learning.registry import CANDIDATE_MODELS  # noqa: E402
from src.machine_learning.training import construire_modeles  # noqa: E402
from src.machine_learning.tuning import (  # noqa: E402
    NOM_OPTIMISATION,
    Recherche,
    _valeur_json,
    choisir_meilleur,
    construire_recherches,
    executer_optimisation,
    optimiser_tous,
)


def _recherches_legeres() -> dict:
    return {
        "linear_regression": Recherche(
            Pipeline([("modele", LinearRegression())]),
            [{"modele": [LinearRegression()], "modele__fit_intercept": [True, False]},
             {"modele": [Ridge(), Lasso(max_iter=10_000)], "modele__alpha": [1e-3, 1.0]}],
            "grille",
        ),
        "decision_tree_regressor": Recherche(
            DecisionTreeRegressor(random_state=0), {"max_depth": [2, 4, None], "min_samples_leaf": [1, 5]}, "grille"
        ),
        "random_forest_regressor": Recherche(
            RandomForestRegressor(n_estimators=15, random_state=0, n_jobs=1),
            {"max_depth": [3, None], "min_samples_leaf": [1, 5], "max_features": [1.0, 0.5]},
            "aleatoire", n_iter=4,
        ),
        "xgboost_regressor": Recherche(
            XGBRegressor(n_jobs=1, random_state=0),
            {"n_estimators": [30, 80], "max_depth": [1, 3], "learning_rate": [0.1, 0.3]},
            "aleatoire", n_iter=4,
        ),
    }


def _modeles_de_base() -> dict:
    modeles = construire_modeles()
    modeles["random_forest_regressor"].set_params(n_estimators=15)
    modeles["xgboost_regressor"].set_params(n_estimators=40)
    return modeles


def _jeu(n: int = 300, graine: int = 0, bruit: bool = False) -> tuple:
    rng = np.random.default_rng(graine)
    X = pd.DataFrame(rng.normal(size=(n, 3)), columns=["a", "b", "c"])
    y = pd.Series(4 * X["a"] - 2 * X["b"] + X["c"] + 50, name="productivity_score")
    if bruit:
        y = pd.Series(rng.uniform(0, 100, n), name="productivity_score")
    return X, y


@pytest.fixture(scope="module")
def optimisation():
    X, y = _jeu()
    return optimiser_tous(X, y, _recherches_legeres(), _modeles_de_base())


def _dans_la_grille(parametres: dict, grille) -> bool:
    grilles = grille if isinstance(grille, list) else [grille]
    return any(
        parametres.keys() == g.keys()
        and all(_valeur_json(parametres[k]) in [_valeur_json(v) for v in g[k]] for k in g)
        for g in grilles
    )


def test_meilleurs_parametres_dans_la_grille(optimisation) -> None:
    resultats, meilleurs = optimisation
    recherches = _recherches_legeres()
    for nom in CANDIDATE_MODELS:
        assert _dans_la_grille(resultats[nom]["meilleurs_parametres"], recherches[nom].grille), nom
        assert resultats[nom]["combinaisons_testees"] <= resultats[nom]["combinaisons_possibles"]
    json.dumps(resultats)


def test_grilles_du_projet_valides() -> None:
    recherches = construire_recherches()
    assert tuple(recherches) == CANDIDATE_MODELS
    assert recherches["xgboost_regressor"].n_iter and recherches["random_forest_regressor"].n_iter
    for recherche in recherches.values():
        assert recherche.methode in ("grille", "aleatoire") and recherche.justification


def test_la_recherche_ne_recoit_que_l_entrainement() -> None:
    parametres = set(inspect.signature(optimiser_tous).parameters)
    assert parametres == {"X_entrainement", "y_entrainement", "recherches", "modeles_de_base", "random_state"}


def test_validation_sans_effet_sur_la_recherche(tmp_path) -> None:
    # Deux exécutions complètes ne différant que par les cibles de validation :
    # mêmes réglages, mêmes scores de validation croisée, même choix.
    rapports = []
    for bruit in (False, True):
        dossier = tmp_path / ("bruit" if bruit else "propre")
        _ecrire_jeux(dossier, bruit_validation=bruit)
        rapports.append(executer_optimisation(
            dossier / "processed", dossier / "models", recherches=_recherches_legeres(),
            modeles_de_base=_modeles_de_base(),
        ).rapport)
    propre, bruite = rapports
    for nom in CANDIDATE_MODELS:
        assert propre["modeles"][nom]["meilleurs_parametres"] == bruite["modeles"][nom]["meilleurs_parametres"]
        assert propre["modeles"][nom]["apres_optimisation"] == pytest.approx(
            bruite["modeles"][nom]["apres_optimisation"], rel=1e-12, abs=1e-12)
        assert bruite["modeles"][nom]["validation"]["r2"] < 0.5
    assert propre["choix"] == bruite["choix"]


def _ecrire_jeux(dossier, bruit_validation: bool = False) -> None:
    X, y = _jeu()
    X_val, y_val = _jeu(n=80, graine=1, bruit=bruit_validation)
    prepare, modeles = dossier / "processed", dossier / "models"
    prepare.mkdir(parents=True)
    modeles.mkdir(parents=True)
    X.assign(bruit=0.0).to_csv(prepare / "X_train.csv", index=False)  # colonne non retenue
    y.to_frame().to_csv(prepare / "y_train.csv", index=False)
    X_val.assign(bruit=0.0).to_csv(prepare / "X_validation.csv", index=False)
    y_val.to_frame().to_csv(prepare / "y_validation.csv", index=False)
    (modeles / "selection_variables.json").write_text(
        json.dumps({"selection_confirmee": True, "colonnes_retenues": ["a", "b", "c"]}), encoding="utf-8")


def test_ecriture_du_rapport_et_aucun_modele_sauvegarde(tmp_path) -> None:
    _ecrire_jeux(tmp_path)
    resultat = executer_optimisation(
        tmp_path / "processed", tmp_path / "models",
        recherches=_recherches_legeres(), modeles_de_base=_modeles_de_base(),
    )
    ecrit = json.loads((tmp_path / "models" / NOM_OPTIMISATION).read_text(encoding="utf-8"))
    assert ecrit["parametres"]["variables"] == ["a", "b", "c"]
    assert ecrit["choix"]["modele_choisi"] == "linear_regression"  # cible linéaire exacte
    assert sorted(p.name for p in (tmp_path / "models").iterdir()) == [NOM_OPTIMISATION, "selection_variables.json"]
    assert set(resultat.predictions_validation) == set(CANDIDATE_MODELS)


def test_selection_non_confirmee_refusee(tmp_path) -> None:
    _ecrire_jeux(tmp_path)
    (tmp_path / "models" / "selection_variables.json").write_text(
        json.dumps({"selection_confirmee": False, "colonnes_retenues": ["a"]}), encoding="utf-8")
    with pytest.raises(ValueError, match="pas confirmée"):
        executer_optimisation(tmp_path / "processed", tmp_path / "models", recherches=_recherches_legeres())


def _resultat(rmse: float, ecart: float, temps: float) -> dict:
    return {"apres_optimisation": {"rmse_cv_moyenne": rmse, "rmse_cv_ecart_type": ecart},
            "temps_entrainement_meilleur_s": temps}


def test_regle_de_choix_prefere_le_plus_simple_a_performance_quasi_egale() -> None:
    # XGBoost a la plus faible RMSE, mais l'arbre est à moins d'un écart-type : l'arbre est choisi.
    resultats = {
        "linear_regression": _resultat(5.0, 0.1, 0.01),
        "decision_tree_regressor": _resultat(1.04, 0.05, 0.2),
        "random_forest_regressor": _resultat(1.02, 0.05, 5.0),
        "xgboost_regressor": _resultat(1.0, 0.05, 3.0),
    }
    choix = choisir_meilleur(resultats)
    assert choix["meilleure_rmse_cv"] == "xgboost_regressor"
    assert set(choix["quasi_egaux"]) == {"decision_tree_regressor", "random_forest_regressor", "xgboost_regressor"}
    assert choix["modele_choisi"] == "decision_tree_regressor"
    # Écart net : le meilleur score l'emporte.
    resultats["decision_tree_regressor"] = _resultat(2.0, 0.05, 0.2)
    resultats["random_forest_regressor"] = _resultat(2.0, 0.05, 5.0)
    assert choisir_meilleur(resultats)["modele_choisi"] == "xgboost_regressor"
