"""Contrats de la simulation « et si… » (sans enregistrement)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.prediction import Niveau


class SimulationEntree(BaseModel):
    """Point de départ (une prédiction enregistrée ou une saisie complète) et valeurs modifiées.

    Les valeurs ne sont pas typées ici : comme pour ``POST /api/predictions``, la validation
    est celle du modèle, avec un message par champ (422).
    """

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"prediction_id": 1, "modifications": {"sleep_hours": 8, "phone_usage_hours": 2}}]},
    )

    prediction_id: int | None = Field(None, description="Prédiction de l'utilisateur connecté servant de départ.")
    base: dict[str, Any] | None = Field(None, description="Ou une saisie complète (les six champs).")
    modifications: dict[str, Any] = Field(default_factory=dict, description="Champs modifiés et leur nouvelle valeur.")

    @model_validator(mode="after")
    def _un_seul_depart(self) -> SimulationEntree:
        if (self.prediction_id is None) == (self.base is None):
            raise ValueError("Indiquer soit prediction_id, soit base (saisie complète), mais pas les deux.")
        return self


class Variation(BaseModel):
    variable: str
    libelle: str
    unite: str
    valeur_initiale: float
    valeur_simulee: float
    effet_estime: float = Field(description="Coefficient × écart, en points de score.")


class SimulationSortie(BaseModel):
    prediction_id: int | None
    score_initial: float
    score_simule: float
    ecart: float = Field(description="Score simulé moins score initial (scores bornés à [0 ; 100]).")
    niveau_initial: Niveau
    niveau_simule: Niveau
    variations: list[Variation] = Field(description="Champs réellement modifiés, effet absolu décroissant.")
    avertissements: list[str] = Field(description="Valeurs simulées hors plage saine ou au-delà de 24 h.")
    mention: str
