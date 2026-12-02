"""Modèles et métriques imposés par le cahier des charges.

Comparaison : training.py ; sélection des variables : selection.py ;
optimisation des hyperparamètres : tuning.py ; sauvegarde, chargement du
modèle final et prédiction individuelle : model_store.py.
Les artefacts vont dans le dossier models/ à la racine du dépôt (ignoré par Git).
"""

CANDIDATE_MODELS = (
    "linear_regression",
    "decision_tree_regressor",
    "random_forest_regressor",
    "xgboost_regressor",
)

EVALUATION_METRICS = ("mae", "mse", "rmse", "r2")
