"""Compte utilisateur : administrateur ou étudiant."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.core.roles import UserRole
from app.database.base import Base

if TYPE_CHECKING:
    from app.models.jeton_reinitialisation import JetonReinitialisation
    from app.models.prediction import Prediction

LONGUEUR_EMAIL = 320  # 64 (partie locale) + 1 + 255 (domaine)
LONGUEUR_NOM = 120


def maintenant() -> datetime:
    """Date et heure courantes en UTC (avec fuseau)."""
    return datetime.now(timezone.utc)


class Utilisateur(Base):
    """Compte de la plateforme. Le mot de passe n'est stocké que sous forme de hash argon2."""

    __tablename__ = "utilisateurs"
    __table_args__ = (
        # L'unicité porte sur l'email en minuscules : « A@x.fr » et « a@x.fr » sont le même compte.
        CheckConstraint("email = lower(email)", name="email_minuscules"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(LONGUEUR_EMAIL), unique=True, index=True)
    mot_de_passe_hash: Mapped[str] = mapped_column(String(255))
    nom_complet: Mapped[str] = mapped_column(String(LONGUEUR_NOM))
    role: Mapped[UserRole] = mapped_column(
        # Stocke la valeur (« etudiant ») et non le nom Python (« STUDENT ») ; type VARCHAR portable.
        Enum(
            UserRole,
            name="role_utilisateur",
            native_enum=False,
            length=20,
            validate_strings=True,
            values_callable=lambda roles: [r.value for r in roles],
        ),
        default=UserRole.STUDENT,
    )
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    cree_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=maintenant, server_default=func.now()
    )
    mis_a_jour_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=maintenant, onupdate=maintenant, server_default=func.now()
    )

    # Dernière réinitialisation du mot de passe (migration 0003) : les jetons de connexion
    # émis avant cette date sont refusés, ce qui ferme les sessions ouvertes.
    mot_de_passe_modifie_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    predictions: Mapped[list[Prediction]] = relationship(
        back_populates="utilisateur",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Prediction.cree_le.desc()",
    )
    jetons_reinitialisation: Mapped[list[JetonReinitialisation]] = relationship(
        back_populates="utilisateur", cascade="all, delete-orphan", passive_deletes=True
    )

    @validates("email")
    def _normaliser_email(self, _cle: str, email: str) -> str:
        return email.strip().lower()

    @property
    def est_admin(self) -> bool:
        return self.role == UserRole.ADMIN

    def __repr__(self) -> str:  # jamais le hash
        return f"Utilisateur(id={self.id!r}, email={self.email!r}, role={self.role!r}, actif={self.actif!r})"
