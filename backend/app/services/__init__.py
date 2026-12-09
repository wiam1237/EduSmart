"""Services métier.

Réalisés :
- comptes : création, authentification, profil et administration des comptes
- prediction : modèle chargé au démarrage, prédiction expliquée (SHAP), recommandations
  (moteur src/recommendations/engine.py), simulation « et si… », historique
- indicateurs : tableau de bord (indicateurs du jeu Kaggle, SHAP global, statistiques personnelles)

Réalisés aussi :
- jeux_donnees : import d'un train.csv par l'administrateur, sans toucher à data/raw
- assistant : réponses ancrées sur les résultats stockés (aucun chiffre si la donnée manque)
"""
