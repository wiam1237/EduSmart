"""Recommandations enregistrées avec chaque prédiction.

Révision : 0002
Précédente : 0001
Créée le : 2026-12-04

- predictions.recommandations : sortie du moteur de recommandations
  (src/recommendations/engine.py) au moment de la prédiction. Colonne JSON générique,
  nullable : les prédictions enregistrées avant cette migration restent valides (NULL).
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("predictions") as batch:
        batch.add_column(sa.Column("recommandations", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("predictions") as batch:
        batch.drop_column("recommandations")
