"""Contrats du tableau de bord. Jeu Kaggle et historique personnel restent dans des réponses séparées."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.prediction import Niveau


class SourceKaggle(BaseModel):
    type: Literal["jeu_kaggle"]
    description: str
    lignes: int


class SourceKaggleIndicateurs(BaseModel):
    """``jeu_kaggle`` (data/processed) ou ``jeu_importe`` (train.csv importé puis recalculé par un administrateur)."""

    type: Literal["jeu_kaggle", "jeu_importe"]
    description: str
    lignes: int
    unites: str
    import_id: int | None = Field(None, description="Numéro de l'import si type = jeu_importe.")


class IndicateursKaggle(BaseModel):
    """Indicateurs de ``src/exploratory_analysis/indicators.py`` sur le jeu d'entraînement préparé."""

    source: SourceKaggleIndicateurs
    avertissement: str
    indicateurs: dict[str, Any] = Field(
        description="Clés de DASHBOARD_INDICATORS : nombre_etudiants_analyses, score_moyen_productivite, "
        "repartition_niveaux_productivite, moyenne_heures_etude, moyenne_heures_sommeil, "
        "repartition_niveaux_concentration, facteurs_les_plus_associes."
    )


class ImportanceVariable(BaseModel):
    rang: int
    variable: str
    libelle: str
    importance_moyenne_abs: float = Field(description="Moyenne des |SHAP|, en points de score.")
    part_pourcent: float
    coefficient: float
    sens: str


class ShapGlobal(BaseModel):
    source: SourceKaggle
    methode: str
    unite: str
    valeur_de_base: float
    variables: list[ImportanceVariable] = Field(description="Triées par importance décroissante.")
    avertissement: str
    version_modele: str


class PointEvolution(BaseModel):
    id: int
    cree_le: datetime
    score: float


class SourcePersonnelle(BaseModel):
    type: Literal["historique_personnel"]
    description: str


class StatistiquesPersonnelles(BaseModel):
    source: SourcePersonnelle
    avertissement: str
    nombre_predictions: int
    dernier_score: float | None
    dernier_niveau: Niveau | None
    derniere_prediction_le: datetime | None
    variation_depuis_precedente: float | None = Field(description="Dernier score moins l'avant-dernier.")
    score_moyen: float | None
    meilleur_score: float | None
    score_le_plus_bas: float | None
    evolution: list[PointEvolution] = Field(
        description="Jusqu'aux 50 dernières prédictions, de la plus ancienne à la plus récente."
    )
