"""Trace des imports de jeu de données par l'administrateur.

Révision : 0004
Précédente : 0003
Créée le : 2026-12-06

- imports_donnees : un enregistrement par train.csv envoyé (accepté ou refusé) : qui
  (identifiant, mis à NULL si le compte est supprimé, et email conservé), quand, nom,
  taille et empreinte SHA-256 du fichier, statut, rapport de validation, dossier de
  stockage et résumé du recalcul des indicateurs.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "imports_donnees",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("administrateur_id", sa.Integer(), nullable=True),
        sa.Column("administrateur_email", sa.String(length=255), nullable=False),
        sa.Column("cree_le", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("nom_fichier", sa.String(length=255), nullable=False),
        sa.Column("taille_octets", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("lignes", sa.Integer(), nullable=True),
        sa.Column("statut", sa.String(length=10), nullable=False),
        sa.Column("rapport", sa.JSON(), nullable=False),
        sa.Column("dossier", sa.String(length=255), nullable=True),
        sa.Column("recalcule_le", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recalcul", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(
            ["administrateur_id"], ["utilisateurs.id"],
            name=op.f("fk_imports_donnees_administrateur_id_utilisateurs"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_imports_donnees")),
    )
    op.create_index(op.f("ix_imports_donnees_administrateur_id"), "imports_donnees", ["administrateur_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_imports_donnees_administrateur_id"), table_name="imports_donnees")
    op.drop_table("imports_donnees")
