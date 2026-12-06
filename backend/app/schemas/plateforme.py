"""Contrats du suivi de la plateforme (administrateur) : profils faibles et statistiques globales.

Source ``plateforme`` (comptes et prédictions en base), distincte du jeu Kaggle des indicateurs.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.roles import UserRole
from app.schemas.prediction import Niveau


class SourcePlateforme(BaseModel):
    type: Literal["plateforme"]
    description: str


class FacteurNegatif(BaseModel):
    variable: str
    libelle: str
    unite: str
    valeur_saisie: float | None
    moyenne_reference: float | None
    contribution: float = Field(description="Points de score retirés par rapport à l'étudiant moyen (négatif).")
    explication: str


class ProfilFaible(BaseModel):
    utilisateur_id: int
    utilisateur_email: str
    nom_complet: str
    role: UserRole
    actif: bool
    prediction_id: int = Field(description="Dernière prédiction de l'utilisateur (détail : /api/admin/predictions).")
    cree_le: datetime
    score: float
    niveau: Niveau
    facteurs_negatifs: list[FacteurNegatif] = Field(description="Contributions SHAP les plus négatives d'abord.")
    version_modele: str


class PageProfilsFaibles(BaseModel):
    source: SourcePlateforme
    avertissement: str
    seuil_faible: float = Field(description="Score strictement inférieur = niveau faible.")
    elements: list[ProfilFaible] = Field(description="Du score le plus bas au plus haut.")
    total: int
    page: int
    taille: int
    pages: int


class GroupeComptes(BaseModel):
    total: int
    actifs: int
    inactifs: int


class StatistiquesComptes(GroupeComptes):
    par_role: dict[str, GroupeComptes] = Field(description="Clés : administrateur, etudiant.")


class StatistiquesPredictions(BaseModel):
    total: int
    score_moyen: float | None = Field(description="Moyenne de toutes les prédictions enregistrées.")
    score_le_plus_bas: float | None
    score_le_plus_haut: float | None
    utilisateurs_avec_prediction: int
    moyenne_par_utilisateur: float | None


class PartNiveau(BaseModel):
    nombre: int
    pourcentage: float | None


class NiveauxUtilisateurs(BaseModel):
    base: str
    utilisateurs: int
    score_moyen: float | None = Field(description="Moyenne des dernières prédictions (une par utilisateur).")
    seuils: dict[str, float]
    repartition: dict[Literal["faible", "moyen", "eleve"], PartNiveau]


class FenetreActivite(BaseModel):
    predictions: int
    utilisateurs_actifs: int = Field(description="Utilisateurs ayant fait au moins une prédiction.")
    nouveaux_comptes: int


class PointActivite(BaseModel):
    jour: str = Field(description="Date UTC (AAAA-MM-JJ).")
    predictions: int


class Activite(BaseModel):
    sept_jours: FenetreActivite = Field(alias="7_jours")
    trente_jours: FenetreActivite = Field(alias="30_jours")
    predictions_par_jour: list[PointActivite] = Field(description="14 derniers jours, du plus ancien au plus récent.")
    derniere_prediction_le: datetime | None
    derniere_inscription_le: datetime | None

    model_config = {"populate_by_name": True, "serialize_by_alias": True}


class StatistiquesPlateforme(BaseModel):
    source: SourcePlateforme
    avertissement: str
    genere_le: datetime
    comptes: StatistiquesComptes
    predictions: StatistiquesPredictions
    niveaux_utilisateurs: NiveauxUtilisateurs
    activite: Activite
