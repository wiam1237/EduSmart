"""Optimisation des hyperparamètres des quatre modèles candidats.

Point d'entrée : ``python -m src.machine_learning.tuning`` depuis la racine du dépôt, après
le pipeline (``python -m src.data_processing.pipeline``) et la sélection des variables
(``python -m src.machine_learning.selection``).

Protocole
---------
- Variables : les variables retenues dans ``models/selection_variables.json``.
- Recherche : validation croisée à 5 plis **sur le jeu d'entraînement seul**, plis mélangés
  avec ``random_state`` = 42, identiques pour tous les modèles ; score = RMSE.
  ``GridSearchCV`` pour la famille linéaire et l'arbre (grilles petites, explorées en entier),
  ``RandomizedSearchCV`` pour la forêt et XGBoost (tirage d'un nombre fixe de combinaisons
  dans des listes de valeurs, pour tenir le budget de temps).
- Score « avant » : RMSE de validation croisée des modèles de base (``construire_modeles``),
  sur les mêmes plis et les mêmes variables.
- Le meilleur réglage de chaque modèle est réajusté sur tout l'entraînement, puis évalué
  **une seule fois** sur le jeu de validation, qui n'a servi à rien d'autre.
- Choix du meilleur modèle : voir ``REGLE_CHOIX``. Il repose sur la validation croisée,
  jamais sur le jeu de validation.

Aucun modèle n'est sauvegardé ici : la sauvegarde du modèle final est l'étape 4.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin, clone
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Lasso, LinearRegression, Ridge
from sklearn.model_selection import GridSearchCV, KFold, RandomizedSearchCV, cross_validate
from sklearn.pipeline import Pipeline
from sklearn.tree import DecisionTreeRegressor
from xgboost import XGBRegressor

from src.evaluation.metrics import calculer_metriques
from src.machine_learning.registry import CANDIDATE_MODELS
from src.machine_learning.selection import NOM_SELECTION
from src.machine_learning.training import (
    N_PLIS,
    RANDOM_STATE,
    DonneesPreparees,
    charger_donnees_preparees,
    construire_modeles,
)
from src.paths import project_root

NOM_OPTIMISATION = "optimisation_hyperparametres.json"
SCORING = "neg_root_mean_squared_error"

# Du plus simple au plus complexe : sert à départager des performances quasi égales.
ORDRE_DE_SIMPLICITE = (
    "linear_regression",
    "decision_tree_regressor",
    "random_forest_regressor",
    "xgboost_regressor",
)
REGLE_CHOIX = (
    "Le meilleur modèle a la plus faible RMSE moyenne de validation croisée. Les modèles dont la "
    "RMSE ne dépasse pas cette meilleure valeur de plus d'un écart-type (entre plis) sont jugés "
    "quasi égaux ; parmi eux, on choisit le plus simple (régression linéaire, puis arbre, forêt, "
    "XGBoost), puis le plus rapide à entraîner. Le jeu de validation n'intervient pas dans ce choix."
)


@dataclass(frozen=True)
class Recherche:
    """Définition d'une recherche : modèle de départ, grille et méthode."""

    estimateur: BaseEstimator
    grille: dict[str, list[Any]] | list[dict[str, list[Any]]]
    methode: str  # "grille" ou "aleatoire"
    n_iter: int | None = None
    justification: str = ""


def construire_recherches(random_state: int = RANDOM_STATE) -> dict[str, Recherche]:
    """Les grilles testées pour chaque modèle.

    Budget visé : moins de 10 minutes sur 8 cœurs pour 12 800 lignes. Une première version
    (forêt 20 combinaisons, XGBoost 25) prenait 622 s, dont 305 s pour la forêt.
    """
    lineaire = Pipeline([("modele", LinearRegression())])
    return {
        "linear_regression": Recherche(
            estimateur=lineaire,
            grille=[
                {"modele": [LinearRegression()], "modele__fit_intercept": [True, False]},
                {"modele": [Ridge()], "modele__alpha": [1e-4, 1e-3, 1e-2, 0.1, 1.0, 10.0],
                 "modele__fit_intercept": [True, False]},
                {"modele": [Lasso(max_iter=50_000, random_state=random_state)],
                 "modele__alpha": [1e-4, 1e-3, 1e-2, 0.1, 1.0], "modele__fit_intercept": [True, False]},
            ],
            methode="grille",
            justification=(
                "Moindres carrés, Ridge et Lasso, avec et sans constante. Les alphas couvrent de "
                "1e-4 (presque aucune régularisation) à 10."
            ),
        ),
        "decision_tree_regressor": Recherche(
            estimateur=DecisionTreeRegressor(random_state=random_state),
            grille={
                "max_depth": [4, 6, 8, 10, 12, 15, 20, None],
                "min_samples_split": [2, 10, 20],
                "min_samples_leaf": [1, 5, 10, 20],
            },
            methode="grille",
            justification="Profondeur et tailles minimales de nœud et de feuille : le compromis sur-apprentissage / finesse.",
        ),
        "random_forest_regressor": Recherche(
            estimateur=RandomForestRegressor(random_state=random_state, n_jobs=1),
            grille={
                "n_estimators": [150, 300],
                "max_depth": [10, 20, None],
                "min_samples_leaf": [1, 3, 5],
                "max_features": [1.0, 0.66, 0.33],
            },
            methode="aleatoire",
            n_iter=12,
            justification=(
                "12 combinaisons tirées parmi 54 (la forêt est la recherche la plus longue). "
                "max_features en proportion des 6 variables (6, 4 ou 2 variables candidates par découpage)."
            ),
        ),
        "xgboost_regressor": Recherche(
            estimateur=XGBRegressor(tree_method="hist", n_jobs=1, random_state=random_state),
            grille={
                "n_estimators": [300, 600, 1000, 1500],
                "max_depth": [1, 2, 3, 4, 6],
                "learning_rate": [0.03, 0.05, 0.1, 0.2],
                "subsample": [0.7, 0.85, 1.0],
                "colsample_bytree": [0.7, 0.85, 1.0],
            },
            methode="aleatoire",
            n_iter=20,
            justification=(
                "20 combinaisons tirées parmi 720. max_depth descend à 1 : la cible est une somme de "
                "termes à une variable, sans interaction, que des arbres très peu profonds représentent bien."
            ),
        ),
    }


# --- Sérialisation ------------------------------------------------------------------


def _valeur_json(valeur: Any) -> Any:
    """Convertit un hyperparamètre en valeur JSON (un estimateur devient son nom de classe)."""
    if isinstance(valeur, BaseEstimator):
        return type(valeur).__name__
    if isinstance(valeur, np.generic):
        return valeur.item()
    if valeur is None or isinstance(valeur, (bool, int, float, str)):
        return valeur
    return str(valeur)


def _grille_json(grille: dict | list[dict]) -> list[dict[str, list[Any]]]:
    grilles = grille if isinstance(grille, list) else [grille]
    return [{k: [_valeur_json(v) for v in valeurs] for k, valeurs in g.items()} for g in grilles]


def _nombre_de_combinaisons(grille: dict | list[dict]) -> int:
    grilles = grille if isinstance(grille, list) else [grille]
    return int(sum(np.prod([len(v) for v in g.values()]) for g in grilles))


def _resultats_cv(recherche: GridSearchCV | RandomizedSearchCV) -> list[dict[str, Any]]:
    """Une ligne par combinaison testée : paramètres, RMSE de validation croisée et d'ajustement."""
    cv = recherche.cv_results_
    lignes = []
    for i, params in enumerate(cv["params"]):
        lignes.append({
            "parametres": {k: _valeur_json(v) for k, v in params.items()},
            "rmse_cv_moyenne": float(-cv["mean_test_score"][i]),
            "rmse_cv_ecart_type": float(cv["std_test_score"][i]),
            "rmse_ajustement_moyenne": float(-cv["mean_train_score"][i]),
            "duree_ajustement_s": float(cv["mean_fit_time"][i]),
        })
    return sorted(lignes, key=lambda l: l["rmse_cv_moyenne"])


# --- Recherche -----------------------------------------------------------------------


def _plis(random_state: int) -> KFold:
    return KFold(N_PLIS, shuffle=True, random_state=random_state)


def score_de_base(
    modele: RegressorMixin, X: pd.DataFrame, y: pd.Series, random_state: int = RANDOM_STATE
) -> dict[str, float]:
    """RMSE de validation croisée d'un modèle non optimisé, sur les plis de la recherche."""
    scores = cross_validate(modele, X, y, cv=_plis(random_state), scoring=SCORING)
    rmse = -scores["test_score"]
    return {"rmse_cv_moyenne": float(rmse.mean()), "rmse_cv_ecart_type": float(rmse.std())}


def optimiser_modele(
    recherche: Recherche, X: pd.DataFrame, y: pd.Series, random_state: int = RANDOM_STATE
) -> GridSearchCV | RandomizedSearchCV:
    """Lance la recherche sur l'entraînement et réajuste le meilleur réglage sur tout l'entraînement."""
    options = dict(scoring=SCORING, cv=_plis(random_state), n_jobs=-1, refit=True, return_train_score=True)
    if recherche.methode == "grille":
        cherche = GridSearchCV(clone(recherche.estimateur), recherche.grille, **options)
    else:
        cherche = RandomizedSearchCV(
            clone(recherche.estimateur), recherche.grille, n_iter=recherche.n_iter,
            random_state=random_state, **options,
        )
    return cherche.fit(X, y)


def optimiser_tous(
    X_entrainement: pd.DataFrame,
    y_entrainement: pd.Series,
    recherches: dict[str, Recherche] | None = None,
    modeles_de_base: dict[str, RegressorMixin] | None = None,
    random_state: int = RANDOM_STATE,
) -> tuple[dict[str, Any], dict[str, BaseEstimator]]:
    """Score de base puis recherche pour chaque modèle. Ne reçoit que l'entraînement.

    Renvoie les résultats sérialisables et les meilleurs estimateurs réajustés sur l'entraînement.
    """
    recherches = recherches if recherches is not None else construire_recherches(random_state)
    modeles_de_base = modeles_de_base if modeles_de_base is not None else construire_modeles(random_state)
    resultats: dict[str, Any] = {}
    meilleurs: dict[str, BaseEstimator] = {}
    for nom in CANDIDATE_MODELS:
        recherche = recherches[nom]
        avant = score_de_base(modeles_de_base[nom], X_entrainement, y_entrainement, random_state)
        debut = time.perf_counter()
        cherche = optimiser_modele(recherche, X_entrainement, y_entrainement, random_state)
        duree = time.perf_counter() - debut
        meilleur_indice = cherche.best_index_
        apres = {
            "rmse_cv_moyenne": float(-cherche.cv_results_["mean_test_score"][meilleur_indice]),
            "rmse_cv_ecart_type": float(cherche.cv_results_["std_test_score"][meilleur_indice]),
        }
        meilleurs[nom] = cherche.best_estimator_
        resultats[nom] = {
            "methode": "GridSearchCV" if recherche.methode == "grille" else "RandomizedSearchCV",
            "justification": recherche.justification,
            "grille": _grille_json(recherche.grille),
            "combinaisons_possibles": _nombre_de_combinaisons(recherche.grille),
            "combinaisons_testees": len(cherche.cv_results_["params"]),
            "meilleurs_parametres": {k: _valeur_json(v) for k, v in cherche.best_params_.items()},
            "avant_optimisation": avant,
            "apres_optimisation": apres,
            "gain_relatif_rmse_cv": (apres["rmse_cv_moyenne"] - avant["rmse_cv_moyenne"]) / avant["rmse_cv_moyenne"],
            "temps_entrainement_meilleur_s": float(cherche.cv_results_["mean_fit_time"][meilleur_indice]),
            "duree_recherche_s": duree,
            "resultats_cv": _resultats_cv(cherche),
        }
    return resultats, meilleurs


def choisir_meilleur(resultats: dict[str, Any]) -> dict[str, Any]:
    """Applique ``REGLE_CHOIX`` aux scores de validation croisée après optimisation."""
    scores = {n: r["apres_optimisation"] for n, r in resultats.items()}
    meilleur_score = min(scores, key=lambda n: scores[n]["rmse_cv_moyenne"])
    limite = scores[meilleur_score]["rmse_cv_moyenne"] + scores[meilleur_score]["rmse_cv_ecart_type"]
    quasi_egaux = [n for n in scores if scores[n]["rmse_cv_moyenne"] <= limite]
    choisi = min(
        quasi_egaux,
        key=lambda n: (ORDRE_DE_SIMPLICITE.index(n), resultats[n]["temps_entrainement_meilleur_s"]),
    )
    return {
        "regle": REGLE_CHOIX,
        "meilleure_rmse_cv": meilleur_score,
        "limite_quasi_egalite": limite,
        "quasi_egaux": quasi_egaux,
        "modele_choisi": choisi,
        "classement_rmse_cv": sorted(scores, key=lambda n: scores[n]["rmse_cv_moyenne"]),
    }


def evaluer_sur_validation(
    meilleurs: dict[str, BaseEstimator], X_validation: pd.DataFrame, y_validation: pd.Series
) -> dict[str, dict[str, Any]]:
    """Évaluation unique des réglages retenus sur le jeu de validation."""
    evaluation = {}
    for nom, modele in meilleurs.items():
        debut = time.perf_counter()
        prediction = modele.predict(X_validation)
        duree = time.perf_counter() - debut
        evaluation[nom] = {
            **calculer_metriques(y_validation, prediction),
            "prediction_par_ligne_ms": duree / len(X_validation) * 1000,
        }
    return evaluation


# --- Exécution complète ----------------------------------------------------------------


def charger_variables_retenues(dossier_modeles: Path | None = None) -> list[str]:
    """Colonnes retenues par la sélection (models/selection_variables.json)."""
    chemin = (dossier_modeles or project_root() / "models") / NOM_SELECTION
    if not chemin.is_file():
        raise FileNotFoundError(
            f"{chemin} absent. Lancer d'abord : python -m src.machine_learning.selection"
        )
    selection = json.loads(chemin.read_text(encoding="utf-8"))
    if not selection.get("selection_confirmee"):
        raise ValueError("La sélection des variables n'est pas confirmée : optimisation non lancée.")
    return list(selection["colonnes_retenues"])


@dataclass
class ResultatOptimisation:
    """Rapport écrit dans optimisation_hyperparametres.json, meilleurs modèles et prédictions de validation."""

    rapport: dict[str, Any]
    meilleurs: dict[str, BaseEstimator]
    predictions_validation: dict[str, np.ndarray]


def executer_optimisation(
    dossier_prepare: Path | None = None,
    dossier_modeles: Path | None = None,
    random_state: int = RANDOM_STATE,
    recherches: dict[str, Recherche] | None = None,
    modeles_de_base: dict[str, RegressorMixin] | None = None,
) -> ResultatOptimisation:
    """Optimise sur l'entraînement, choisit le modèle, évalue une fois sur la validation, écrit le JSON."""
    dossier_modeles = dossier_modeles or project_root() / "models"
    colonnes = charger_variables_retenues(dossier_modeles)
    complet = charger_donnees_preparees(dossier_prepare)
    donnees = DonneesPreparees(
        complet.X_entrainement[colonnes], complet.y_entrainement,
        complet.X_validation[colonnes], complet.y_validation,
    )

    debut = time.perf_counter()
    resultats, meilleurs = optimiser_tous(
        donnees.X_entrainement, donnees.y_entrainement, recherches, modeles_de_base, random_state
    )
    choix = choisir_meilleur(resultats)
    validation = evaluer_sur_validation(meilleurs, donnees.X_validation, donnees.y_validation)
    for nom in resultats:
        resultats[nom]["validation"] = validation[nom]

    rapport = {
        "parametres": {
            "variables": colonnes,
            "n_plis": N_PLIS,
            "random_state": random_state,
            "scoring": "RMSE (neg_root_mean_squared_error)",
            "lignes": {"entrainement": len(donnees.X_entrainement), "validation": len(donnees.X_validation)},
            "duree_totale_s": time.perf_counter() - debut,
        },
        "choix": choix,
        "modeles": resultats,
        "remarque": "Aucun modèle n'est sauvegardé à cette étape ; la sauvegarde du modèle final est l'étape 4.",
    }
    dossier_modeles.mkdir(parents=True, exist_ok=True)
    (dossier_modeles / NOM_OPTIMISATION).write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8")
    predictions = {n: np.asarray(m.predict(donnees.X_validation), dtype=float) for n, m in meilleurs.items()}
    return ResultatOptimisation(rapport, meilleurs, predictions)


def tableau_avant_apres(rapport: dict[str, Any]) -> pd.DataFrame:
    """Une ligne par modèle : RMSE de validation croisée avant / après, validation, temps."""
    lignes = {}
    for nom in rapport["choix"]["classement_rmse_cv"]:
        r = rapport["modeles"][nom]
        lignes[nom] = {
            "rmse_cv_avant": r["avant_optimisation"]["rmse_cv_moyenne"],
            "rmse_cv_avant_ecart_type": r["avant_optimisation"]["rmse_cv_ecart_type"],
            "rmse_cv_apres": r["apres_optimisation"]["rmse_cv_moyenne"],
            "rmse_cv_apres_ecart_type": r["apres_optimisation"]["rmse_cv_ecart_type"],
            "gain_relatif": r["gain_relatif_rmse_cv"],
            "validation_rmse": r["validation"]["rmse"],
            "validation_mae": r["validation"]["mae"],
            "validation_r2": r["validation"]["r2"],
            "temps_entrainement_s": r["temps_entrainement_meilleur_s"],
            "duree_recherche_s": r["duree_recherche_s"],
        }
    return pd.DataFrame(lignes).T


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Optimise les hyperparamètres des modèles candidats.")
    parser.add_argument("--random-state", type=int, default=RANDOM_STATE)
    args = parser.parse_args(arguments)
    resultat = executer_optimisation(random_state=args.random_state)
    rapport = resultat.rapport
    with pd.option_context("display.width", 220, "display.max_columns", None, "display.float_format", "{:.6g}".format):
        print(tableau_avant_apres(rapport))
    for nom in CANDIDATE_MODELS:
        print(f"{nom} : {rapport['modeles'][nom]['meilleurs_parametres']}")
    print("Modèle choisi :", rapport["choix"]["modele_choisi"], "| quasi égaux :", rapport["choix"]["quasi_egaux"])
    print(f"Durée totale : {rapport['parametres']['duree_totale_s']:.0f} s ; écrit : models/{NOM_OPTIMISATION}")


if __name__ == "__main__":
    main()
