"""Entraînement, comparaison, sélection des variables, optimisation, modèle final et prédiction.

Modules : ``training``, ``selection``, ``tuning``, ``model_store`` ; modèles et métriques
imposés dans ``registry``.
"""

from src.machine_learning.registry import CANDIDATE_MODELS, EVALUATION_METRICS

__all__ = ["CANDIDATE_MODELS", "EVALUATION_METRICS"]
