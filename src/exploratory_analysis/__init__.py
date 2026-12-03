"""Analyses exploratoires et indicateurs du tableau de bord (``indicators``).

``PLANNED_ANALYSES`` liste les analyses du notebook 01 ; ``DASHBOARD_INDICATORS`` les
indicateurs calculés par ``indicators.py``. Aucun calcul n'est fait sans les fichiers sources.
"""

PLANNED_ANALYSES = (
    "distribution_scores_productivite",
    "habitudes_etude",
    "influence_sommeil",
    "utilisation_appareils_numeriques",
    "relations_concentration_stress_productivite",
    "facteurs_associes_productivite",
)

DASHBOARD_INDICATORS = (
    "nombre_etudiants_analyses",
    "score_moyen_productivite",
    "repartition_niveaux_productivite",
    "moyenne_heures_etude",
    "moyenne_heures_sommeil",
    "repartition_niveaux_concentration",
    "facteurs_les_plus_associes",
)
