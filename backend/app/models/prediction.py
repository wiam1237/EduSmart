"""Historique des prédictions faites par les utilisateurs de la plateforme.

Ces lignes viennent des formulaires des utilisateurs : elles restent séparées du jeu
Kaggle (data/raw, data/processed), qui ne sert qu'à entraîner et évaluer le modèle.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.utilisateur import maintenant

if TYPE_CHECKING:
    from app.models.utilisateur import Utilisateur

# Les six variables du modèle final, dans l'ordre de models/modele_final.json.
VARIABLES_SAISIES = (
    "study_hours_per_day",
    "focus_score",
    "sleep_hours",
    "phone_usage_hours",
    "stress_level",
    "attendance_percentage",
)


class Prediction(Base):
    """Une prédiction : saisie, score brut et affiché, explication SHAP, recommandations et version du modèle."""

    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(
        ForeignKey("utilisateurs.id", ondelete="CASCADE"), index=True
    )
    cree_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=maintenant, server_default=func.now(), index=True
    )

    # Valeurs saisies (noms des variables du modèle).
    study_hours_per_day: Mapped[float] = mapped_column(Float)
    focus_score: Mapped[float] = mapped_column(Float)
    sleep_hours: Mapped[float] = mapped_column(Float)
    phone_usage_hours: Mapped[float] = mapped_column(Float)
    stress_level: Mapped[float] = mapped_column(Float)
    attendance_percentage: Mapped[float] = mapped_column(Float)

    score_brut: Mapped[float] = mapped_column(Float)
    score: Mapped[float] = mapped_column(Float)  # borné à [0 ; 100], arrondi au centième
    score_borne: Mapped[bool] = mapped_column(Boolean, default=False)
    # JSON générique (pas JSONB) : même type sur PostgreSQL et sur SQLite pour les tests.
    explication: Mapped[dict[str, Any]] = mapped_column(JSON)
    # Sortie du moteur de recommandations (migration 0002). NULL pour les prédictions
    # enregistrées avant : elles restent lisibles, les recommandations sont alors recalculées.
    recommandations: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # Empreinte SHA-256 de models/modele_final.json au moment de la prédiction.
    version_modele: Mapped[str] = mapped_column(String(64))

    utilisateur: Mapped[Utilisateur] = relationship(back_populates="predictions")

    @property
    def saisie(self) -> dict[str, float]:
        return {v: getattr(self, v) for v in VARIABLES_SAISIES}

    def __repr__(self) -> str:
        return f"Prediction(id={self.id!r}, utilisateur_id={self.utilisateur_id!r}, score={self.score!r})"
