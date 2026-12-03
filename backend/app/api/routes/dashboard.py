"""Tableau de bord (étudiant ou administrateur connecté).

- ``GET /dashboard/indicators`` : indicateurs du jeu Kaggle (calculés au démarrage) ;
- ``GET /dashboard/shap-global`` : importance SHAP globale du modèle ;
- ``GET /dashboard/me`` : statistiques des prédictions de l'utilisateur connecté.

Les deux premières routes décrivent le jeu Kaggle synthétique, la troisième l'historique
personnel : chaque réponse indique sa ``source``.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import SessionDep, UtilisateurActif
from app.schemas.dashboard import IndicateursKaggle, ShapGlobal, StatistiquesPersonnelles
from app.services import indicateurs

router = APIRouter(prefix="/dashboard", tags=["tableau de bord"])


@router.get("/indicators", response_model=IndicateursKaggle, summary="Indicateurs du jeu Kaggle")
def indicateurs_kaggle(_utilisateur: UtilisateurActif) -> IndicateursKaggle:
    return IndicateursKaggle(**indicateurs.indicateurs_kaggle())


@router.get("/shap-global", response_model=ShapGlobal, summary="Importance SHAP globale du modèle")
def shap_global(_utilisateur: UtilisateurActif) -> ShapGlobal:
    return ShapGlobal(**indicateurs.importance_shap_globale())


@router.get("/me", response_model=StatistiquesPersonnelles, summary="Mes statistiques de prédiction")
def mes_statistiques(utilisateur: UtilisateurActif, db: SessionDep) -> StatistiquesPersonnelles:
    return StatistiquesPersonnelles(**indicateurs.statistiques_personnelles(db, utilisateur))
