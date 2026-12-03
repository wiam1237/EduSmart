"""Session SQLAlchemy et contrôle de disponibilité de PostgreSQL."""

import logging
from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

logger = logging.getLogger("pfa.database")


def activer_cles_etrangeres_sqlite(moteur: Engine) -> None:
    """SQLite n'applique ON DELETE CASCADE que si les clés étrangères sont activées par connexion."""
    if moteur.dialect.name != "sqlite":
        return

    @event.listens_for(moteur, "connect")
    def _pragma(connexion_dbapi, _enregistrement) -> None:
        curseur = connexion_dbapi.cursor()
        curseur.execute("PRAGMA foreign_keys=ON")
        curseur.close()


# Délai de connexion court : /api/health doit répondre « down » vite si PostgreSQL est arrêté.
DELAI_CONNEXION_S = 5
_options_connexion = (
    {"connect_timeout": DELAI_CONNEXION_S} if settings.database_url.startswith("postgresql") else {}
)
engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=_options_connexion)
activer_cles_etrangeres_sqlite(engine)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database() -> str:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning(
            "PostgreSQL indisponible lors du contrôle de santé (%s).",
            exc.__class__.__name__,
        )
        return "down"
    return "up"
