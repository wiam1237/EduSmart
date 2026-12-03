"""Environnement Alembic : base cible lue dans les settings, métadonnées de app.models."""

from logging.config import fileConfig

from sqlalchemy import create_engine, pool

from alembic import context
from app.core.config import settings
from app.database.base import Base
import app.models  # noqa: F401  (enregistre les tables dans Base.metadata)

config = context.config
if config.config_file_name is not None:
    # Sans disable_existing_loggers=False, les journaux « pfa.* » déjà créés seraient coupés.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _url() -> str:
    """URL passée par le code appelant (tests), sinon DATABASE_URL des settings."""
    return config.attributes.get("url") or settings.database_url


def run_migrations_offline() -> None:
    """Génère le SQL sans se connecter (python -m alembic upgrade head --sql)."""
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connexion = config.attributes.get("connection")
    if connexion is not None:
        _executer(connexion)
        return
    moteur = create_engine(_url(), poolclass=pool.NullPool)
    with moteur.connect() as connexion:
        _executer(connexion)


def _executer(connexion) -> None:
    # render_as_batch : les ALTER TABLE passent aussi sur SQLite.
    context.configure(connection=connexion, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
