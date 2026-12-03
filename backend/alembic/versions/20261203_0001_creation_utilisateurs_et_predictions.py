"""Création des tables utilisateurs et predictions.

Révision : 0001
Précédente : aucune
Créée le : 2026-12-03

- utilisateurs : comptes administrateur et étudiant, email unique en minuscules,
  mot de passe haché (argon2), rôle stocké en texte (« administrateur » / « etudiant »).
- predictions : historique des prédictions des utilisateurs, supprimé en cascade avec
  le compte. Séparé du jeu Kaggle.
Types portables (JSON générique, rôle en VARCHAR) : même schéma sur PostgreSQL et SQLite.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "utilisateurs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("mot_de_passe_hash", sa.String(length=255), nullable=False),
        sa.Column("nom_complet", sa.String(length=120), nullable=False),
        sa.Column(
            "role",
            sa.Enum("administrateur", "etudiant", name="role_utilisateur", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column("actif", sa.Boolean(), nullable=False),
        sa.Column("cree_le", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("mis_a_jour_le", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_utilisateurs_email_minuscules")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_utilisateurs")),
    )
    with op.batch_alter_table("utilisateurs", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_utilisateurs_email"), ["email"], unique=True)

    op.create_table(
        "predictions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("utilisateur_id", sa.Integer(), nullable=False),
        sa.Column("cree_le", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("study_hours_per_day", sa.Float(), nullable=False),
        sa.Column("focus_score", sa.Float(), nullable=False),
        sa.Column("sleep_hours", sa.Float(), nullable=False),
        sa.Column("phone_usage_hours", sa.Float(), nullable=False),
        sa.Column("stress_level", sa.Float(), nullable=False),
        sa.Column("attendance_percentage", sa.Float(), nullable=False),
        sa.Column("score_brut", sa.Float(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("score_borne", sa.Boolean(), nullable=False),
        sa.Column("explication", sa.JSON(), nullable=False),
        sa.Column("version_modele", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(
            ["utilisateur_id"],
            ["utilisateurs.id"],
            name=op.f("fk_predictions_utilisateur_id_utilisateurs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_predictions")),
    )
    with op.batch_alter_table("predictions", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_predictions_cree_le"), ["cree_le"], unique=False)
        batch_op.create_index(batch_op.f("ix_predictions_utilisateur_id"), ["utilisateur_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("predictions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_predictions_utilisateur_id"))
        batch_op.drop_index(batch_op.f("ix_predictions_cree_le"))
    op.drop_table("predictions")

    with op.batch_alter_table("utilisateurs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_utilisateurs_email"))
    op.drop_table("utilisateurs")
