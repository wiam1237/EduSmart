"""Base déclarative SQLAlchemy, partagée par les modèles de app/models/.

La convention de nommage donne des noms stables aux contraintes et index : Alembic
peut alors les retrouver et les supprimer de la même façon sur PostgreSQL et SQLite.
"""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

CONVENTION_DE_NOMMAGE = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=CONVENTION_DE_NOMMAGE)
