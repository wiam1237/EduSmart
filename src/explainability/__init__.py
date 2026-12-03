"""Explicabilité SHAP du modèle final (``shap_explainer``).

- importance globale des variables : ``models/shap_importance_globale.json`` ;
- contribution des facteurs à une prédiction individuelle : ``expliquer_un_etudiant`` ;
- formulation compréhensible de ces contributions (libellés et phrases en français).

SHAP n'est appliqué qu'au modèle réellement entraîné et sauvegardé ; la référence
``models/shap_reference.json`` est refusée si elle ne correspond pas à ce modèle.
Construction : ``python -m src.explainability.shap_explainer``.
"""
