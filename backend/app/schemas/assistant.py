"""Contrat de l'assistant : une question, une réponse ancrée sur des sources citées."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class QuestionAssistant(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    prediction_id: int | None = Field(
        default=None,
        ge=1,
        description="Prédiction du compte connecté à expliquer. Sinon, la plus récente.",
    )

    @field_validator("question")
    @classmethod
    def question_non_vide(cls, valeur: str) -> str:
        texte = valeur.strip()
        if not texte:
            raise ValueError("Question vide.")
        return texte


class SourceCitee(BaseModel):
    type: Literal["prediction", "jeu_kaggle", "jeu_importe", "historique_personnel"]
    description: str


class ReponseAssistant(BaseModel):
    capacite: Literal[
        "questions_productivite",
        "explication_prediction_individuelle",
        "interpretation_indicateurs",
        "exploitation_shap",
        "conseils_personnalises",
    ]
    reponse: str
    sources: list[SourceCitee]
    donnees_manquantes: list[str] = Field(
        description="Vide si la réponse cite des résultats stockés. Sinon, ce qui manquait."
    )
    avertissement: str
