"""Trace des imports de jeu de données (train.csv) par un administrateur.

Chaque envoi est tracé, accepté ou refusé : qui (``administrateur_id`` et l'email, conservé
même si le compte est supprimé), quand, quel fichier (nom, taille, empreinte SHA-256),
le résultat (``statut`` et ``rapport`` de validation) et, si le pipeline a été relancé sur
ce fichier, la date et le résumé du recalcul.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.utilisateur import maintenant

STATUT_VALIDE = "valide"
STATUT_REFUSE = "refuse"


class ImportDonnees(Base):
    __tablename__ = "imports_donnees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    administrateur_id: Mapped[int | None] = mapped_column(
        ForeignKey("utilisateurs.id", ondelete="SET NULL"), index=True, nullable=True
    )
    administrateur_email: Mapped[str] = mapped_column(String(255))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant, server_default=func.now())
    nom_fichier: Mapped[str] = mapped_column(String(255))
    taille_octets: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    lignes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # « valide » (fichier stocké) ou « refuse » (rien n'est stocké, seul le rapport reste).
    statut: Mapped[str] = mapped_column(String(10))
    rapport: Mapped[dict[str, Any]] = mapped_column(JSON)
    # Dossier du fichier validé, relatif à la racine du dépôt (data/imports/0001).
    dossier: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recalcule_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recalcul: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    def __repr__(self) -> str:
        return f"ImportDonnees(id={self.id!r}, statut={self.statut!r}, lignes={self.lignes!r})"
