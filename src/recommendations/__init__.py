"""Recommandations personnalisées (``engine``).

Le moteur part de la saisie de l'étudiant et de son explication SHAP. Chaque conseil est
lié à une règle explicite (identifiant dans ``REGLES``) et au facteur concerné ; il n'est
proposé que si ce facteur peut encore progresser vers une plage saine, avec un gain estimé
exactement par le modèle linéaire (coefficient × écart). Au plus trois recommandations,
triées par gain, et le score simulé si toutes sont appliquées.

Démonstration : ``python -m src.recommendations.engine`` depuis la racine du dépôt.
"""
