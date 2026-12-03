"""Évaluation des modèles par MAE, MSE, RMSE et R² (``metrics``).

Les métriques sont calculées uniquement à partir de valeurs réelles et prédites.
"""

from src.machine_learning.registry import EVALUATION_METRICS

__all__ = ["EVALUATION_METRICS"]
