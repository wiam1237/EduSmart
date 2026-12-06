"""Jetons de réinitialisation du mot de passe.

Le jeton envoyé à l'utilisateur n'est jamais stocké : seule son empreinte SHA-256 l'est.
Un jeton aléatoire de 256 bits n'a pas besoin d'un hachage lent (argon2) : il ne se devine pas.
Usage unique (``utilise_le``) et durée courte (``expire_le``).
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.utilisateur import maintenant

if TYPE_CHECKING:
    from app.models.utilisateur import Utilisateur

ORIGINE_UTILISATEUR = "utilisateur"
ORIGINE_ADMINISTRATEUR = "administrateur"


class JetonReinitialisation(Base):
    __tablename__ = "jetons_reinitialisation"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id", ondelete="CASCADE"), index=True)
    jeton_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # « utilisateur » (mot de passe oublié) ou « administrateur » (réinitialisation forcée).
    origine: Mapped[str] = mapped_column(String(20))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant, server_default=func.now())
    expire_le: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    utilise_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    utilisateur: Mapped[Utilisateur] = relationship(back_populates="jetons_reinitialisation")

    def __repr__(self) -> str:  # jamais l'empreinte
        return f"JetonReinitialisation(id={self.id!r}, utilisateur_id={self.utilisateur_id!r}, origine={self.origine!r})"
