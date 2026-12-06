"""Réinitialisation du mot de passe.

Révision : 0003
Précédente : 0002
Créée le : 2026-12-06

- jetons_reinitialisation : empreinte SHA-256 du jeton (jamais le jeton), origine
  (utilisateur ou administrateur), expiration et date d'utilisation (usage unique) ;
  supprimés en cascade avec le compte.
- utilisateurs.mot_de_passe_modifie_le : date de la dernière réinitialisation ; les jetons
  de connexion émis avant sont refusés. Nullable : comptes existants inchangés.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("utilisateurs") as batch:
        batch.add_column(sa.Column("mot_de_passe_modifie_le", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "jetons_reinitialisation",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("utilisateur_id", sa.Integer(), nullable=False),
        sa.Column("jeton_hash", sa.String(length=64), nullable=False),
        sa.Column("origine", sa.String(length=20), nullable=False),
        sa.Column("cree_le", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expire_le", sa.DateTime(timezone=True), nullable=False),
        sa.Column("utilise_le", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["utilisateur_id"], ["utilisateurs.id"],
            name=op.f("fk_jetons_reinitialisation_utilisateur_id_utilisateurs"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jetons_reinitialisation")),
        sa.UniqueConstraint("jeton_hash", name=op.f("uq_jetons_reinitialisation_jeton_hash")),
    )
    op.create_index(
        op.f("ix_jetons_reinitialisation_utilisateur_id"), "jetons_reinitialisation", ["utilisateur_id"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_jetons_reinitialisation_utilisateur_id"), table_name="jetons_reinitialisation")
    op.drop_table("jetons_reinitialisation")
    with op.batch_alter_table("utilisateurs") as batch:
        batch.drop_column("mot_de_passe_modifie_le")
