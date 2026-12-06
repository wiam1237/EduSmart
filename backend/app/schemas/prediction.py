"""Contrats des prédictions : saisie du formulaire, résultat expliqué, historique, schéma du formulaire."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

_NOMBRE = {"type": "number"}


class SaisiePrediction(BaseModel):
    """Les six valeurs du formulaire.

    Les champs ne sont pas typés côté Pydantic : la validation (champ manquant ou inconnu,
    valeur non numérique, non finie ou hors bornes) est celle du modèle
    (``valider_saisie`` de ``src.machine_learning.model_store``), avec ses bornes lues
    dans ``models/modele_final.json``. Chaque champ refusé reçoit un message en français
    (422, ``loc = ["body", "<champ>"]``).
    """

    model_config = ConfigDict(
        extra="allow",
        json_schema_extra={
            "examples": [
                {
                    "study_hours_per_day": 5.5,
                    "focus_score": 70,
                    "sleep_hours": 7,
                    "phone_usage_hours": 4,
                    "stress_level": 5,
                    "attendance_percentage": 85,
                }
            ]
        },
    )

    study_hours_per_day: Any = Field(None, json_schema_extra=_NOMBRE, description="Heures d'étude par jour (h).")
    focus_score: Any = Field(None, json_schema_extra=_NOMBRE, description="Score de concentration (/100).")
    sleep_hours: Any = Field(None, json_schema_extra=_NOMBRE, description="Heures de sommeil (h).")
    phone_usage_hours: Any = Field(
        None, json_schema_extra=_NOMBRE, description="Temps d'utilisation du téléphone (h)."
    )
    stress_level: Any = Field(None, json_schema_extra=_NOMBRE, description="Niveau de stress (/10).")
    attendance_percentage: Any = Field(None, json_schema_extra=_NOMBRE, description="Taux de présence (%).")

    def valeurs_recues(self) -> dict[str, Any]:
        """Champs réellement envoyés (un champ absent reste absent, pour « champ manquant »)."""
        return self.model_dump(exclude_unset=True)


class Niveau(BaseModel):
    code: Literal["faible", "moyen", "eleve"]
    libelle: str
    seuils: dict[str, float] = Field(
        description="faible_si_inferieur_a et eleve_a_partir_de (constantes de indicators.py)."
    )


class Contribution(BaseModel):
    variable: str
    libelle: str
    unite: str
    valeur_saisie: float
    moyenne_reference: float
    contribution: float = Field(description="Points de score ajoutés (positif) ou retirés (négatif).")
    sens: Literal["augmente", "diminue", "neutre"]
    explication: str


class Bornage(BaseModel):
    applique: bool
    message: str | None


class Explication(BaseModel):
    """Explication SHAP : valeur de base + somme des contributions = score brut du modèle."""

    valeur_de_base: float
    somme_contributions: float
    unite: str
    contributions: list[Contribution] = Field(description="Triées par contribution absolue décroissante.")
    bornage: Bornage
    avertissement: str


class Recommandation(BaseModel):
    """Une recommandation : règle déclenchée, facteur, cible saine et gain estimé par le modèle."""

    regle: str = Field(description="Identifiant de la règle (src/recommendations/engine.py).")
    variable: str
    libelle: str
    unite: str
    valeur_actuelle: float
    valeur_cible: float = Field(description="Objectif dans la plage saine, atteint par un pas réaliste.")
    ecart: float
    contribution_shap_actuelle: float | None
    raison: str
    gain_estime: float = Field(description="Coefficient du modèle × écart, en points de score (exact, modèle linéaire).")
    priorite: Literal["haute", "moyenne", "basse"]
    titre: str
    conseil: str
    mention: str


class Recommandations(BaseModel):
    """Au plus trois recommandations triées par gain décroissant, et le score simulé si toutes sont appliquées."""

    recommandations: list[Recommandation]
    score_actuel: float
    score_simule: float = Field(description="Score estimé si toutes les recommandations sont appliquées, borné à [0 ; 100].")
    gain_total_estime: float
    score_brut_actuel: float
    score_brut_simule: float
    heures_recommandees: float = Field(description="Étude + sommeil + téléphone après les recommandations (≤ 24 h).")
    message: str
    avertissement: str


class PredictionResume(BaseModel):
    """Élément d'historique (sans l'explication détaillée)."""

    id: int
    cree_le: datetime
    saisie: dict[str, float]
    score: float = Field(description="Score affiché, borné à [0 ; 100] et arrondi au centième.")
    score_borne: bool
    niveau: Niveau
    version_modele: str = Field(description="Empreinte SHA-256 de models/modele_final.json.")


class PredictionSortie(PredictionResume):
    """Prédiction complète : score, niveau, explication SHAP et avertissement."""

    score_brut: float = Field(description="Sortie du modèle avant bornage.")
    explication: Explication
    recommandations: Recommandations | None = Field(
        None, description="Null pour une prédiction enregistrée avant les recommandations (voir /recommendations)."
    )
    avertissement: str


class PredictionAdminResume(PredictionResume):
    utilisateur_id: int
    utilisateur_email: str


class PagePredictions(BaseModel):
    elements: list[PredictionResume]
    total: int
    page: int
    taille: int
    pages: int


class PagePredictionsAdmin(BaseModel):
    elements: list[PredictionAdminResume]
    total: int
    page: int
    taille: int
    pages: int


class ChampFormulaire(BaseModel):
    nom: str
    libelle: str
    unite: str
    type: Literal["number"] = "number"
    minimum: float | None = Field(description="Borne valide incluse (refusé en dessous).")
    maximum: float | None = Field(description="Borne valide incluse (refusé au-dessus).")
    minimum_observe: float | None = Field(description="Plus petite valeur vue à l'entraînement.")
    maximum_observe: float | None = Field(description="Plus grande valeur vue à l'entraînement.")
    valeur_par_defaut: float | None = Field(description="Médiane de l'entraînement (pré-remplissage).")


class SchemaFormulaire(BaseModel):
    champs: list[ChampFormulaire] = Field(description="Dans l'ordre attendu par le modèle.")
    score: dict[str, float | int] = Field(description="Échelle du score : minimum, maximum, décimales.")
    niveaux: dict[str, float] = Field(description="Seuils des niveaux faible / moyen / élevé.")
    avertissement: str
    version_modele: str
