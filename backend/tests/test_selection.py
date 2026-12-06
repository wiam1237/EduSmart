"""Sélection des variables, sur un petit jeu synthétique où les variables utiles sont connues."""

import inspect
import json

import pytest

pytest.importorskip("sklearn")
pytest.importorskip("xgboost")
pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")

from src.machine_learning.registry import CANDIDATE_MODELS  # noqa: E402
from src.machine_learning.selection import (  # noqa: E402
    METHODES,
    NOM_SELECTION,
    VOTES_MINIMUM,
    comparer_avant_apres,
    executer_selection,
    groupes_de_colonnes,
    selectionner_variables,
    tableau_methodes,
)
from src.machine_learning.training import DonneesPreparees, construire_modeles  # noqa: E402

UTILES = {"a", "b", "c"}


# Méthodes à base de mélanges aléatoires : sur ce petit jeu, une variable de bruit (d, e)
# peut frôler le seuil de 0,01 point de RMSE. Leur résultat variable par variable n'est donc
# pas vérifié, seulement leur effet sur le vote majoritaire.
METHODES_PERMUTATION = {"permutation_lineaire", "permutation_xgboost"}


def _modeles_legers() -> dict:
    """Modèles réduits pour les tests, sur un seul fil d'exécution.

    XGBoost (``tree_method="hist"``) additionne ses histogrammes dans un ordre qui dépend
    du nombre de fils : avec ``n_jobs=-1``, le modèle ajusté, donc l'importance par
    permutation, changeait d'une machine à l'autre (d et e retenues sur une machine Linux
    à 2 processeurs). Les vrais modèles (``construire_modeles``) ne sont pas modifiés.
    """
    modeles = construire_modeles()
    modeles["random_forest_regressor"].set_params(n_estimators=20, n_jobs=1)
    modeles["xgboost_regressor"].set_params(n_estimators=60, n_jobs=1)
    return modeles


def _donnees(n_ent: int = 500, n_val: int = 100, graine: int = 0, bruit_val: bool = False) -> DonneesPreparees:
    """Cible = 5a - 3b + 2c ; d, e et gender (one-hot) n'y entrent pas."""
    rng = np.random.default_rng(graine)
    n = n_ent + n_val
    X = pd.DataFrame(rng.normal(size=(n, 5)), columns=["a", "b", "c", "d", "e"])
    genre = rng.choice(["Female", "Male", "Other"], n)
    for modalite in ("Female", "Male", "Other"):
        X[f"gender_{modalite}"] = (genre == modalite).astype(float)
    y = pd.Series(5 * X["a"] - 3 * X["b"] + 2 * X["c"] + 50, name="productivity_score")
    y_val = y.iloc[n_ent:].reset_index(drop=True)
    if bruit_val:
        y_val = pd.Series(rng.uniform(0, 100, n_val), name="productivity_score")
    return DonneesPreparees(
        X.iloc[:n_ent].reset_index(drop=True), y.iloc[:n_ent].reset_index(drop=True),
        X.iloc[n_ent:].reset_index(drop=True), y_val,
    )


@pytest.fixture(scope="module")
def selection():
    d = _donnees()
    return selectionner_variables(d.X_entrainement, d.y_entrainement, _modeles_legers())


def test_gender_regroupe_en_une_variable() -> None:
    groupes = groupes_de_colonnes(["a", "gender_Female", "gender_Male", "b"])
    assert groupes == {"a": ["a"], "gender": ["gender_Female", "gender_Male"], "b": ["b"]}


def test_variables_utiles_retrouvees(selection) -> None:
    assert set(selection["variables_retenues"]) == UTILES
    assert set(selection["variables_ecartees"]) == {"d", "e", "gender"}
    assert set(selection["colonnes_retenues"]) == UTILES
    json.dumps(selection)


def test_votes_des_methodes(selection) -> None:
    tableau = tableau_methodes(selection)
    for methode in METHODES:
        retenues = set(tableau.index[tableau[f"{methode}_retenue"]])
        assert {"a", "b"} <= retenues, methode  # les deux effets les plus forts sont vus partout
        if methode not in METHODES_PERMUTATION:
            assert retenues <= UTILES, methode  # méthodes sans mélange : aucune variable inutile
    # Sur 500 lignes, l'information mutuelle peut manquer le plus petit effet (c) : son seuil
    # de bruit est plus haut sur un petit échantillon. Le vote majoritaire le retient quand même.
    assert (tableau.loc[sorted(UTILES), "votes"] >= 5).all()
    # Une variable inutile ne reçoit au plus que les votes des méthodes par permutation :
    # jamais assez pour atteindre la majorité.
    bruit = tableau.drop(index=sorted(UTILES))
    assert (bruit["votes"] <= len(METHODES_PERMUTATION)).all()
    assert len(METHODES_PERMUTATION) < VOTES_MINIMUM
    assert not bruit["retenue"].any()
    assert selection["methodes"]["rfecv"]["nombre_colonnes_retenu"] == 3
    assert "au moins 4 des 6" in selection["regle"]


def test_la_selection_ne_recoit_pas_la_validation() -> None:
    parametres = set(inspect.signature(selectionner_variables).parameters)
    assert parametres == {"X_entrainement", "y_entrainement", "modeles", "random_state"}


def test_validation_sans_effet_sur_l_ajustement() -> None:
    # Cibles de validation remplacées par du bruit : la validation croisée (entraînement
    # seul) ne change pas, seule la mesure sur la validation se dégrade.
    propre = comparer_avant_apres(_donnees(), sorted(UTILES), _modeles_legers())[2]
    bruite = comparer_avant_apres(_donnees(bruit_val=True), sorted(UTILES), _modeles_legers())[2]
    for nom in CANDIDATE_MODELS:
        for moment in ("avant", "apres"):
            assert propre[moment][nom]["validation_croisee_moyenne"] == pytest.approx(
                bruite[moment][nom]["validation_croisee_moyenne"], rel=1e-12, abs=1e-12)
            assert bruite[moment][nom]["validation"]["r2"] < 0.5
    assert propre["verdicts"].keys() == set(CANDIDATE_MODELS)


def test_ecriture_du_rapport(tmp_path) -> None:
    d = _donnees()
    prepare = tmp_path / "processed"
    prepare.mkdir()
    d.X_entrainement.to_csv(prepare / "X_train.csv", index=False)
    d.y_entrainement.to_frame().to_csv(prepare / "y_train.csv", index=False)
    d.X_validation.to_csv(prepare / "X_validation.csv", index=False)
    d.y_validation.to_frame().to_csv(prepare / "y_validation.csv", index=False)

    resultat = executer_selection(prepare, tmp_path / "models", modeles=_modeles_legers())

    ecrit = json.loads((tmp_path / "models" / NOM_SELECTION).read_text(encoding="utf-8"))
    assert set(ecrit["variables_retenues"]) == UTILES
    assert ecrit["selection_confirmee"] is True
    assert ecrit["plan_etape_4"] and ecrit["comparaison"]["critere"]
    assert list(resultat.apres.tableau["parametres"]["variables"]) == ecrit["colonnes_retenues"]
    assert [p.name for p in (tmp_path / "models").iterdir()] == [NOM_SELECTION]  # aucun modèle sauvegardé
