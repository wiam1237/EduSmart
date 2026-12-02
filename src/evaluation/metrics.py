"""Métriques de régression : MAE, MSE, RMSE et R².

Les clés des dictionnaires renvoyés sont celles de ``EVALUATION_METRICS``, dans le même
ordre. Les valeurs sont des ``float`` Python (ou ``None`` si une métrique n'est pas
définie), donc sérialisables en JSON. Aucun arrondi n'est appliqué : un R² de
0,99999997 doit rester distinguable de 1.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np

from src.machine_learning.registry import EVALUATION_METRICS


def _en_tableau(valeurs: Any, nom: str) -> np.ndarray:
    tableau = np.asarray(valeurs, dtype=float).ravel()
    if tableau.size == 0:
        raise ValueError(f"{nom} est vide.")
    if not np.isfinite(tableau).all():
        raise ValueError(f"{nom} contient des valeurs manquantes ou infinies.")
    return tableau


def calculer_metriques(y_vrai: Any, y_predit: Any) -> dict[str, float | None]:
    """MAE, MSE, RMSE et R² entre valeurs réelles et prédites.

    - MAE  : moyenne des écarts absolus, dans l'unité de la cible ;
    - MSE  : moyenne des écarts au carré ;
    - RMSE : racine de la MSE, dans l'unité de la cible ;
    - R²   : 1 - (somme des carrés des résidus / somme des carrés autour de la moyenne).
      Vaut 1 pour une prédiction parfaite, 0 pour la moyenne constante, et peut être
      négatif. ``None`` si les valeurs réelles sont toutes égales (R² non défini).
    """
    vrai = _en_tableau(y_vrai, "y_vrai")
    predit = _en_tableau(y_predit, "y_predit")
    if vrai.shape != predit.shape:
        raise ValueError(f"Tailles différentes : {vrai.size} valeurs réelles, {predit.size} prédites.")

    residus = vrai - predit
    mse = float(np.mean(residus**2))
    somme_totale = float(np.sum((vrai - vrai.mean()) ** 2))
    valeurs = {
        "mae": float(np.mean(np.abs(residus))),
        "mse": mse,
        "rmse": math.sqrt(mse),
        "r2": None if somme_totale == 0 else 1.0 - float(np.sum(residus**2)) / somme_totale,
    }
    return {cle: valeurs[cle] for cle in EVALUATION_METRICS}


def agreger_metriques(series: Sequence[dict[str, float | None]]) -> dict[str, dict[str, float | None]]:
    """Moyenne et écart-type de chaque métrique sur plusieurs évaluations (plis de validation croisée).

    L'écart-type est celui de la population (ddof = 0), comme dans les rapports de
    scikit-learn. Une métrique non définie dans un pli est ignorée pour ce pli ;
    si elle ne l'est dans aucun, moyenne et écart-type valent ``None``.
    """
    if not series:
        raise ValueError("Aucune évaluation à agréger.")
    moyenne: dict[str, float | None] = {}
    ecart_type: dict[str, float | None] = {}
    for cle in EVALUATION_METRICS:
        valeurs = [s[cle] for s in series if s.get(cle) is not None]
        moyenne[cle] = float(np.mean(valeurs)) if valeurs else None
        ecart_type[cle] = float(np.std(valeurs)) if valeurs else None
    return {"moyenne": moyenne, "ecart_type": ecart_type}
