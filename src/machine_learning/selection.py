"""Sélection des variables pertinentes.

Point d'entrée : ``python -m src.machine_learning.selection`` depuis la racine du dépôt,
après ``python -m src.data_processing.pipeline``.

Six méthodes votent pour chaque variable. Toutes sont calculées **sur le jeu
d'entraînement uniquement** : les fonctions de sélection ne reçoivent jamais le jeu de
validation, qui ne sert ensuite qu'à mesurer les modèles réentraînés.

Les décisions portent sur les variables d'origine, celles d'un formulaire : les trois
colonnes one-hot de ``gender`` forment une seule variable ``gender``.

Méthodes et seuils
------------------
- ``correlation`` : |r de Pearson| avec la cible ≥ 0,10 (seuil des indicateurs du tableau
  de bord). Pour ``gender``, la plus forte |r| de ses colonnes.
- ``information_mutuelle`` : estimateur à 10 plus proches voisins (moins variable que les
  3 voisins par défaut sur 12 800 lignes). Seuil : la plus forte information mutuelle
  obtenue après avoir mélangé la cible au hasard (5 mélanges), c'est-à-dire le niveau du
  bruit de l'estimateur. ``gender`` est traité comme une seule variable discrète.
- ``lasso`` : coefficient non nul d'un ``LassoCV`` (5 plis) sur les variables standardisées.
- ``permutation_lineaire`` et ``permutation_xgboost`` : hausse de la RMSE quand on mélange
  la variable (les colonnes de ``gender`` ensemble), mesurée sur le pli écarté d'une
  validation croisée à 5 plis, 5 mélanges par pli. Seuil : 0,01 point de RMSE, la
  précision de la cible (arrondie au centième).
- ``rfecv`` : élimination récursive avec validation croisée sur une régression linéaire.
  Règle d'un écart-type : on garde le plus petit nombre de colonnes dont la RMSE moyenne
  reste à moins d'un écart-type de la meilleure, pour ne pas ajouter une variable sur un
  gain de l'ordre du bruit.

Plan pour l'étape 4 (le pipeline de la semaine 1 n'est pas modifié ici)
----------------------------------------------------------------------
Si la sélection est confirmée (voir ``CRITERE_CONFIRMATION``) :

1. ``construire_preprocesseur`` recevra la liste des variables à utiliser (par défaut,
   toutes). Les six variables retenues sont numériques : la branche catégorielle sera
   alors omise du ``ColumnTransformer`` au lieu de recevoir une liste vide.
2. Le pipeline final lira ``variables_retenues`` dans ``models/selection_variables.json``,
   reprendra la même séparation (``random_state`` = 42) et réajustera le préprocesseur
   sur la partie entraînement seule.
3. Le préprocesseur final, sauvegardé avec le modèle, n'acceptera en entrée que ces
   variables. Le formulaire de prédiction n'aura besoin que de ces champs, contrôlés avec
   les bornes de ``BORNES_VALIDES``.
4. Le pipeline à 17 colonnes restera disponible pour l'analyse exploratoire.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import RegressorMixin, clone
from sklearn.feature_selection import RFE, RFECV, mutual_info_regression
from sklearn.linear_model import LassoCV, LinearRegression
from sklearn.model_selection import KFold

from src.data_processing.pipeline import COLONNES_CATEGORIELLES
from src.exploratory_analysis.indicators import SEUIL_CORRELATION_MINIMALE
from src.machine_learning.registry import CANDIDATE_MODELS
from src.machine_learning.training import (
    N_PLIS,
    RANDOM_STATE,
    DonneesPreparees,
    ResultatComparaison,
    charger_donnees_preparees,
    construire_modeles,
    entrainer_et_evaluer,
)
from src.paths import project_root

NOM_SELECTION = "selection_variables.json"

METHODES = (
    "correlation",
    "information_mutuelle",
    "lasso",
    "permutation_lineaire",
    "permutation_xgboost",
    "rfecv",
)

SEUIL_CORRELATION = SEUIL_CORRELATION_MINIMALE
MI_VOISINS = 10
MI_MELANGES = 5
TOLERANCE_LASSO = 1e-8
SEUIL_PERMUTATION = 0.01
PERMUTATION_REPETITIONS = 5
VOTES_MINIMUM = 4

REGLE_DECISION = (
    f"Une variable est retenue si au moins {VOTES_MINIMUM} des {len(METHODES)} méthodes la "
    "sélectionnent (majorité stricte), toutes calculées sur le jeu d'entraînement seul."
)
CRITERE_CONFIRMATION = (
    "La sélection est confirmée si, pour chacun des quatre modèles, la RMSE moyenne de "
    "validation croisée avec les variables retenues ne dépasse pas celle obtenue avec toutes "
    "les colonnes de plus d'un écart-type (entre plis) de cette dernière."
)
PLAN_ETAPE_4 = [
    "construire_preprocesseur recevra la liste des variables retenues ; sans variable "
    "catégorielle retenue, la branche one-hot sera omise.",
    "Le pipeline final lira variables_retenues dans models/selection_variables.json, gardera "
    "la même séparation (random_state = 42) et réajustera le préprocesseur sur l'entraînement seul.",
    "Le préprocesseur final, sauvegardé avec le modèle, n'acceptera que ces variables : le "
    "formulaire de prédiction n'aura besoin que de ces champs, contrôlés par BORNES_VALIDES.",
    "Le pipeline à 17 colonnes de la semaine 1 reste disponible pour l'analyse exploratoire.",
]


# --- Variables et colonnes -----------------------------------------------------------


def groupes_de_colonnes(colonnes: list[str]) -> dict[str, list[str]]:
    """Associe chaque variable d'origine à ses colonnes (``gender`` -> ses colonnes one-hot)."""
    groupes: dict[str, list[str]] = {}
    for colonne in colonnes:
        variable = next(
            (cat for cat in COLONNES_CATEGORIELLES if colonne.startswith(f"{cat}_")), colonne
        )
        groupes.setdefault(variable, []).append(colonne)
    return groupes


def _codes_categoriels(X: pd.DataFrame, colonnes: list[str]) -> np.ndarray:
    """Code entier d'une variable one-hot (indice de la colonne à 1)."""
    return X[colonnes].to_numpy().argmax(axis=1)


# --- Méthodes ------------------------------------------------------------------------


def score_correlation(X: pd.DataFrame, y: pd.Series, groupes: dict[str, list[str]]) -> dict[str, Any]:
    """|Corrélation de Pearson| de chaque variable avec la cible (max sur ses colonnes)."""
    r = X.corrwith(y).fillna(0.0)
    scores = {v: float(r[cols].abs().max()) for v, cols in groupes.items()}
    return {
        "scores": scores,
        "retenues": {v: s >= SEUIL_CORRELATION for v, s in scores.items()},
        "seuil": SEUIL_CORRELATION,
        "unite": "|r de Pearson|",
    }


def score_information_mutuelle(
    X: pd.DataFrame, y: pd.Series, groupes: dict[str, list[str]], random_state: int = RANDOM_STATE
) -> dict[str, Any]:
    """Information mutuelle, comparée au niveau obtenu avec une cible mélangée au hasard."""
    variables = list(groupes)
    matrice = np.column_stack([
        _codes_categoriels(X, cols) if v in COLONNES_CATEGORIELLES else X[cols[0]].to_numpy()
        for v, cols in groupes.items()
    ])
    discretes = np.array([v in COLONNES_CATEGORIELLES for v in variables])

    def _mi(cible: np.ndarray) -> np.ndarray:
        return mutual_info_regression(
            matrice, cible, discrete_features=discretes, n_neighbors=MI_VOISINS, random_state=random_state
        )

    valeurs = _mi(y.to_numpy())
    rng = np.random.default_rng(random_state)
    seuil = float(max(_mi(rng.permutation(y.to_numpy())).max() for _ in range(MI_MELANGES)))
    scores = {v: float(s) for v, s in zip(variables, valeurs)}
    return {
        "scores": scores,
        "retenues": {v: s > seuil for v, s in scores.items()},
        "seuil": seuil,
        "unite": "information mutuelle (nats)",
    }


def score_lasso(
    X: pd.DataFrame, y: pd.Series, groupes: dict[str, list[str]], random_state: int = RANDOM_STATE
) -> dict[str, Any]:
    """|Coefficient| d'un LassoCV (max sur les colonnes de la variable) ; retenue si non nul."""
    lasso = LassoCV(cv=KFold(N_PLIS, shuffle=True, random_state=random_state), random_state=random_state)
    lasso.fit(X, y)
    coefficients = pd.Series(lasso.coef_, index=X.columns)
    scores = {v: float(coefficients[cols].abs().max()) for v, cols in groupes.items()}
    return {
        "scores": scores,
        "retenues": {v: s > TOLERANCE_LASSO for v, s in scores.items()},
        "seuil": TOLERANCE_LASSO,
        "unite": "|coefficient| sur variables standardisées",
        "alpha": float(lasso.alpha_),
    }


def importance_permutation(
    modele: RegressorMixin,
    X: pd.DataFrame,
    y: pd.Series,
    groupes: dict[str, list[str]],
    n_plis: int = N_PLIS,
    repetitions: int = PERMUTATION_REPETITIONS,
    random_state: int = RANDOM_STATE,
) -> dict[str, Any]:
    """Hausse de RMSE quand une variable est mélangée, mesurée sur les plis écartés.

    Pour chaque pli, une copie du modèle est ajustée sur les autres plis ; on mélange
    ensuite les colonnes d'une variable (ensemble pour ``gender``) dans le pli écarté
    et on mesure la hausse de RMSE par rapport aux prédictions non mélangées.
    """
    rng = np.random.default_rng(random_state)
    hausses: dict[str, list[float]] = {v: [] for v in groupes}
    for idx_ajust, idx_eval in KFold(n_plis, shuffle=True, random_state=random_state).split(X):
        ajuste = clone(modele).fit(X.iloc[idx_ajust], y.iloc[idx_ajust])
        X_eval, y_eval = X.iloc[idx_eval], y.iloc[idx_eval].to_numpy()
        reference = float(np.sqrt(np.mean((ajuste.predict(X_eval) - y_eval) ** 2)))
        for variable, colonnes in groupes.items():
            for _ in range(repetitions):
                melange = X_eval.copy()
                melange[colonnes] = X_eval[colonnes].to_numpy()[rng.permutation(len(X_eval))]
                rmse = float(np.sqrt(np.mean((ajuste.predict(melange) - y_eval) ** 2)))
                hausses[variable].append(rmse - reference)
    scores = {v: float(np.mean(h)) for v, h in hausses.items()}
    return {
        "scores": scores,
        "ecarts_types": {v: float(np.std(h)) for v, h in hausses.items()},
        "retenues": {v: s >= SEUIL_PERMUTATION for v, s in scores.items()},
        "seuil": SEUIL_PERMUTATION,
        "unite": "hausse de RMSE (points)",
    }


def score_rfecv(
    X: pd.DataFrame, y: pd.Series, groupes: dict[str, list[str]], random_state: int = RANDOM_STATE
) -> dict[str, Any]:
    """Élimination récursive avec validation croisée et règle d'un écart-type.

    RFECV donne la RMSE moyenne et son écart-type pour chaque nombre de colonnes. On garde
    le plus petit nombre dont la RMSE reste à moins d'un écart-type de la meilleure, puis une
    élimination récursive (RFE) ajustée sur l'entraînement désigne ces colonnes.
    """
    plis = KFold(N_PLIS, shuffle=True, random_state=random_state)
    rfecv = RFECV(LinearRegression(), cv=plis, scoring="neg_root_mean_squared_error", min_features_to_select=1)
    rfecv.fit(X, y)
    rmse = -np.asarray(rfecv.cv_results_["mean_test_score"])
    ecart = np.asarray(rfecv.cv_results_["std_test_score"])
    nombres = np.asarray(rfecv.cv_results_["n_features"])
    meilleur = int(np.argmin(rmse))
    retenu = int(nombres[rmse <= rmse[meilleur] + ecart[meilleur]].min())

    support = pd.Series(RFE(LinearRegression(), n_features_to_select=retenu).fit(X, y).support_, index=X.columns)
    return {
        "scores": {v: float(support[cols].any()) for v, cols in groupes.items()},
        "retenues": {v: bool(support[cols].any()) for v, cols in groupes.items()},
        "seuil": None,
        "unite": "1 si retenue par RFE, 0 sinon",
        "nombre_colonnes_meilleur_score": int(nombres[meilleur]),
        "nombre_colonnes_retenu": retenu,
        "courbe": {
            "n_colonnes": nombres.tolist(),
            "rmse_moyenne": rmse.tolist(),
            "rmse_ecart_type": ecart.tolist(),
        },
    }


# --- Décision ------------------------------------------------------------------------


def selectionner_variables(
    X_entrainement: pd.DataFrame,
    y_entrainement: pd.Series,
    modeles: dict[str, RegressorMixin] | None = None,
    random_state: int = RANDOM_STATE,
) -> dict[str, Any]:
    """Applique les six méthodes au jeu d'entraînement et vote.

    Ne reçoit que l'entraînement : le jeu de validation ne peut pas influencer la sélection.
    ``modeles`` fournit les modèles de permutation (par défaut ``construire_modeles``).
    """
    modeles = modeles if modeles is not None else construire_modeles(random_state)
    X, y = X_entrainement, y_entrainement
    groupes = groupes_de_colonnes(list(X.columns))

    methodes = {
        "correlation": score_correlation(X, y, groupes),
        "information_mutuelle": score_information_mutuelle(X, y, groupes, random_state),
        "lasso": score_lasso(X, y, groupes, random_state),
        "permutation_lineaire": importance_permutation(
            modeles["linear_regression"], X, y, groupes, random_state=random_state
        ),
        "permutation_xgboost": importance_permutation(
            modeles["xgboost_regressor"], X, y, groupes, random_state=random_state
        ),
        "rfecv": score_rfecv(X, y, groupes, random_state),
    }

    tableau = []
    for variable, colonnes in groupes.items():
        ligne: dict[str, Any] = {"variable": variable, "colonnes": colonnes}
        for nom in METHODES:
            ligne[f"{nom}_score"] = methodes[nom]["scores"][variable]
            ligne[f"{nom}_retenue"] = bool(methodes[nom]["retenues"][variable])
        ligne["votes"] = sum(ligne[f"{nom}_retenue"] for nom in METHODES)
        ligne["retenue"] = ligne["votes"] >= VOTES_MINIMUM
        tableau.append(ligne)
    tableau.sort(key=lambda l: (-l["votes"], -l["permutation_lineaire_score"]))

    retenues = [l["variable"] for l in tableau if l["retenue"]]
    return {
        "regle": REGLE_DECISION,
        "methodes": {nom: {k: v for k, v in m.items() if k != "retenues"} for nom, m in methodes.items()},
        "tableau": tableau,
        "variables_retenues": retenues,
        "colonnes_retenues": [c for v in retenues for c in groupes[v]],
        "variables_ecartees": [l["variable"] for l in tableau if not l["retenue"]],
    }


# --- Avant / après -------------------------------------------------------------------


def _resume_metriques(resultat: ResultatComparaison) -> dict[str, Any]:
    return {
        nom: {
            "validation_croisee_moyenne": r["validation_croisee"]["moyenne"],
            "validation_croisee_ecart_type": r["validation_croisee"]["ecart_type"],
            "validation": r["validation"],
            "entrainement_r2": r["entrainement"]["r2"],
            "temps_entrainement_s": r["temps"]["entrainement_s"],
        }
        for nom, r in resultat.tableau["modeles"].items()
    }


def comparer_avant_apres(
    donnees: DonneesPreparees,
    colonnes_retenues: list[str],
    modeles: dict[str, RegressorMixin] | None = None,
    random_state: int = RANDOM_STATE,
) -> tuple[ResultatComparaison, ResultatComparaison, dict[str, Any]]:
    """Réentraîne les quatre modèles avec toutes les colonnes puis avec les colonnes retenues."""
    avant = entrainer_et_evaluer(donnees, modeles, random_state=random_state)
    reduites = DonneesPreparees(
        donnees.X_entrainement[colonnes_retenues], donnees.y_entrainement,
        donnees.X_validation[colonnes_retenues], donnees.y_validation,
    )
    apres = entrainer_et_evaluer(reduites, modeles, random_state=random_state)

    resume_avant, resume_apres = _resume_metriques(avant), _resume_metriques(apres)
    verdicts = {}
    for nom in CANDIDATE_MODELS:
        rmse_avant = resume_avant[nom]["validation_croisee_moyenne"]["rmse"]
        tolerance = resume_avant[nom]["validation_croisee_ecart_type"]["rmse"]
        rmse_apres = resume_apres[nom]["validation_croisee_moyenne"]["rmse"]
        verdicts[nom] = {
            "rmse_cv_avant": rmse_avant,
            "rmse_cv_apres": rmse_apres,
            "variation_relative": (rmse_apres - rmse_avant) / rmse_avant,
            "tolerance": tolerance,
            "accepte": rmse_apres <= rmse_avant + tolerance,
        }
    comparaison = {
        "colonnes_avant": list(donnees.X_entrainement.columns),
        "colonnes_apres": list(colonnes_retenues),
        "avant": resume_avant,
        "apres": resume_apres,
        "verdicts": verdicts,
        "critere": CRITERE_CONFIRMATION,
        "selection_confirmee": all(v["accepte"] for v in verdicts.values()),
    }
    return avant, apres, comparaison


@dataclass
class ResultatSelection:
    """Rapport écrit dans selection_variables.json et comparaisons avant / après."""

    rapport: dict[str, Any]
    avant: ResultatComparaison
    apres: ResultatComparaison


def executer_selection(
    dossier_prepare: Path | None = None,
    dossier_modeles: Path | None = None,
    random_state: int = RANDOM_STATE,
    modeles: dict[str, RegressorMixin] | None = None,
) -> ResultatSelection:
    """Sélection sur l'entraînement, comparaison avant / après, écriture de models/selection_variables.json."""
    donnees = charger_donnees_preparees(dossier_prepare)
    selection = selectionner_variables(donnees.X_entrainement, donnees.y_entrainement, modeles, random_state)
    avant, apres, comparaison = comparer_avant_apres(
        donnees, selection["colonnes_retenues"], modeles, random_state
    )
    rapport = {
        **selection,
        "comparaison": comparaison,
        "selection_confirmee": comparaison["selection_confirmee"],
        "plan_etape_4": PLAN_ETAPE_4,
        "parametres": {
            "random_state": random_state,
            "votes_minimum": VOTES_MINIMUM,
            "seuils": {
                "correlation": SEUIL_CORRELATION,
                "information_mutuelle": "maximum obtenu avec une cible mélangée",
                "lasso": TOLERANCE_LASSO,
                "permutation": SEUIL_PERMUTATION,
                "rfecv": "règle d'un écart-type",
            },
            "lignes_entrainement": len(donnees.X_entrainement),
        },
    }
    dossier_modeles = dossier_modeles or project_root() / "models"
    dossier_modeles.mkdir(parents=True, exist_ok=True)
    (dossier_modeles / NOM_SELECTION).write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8")
    return ResultatSelection(rapport, avant, apres)


def tableau_methodes(rapport: dict[str, Any]) -> pd.DataFrame:
    """Une ligne par variable : score et décision de chaque méthode, votes, décision finale."""
    return pd.DataFrame(rapport["tableau"]).set_index("variable").drop(columns="colonnes")


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Sélectionne les variables sur l'entraînement et compare les modèles.")
    parser.add_argument("--random-state", type=int, default=RANDOM_STATE)
    args = parser.parse_args(arguments)
    resultat = executer_selection(random_state=args.random_state)
    rapport = resultat.rapport
    votes = tableau_methodes(rapport)[[f"{m}_retenue" for m in METHODES] + ["votes", "retenue"]]
    with pd.option_context("display.width", 220, "display.max_columns", None):
        print(votes)
        print(pd.DataFrame(rapport["comparaison"]["verdicts"]).T)
    print("Variables retenues :", rapport["variables_retenues"])
    print("Sélection confirmée :", rapport["selection_confirmee"])
    print(f"Écrit : models/{NOM_SELECTION}")


if __name__ == "__main__":
    main()
