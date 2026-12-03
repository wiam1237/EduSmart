"""Entraînement et comparaison des modèles de ``CANDIDATE_MODELS``.

Point d'entrée : ``python -m src.machine_learning.training`` depuis la racine du dépôt,
après ``python -m src.data_processing.pipeline``.

Les données sont lues dans ``data/processed/`` telles que le pipeline les a produites :
le préprocesseur n'est ni rechargé ni réajusté ici. Le tableau comparatif est écrit
dans ``models/comparaison_modeles.json``. Aucun modèle n'est sauvegardé à cette étape.

Protocole
---------
1. Validation croisée à 5 plis (mélangés, ``random_state`` fixe) sur le jeu
   d'entraînement : moyenne et écart-type de chaque métrique.
2. Ajustement de chaque modèle sur tout le jeu d'entraînement.
3. Évaluation sur le jeu de validation, qui ne sert **qu'à mesurer** : aucun modèle,
   aucun hyperparamètre ni aucun classement n'en dépend. Le classement suit la RMSE
   moyenne de validation croisée.

Reproductibilité : avec le même ``random_state``, les modèles ajustés sont identiques
d'une exécution à l'autre. Seules les prédictions de la forêt aléatoire peuvent varier
d'environ 1e-14, car scikit-learn additionne les prédictions des arbres dans des
threads parallèles, dans un ordre qui change.

Limite connue : la standardisation a été ajustée par le pipeline sur tout le jeu
d'entraînement, plis de validation croisée compris. L'effet est négligeable : c'est
une transformation linéaire, qui ne change ni les découpages des arbres ni les
prédictions d'une régression linéaire non régularisée. Le jeu de validation, lui,
n'a jamais servi à l'ajustement.
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import sklearn
import xgboost
from sklearn.base import RegressorMixin, clone
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import KFold
from sklearn.tree import DecisionTreeRegressor
from xgboost import XGBRegressor

from src.data_processing.contract import processed_directory
# RANDOM_STATE vient du pipeline : la séparation, les plis et les modèles partagent la même graine.
from src.data_processing.pipeline import CIBLE, COLONNES_RETIREES, RANDOM_STATE
from src.evaluation.metrics import agreger_metriques, calculer_metriques
from src.machine_learning.registry import CANDIDATE_MODELS, EVALUATION_METRICS
from src.paths import project_root

N_PLIS = 5
NOM_COMPARAISON = "comparaison_modeles.json"
FICHIERS_PREPARES = ("X_train.csv", "y_train.csv", "X_validation.csv", "y_validation.csv")


def construire_modeles(random_state: int = RANDOM_STATE) -> dict[str, RegressorMixin]:
    """Les quatre modèles candidats, non ajustés, avec des hyperparamètres de départ.

    Ces valeurs sont des réglages de base raisonnables, pas le résultat d'une
    optimisation (faite ensuite par ``tuning.py``) :

    - ``linear_regression`` : moindres carrés ordinaires, sans paramètre à régler ;
    - ``decision_tree_regressor`` : profondeur libre, au moins 5 lignes par feuille
      pour limiter le sur-apprentissage d'un arbre non élagué ;
    - ``random_forest_regressor`` : 300 arbres, mêmes feuilles minimales, tous les cœurs ;
    - ``xgboost_regressor`` : 600 arbres de profondeur 6, pas d'apprentissage 0,05,
      sous-échantillonnage de 80 % des lignes et des colonnes, histogrammes.
    """
    modeles: dict[str, RegressorMixin] = {
        "linear_regression": LinearRegression(),
        "decision_tree_regressor": DecisionTreeRegressor(min_samples_leaf=5, random_state=random_state),
        "random_forest_regressor": RandomForestRegressor(
            n_estimators=300, min_samples_leaf=5, n_jobs=-1, random_state=random_state
        ),
        "xgboost_regressor": XGBRegressor(
            n_estimators=600,
            learning_rate=0.05,
            max_depth=6,
            subsample=0.8,
            colsample_bytree=0.8,
            tree_method="hist",
            n_jobs=-1,
            random_state=random_state,
        ),
    }
    return {nom: modeles[nom] for nom in CANDIDATE_MODELS}


@dataclass(frozen=True)
class DonneesPreparees:
    """Jeux d'entraînement et de validation lus dans data/processed (déjà transformés)."""

    X_entrainement: pd.DataFrame
    y_entrainement: pd.Series
    X_validation: pd.DataFrame
    y_validation: pd.Series


def charger_donnees_preparees(dossier: Path | None = None) -> DonneesPreparees:
    """Lit les jeux produits par le pipeline et vérifie leur cohérence."""
    dossier = dossier or processed_directory()
    absents = [nom for nom in FICHIERS_PREPARES if not (dossier / nom).is_file()]
    if absents:
        raise FileNotFoundError(
            f"Fichiers absents de {dossier} : {', '.join(absents)}. "
            "Lancer d'abord : python -m src.data_processing.pipeline"
        )
    X_ent = pd.read_csv(dossier / "X_train.csv")
    X_val = pd.read_csv(dossier / "X_validation.csv")
    y_ent = pd.read_csv(dossier / "y_train.csv")[CIBLE]
    y_val = pd.read_csv(dossier / "y_validation.csv")[CIBLE]

    if list(X_ent.columns) != list(X_val.columns):
        raise ValueError("Les colonnes d'entraînement et de validation diffèrent.")
    interdites = (set(COLONNES_RETIREES) | {CIBLE}) & set(X_ent.columns)
    if interdites:
        raise ValueError(f"Colonnes interdites parmi les variables : {sorted(interdites)}")
    if len(X_ent) != len(y_ent) or len(X_val) != len(y_val):
        raise ValueError("Nombre de lignes différent entre variables et cible.")
    return DonneesPreparees(X_ent, y_ent, X_val, y_val)


def _parametres_serialisables(modele: RegressorMixin) -> dict[str, Any]:
    """Hyperparamètres renseignés, convertis en types JSON."""
    resultat = {}
    for cle, valeur in sorted(modele.get_params().items()):
        if valeur is None or isinstance(valeur, float) and np.isnan(valeur):
            continue
        if isinstance(valeur, (bool, int, float, str)):
            resultat[cle] = valeur
        elif isinstance(valeur, np.generic):
            resultat[cle] = valeur.item()
        else:
            resultat[cle] = str(valeur)
    return resultat


def evaluer_validation_croisee(
    modele: RegressorMixin,
    X: pd.DataFrame,
    y: pd.Series,
    n_plis: int = N_PLIS,
    random_state: int = RANDOM_STATE,
) -> dict[str, Any]:
    """Validation croisée à ``n_plis`` plis : métriques de chaque pli, moyenne et écart-type.

    Chaque pli ajuste une copie neuve du modèle (``clone``) : le modèle reçu n'est pas modifié.
    """
    plis = KFold(n_splits=n_plis, shuffle=True, random_state=random_state)
    par_pli = []
    debut = time.perf_counter()
    for idx_ajust, idx_eval in plis.split(X):
        copie = clone(modele).fit(X.iloc[idx_ajust], y.iloc[idx_ajust])
        par_pli.append(calculer_metriques(y.iloc[idx_eval], copie.predict(X.iloc[idx_eval])))
    return {
        **agreger_metriques(par_pli),
        "par_pli": par_pli,
        "duree_totale_s": time.perf_counter() - debut,
    }


@dataclass
class ResultatComparaison:
    """Tableau comparatif (sérialisable en JSON) et objets utiles à l'analyse."""

    tableau: dict[str, Any]
    modeles_ajustes: dict[str, RegressorMixin] = field(repr=False)
    predictions_validation: dict[str, np.ndarray] = field(repr=False)


def entrainer_et_evaluer(
    donnees: DonneesPreparees,
    modeles: dict[str, RegressorMixin] | None = None,
    n_plis: int = N_PLIS,
    random_state: int = RANDOM_STATE,
) -> ResultatComparaison:
    """Validation croisée, ajustement sur tout l'entraînement, puis évaluation sur la validation.

    Le jeu de validation n'intervient qu'après l'ajustement, pour mesurer.
    """
    modeles = modeles if modeles is not None else construire_modeles(random_state)
    X_ent, y_ent = donnees.X_entrainement, donnees.y_entrainement
    X_val, y_val = donnees.X_validation, donnees.y_validation

    resultats: dict[str, Any] = {}
    ajustes: dict[str, RegressorMixin] = {}
    predictions: dict[str, np.ndarray] = {}
    for nom, modele in modeles.items():
        validation_croisee = evaluer_validation_croisee(modele, X_ent, y_ent, n_plis, random_state)

        ajuste = clone(modele)
        debut = time.perf_counter()
        ajuste.fit(X_ent, y_ent)
        duree_ajustement = time.perf_counter() - debut

        debut = time.perf_counter()
        prediction_val = np.asarray(ajuste.predict(X_val), dtype=float)
        duree_prediction = time.perf_counter() - debut

        ajustes[nom] = ajuste
        predictions[nom] = prediction_val
        resultats[nom] = {
            "hyperparametres": _parametres_serialisables(modele),
            "validation_croisee": validation_croisee,
            "validation": calculer_metriques(y_val, prediction_val),
            "entrainement": calculer_metriques(y_ent, ajuste.predict(X_ent)),
            "temps": {
                "entrainement_s": duree_ajustement,
                "prediction_validation_s": duree_prediction,
                "prediction_par_ligne_ms": duree_prediction / len(X_val) * 1000,
            },
        }

    classement = sorted(resultats, key=lambda nom: resultats[nom]["validation_croisee"]["moyenne"]["rmse"])
    tableau = {
        "parametres": {
            "n_plis": n_plis,
            "random_state": random_state,
            "critere_de_classement": "RMSE moyenne en validation croisée (le jeu de validation ne sert qu'à mesurer)",
            "metriques": list(EVALUATION_METRICS),
            "lignes": {"entrainement": len(X_ent), "validation": len(X_val)},
            "variables": list(X_ent.columns),
            "versions": {
                "python": platform.python_version(),
                "scikit_learn": sklearn.__version__,
                "xgboost": xgboost.__version__,
                "pandas": pd.__version__,
            },
        },
        "classement": classement,
        "modeles": resultats,
    }
    return ResultatComparaison(tableau, ajustes, predictions)


def comparer_modeles(
    dossier_prepare: Path | None = None,
    dossier_modeles: Path | None = None,
    n_plis: int = N_PLIS,
    random_state: int = RANDOM_STATE,
    modeles: dict[str, RegressorMixin] | None = None,
) -> ResultatComparaison:
    """Charge data/processed, compare les modèles et écrit models/comparaison_modeles.json.

    ``modeles`` vaut par défaut ``construire_modeles(random_state)``.
    """
    donnees = charger_donnees_preparees(dossier_prepare)
    resultat = entrainer_et_evaluer(donnees, modeles, n_plis=n_plis, random_state=random_state)

    dossier_modeles = dossier_modeles or project_root() / "models"
    dossier_modeles.mkdir(parents=True, exist_ok=True)
    (dossier_modeles / NOM_COMPARAISON).write_text(
        json.dumps(resultat.tableau, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return resultat


def tableau_resume(tableau: dict[str, Any]) -> pd.DataFrame:
    """Une ligne par modèle, dans l'ordre du classement : métriques et temps principaux."""
    lignes = {}
    for nom in tableau["classement"]:
        r = tableau["modeles"][nom]
        ligne: dict[str, float | None] = {}
        for m in EVALUATION_METRICS:
            ligne[f"cv_{m}_moyenne"] = r["validation_croisee"]["moyenne"][m]
            ligne[f"cv_{m}_ecart_type"] = r["validation_croisee"]["ecart_type"][m]
        for m in EVALUATION_METRICS:
            ligne[f"validation_{m}"] = r["validation"][m]
        ligne["entrainement_r2"] = r["entrainement"]["r2"]
        ligne["temps_entrainement_s"] = r["temps"]["entrainement_s"]
        ligne["temps_prediction_par_ligne_ms"] = r["temps"]["prediction_par_ligne_ms"]
        lignes[nom] = ligne
    return pd.DataFrame(lignes).T


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Compare les modèles candidats sur data/processed.")
    parser.add_argument("--n-plis", type=int, default=N_PLIS)
    parser.add_argument("--random-state", type=int, default=RANDOM_STATE)
    args = parser.parse_args(arguments)
    resultat = comparer_modeles(n_plis=args.n_plis, random_state=args.random_state)
    colonnes = ["cv_rmse_moyenne", "cv_r2_moyenne", "validation_rmse", "validation_r2", "temps_entrainement_s"]
    with pd.option_context(
        "display.float_format", "{:.6g}".format, "display.width", 200, "display.max_columns", None
    ):
        print(tableau_resume(resultat.tableau)[colonnes])
    print(f"Écrit : models/{NOM_COMPARAISON}")


if __name__ == "__main__":
    main()
