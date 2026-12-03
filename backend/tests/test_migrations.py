"""Migrations Alembic : schéma identique aux modèles (SQLite) et intégration PostgreSQL.

Le test PostgreSQL vise la base de DATABASE_URL (pfa-postgres, port 5436 sur le poste de
développement). Il est ignoré si elle ne répond pas, et ne laisse aucune donnée :
tout se passe dans une transaction annulée.
"""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.roles import UserRole
from app.core.security import hacher_mot_de_passe
from app.models import Prediction, Utilisateur

BACKEND = Path(__file__).resolve().parents[1]
TABLES = {"utilisateurs", "predictions"}


def _config(url: str) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.attributes["url"] = url
    return config


def test_migration_sqlite_identique_aux_modeles_et_reversible(tmp_path) -> None:
    url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    config = _config(url)
    command.upgrade(config, "head")
    assert TABLES <= set(inspect(create_engine(url)).get_table_names())
    command.check(config)  # lève une erreur si les modèles et la migration divergent
    command.downgrade(config, "base")
    assert not TABLES & set(inspect(create_engine(url)).get_table_names())


def _base_postgres_joignable() -> bool:
    url = make_url(settings.database_url)
    if not url.drivername.startswith("postgresql"):
        return False
    try:
        with create_engine(url, connect_args={"connect_timeout": 3}).connect() as connexion:
            connexion.execute(text("SELECT 1"))
    except Exception:
        return False
    return True


postgres = pytest.mark.skipif(
    not _base_postgres_joignable(),
    reason="PostgreSQL d'EduSmart (DATABASE_URL) injoignable : docker compose up postgres -d",
)


@postgres
def test_postgres_a_jour_et_cascade() -> None:
    moteur = create_engine(settings.database_url)
    tete = ScriptDirectory.from_config(_config(settings.database_url)).get_current_head()
    with moteur.connect() as connexion:
        version = connexion.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert version == tete, "Base en retard : python -m alembic upgrade head"
        assert TABLES <= set(inspect(connexion).get_table_names())
        colonnes = {c["name"]: c for c in inspect(connexion).get_columns("predictions")}
        assert type(colonnes["explication"]["type"]).__name__ == "JSON"

    with moteur.connect() as connexion:
        transaction = connexion.begin()
        try:
            with Session(bind=connexion, join_transaction_mode="create_savepoint") as session:
                compte = Utilisateur(email="Integration-Test@Exemple.fr", mot_de_passe_hash=hacher_mot_de_passe("x" * 12),
                                     nom_complet="Test d'intégration", role=UserRole.STUDENT)
                session.add(compte)
                session.flush()
                assert compte.email == "integration-test@exemple.fr"
                assert compte.cree_le is not None
                session.add(Prediction(
                    utilisateur_id=compte.id, study_hours_per_day=4, focus_score=70, sleep_hours=7.5,
                    phone_usage_hours=3, stress_level=4, attendance_percentage=85, score_brut=58.5,
                    score=58.51, score_borne=False, explication={"contributions": [{"variable": "x"}]},
                    version_modele="0" * 64,
                ))
                session.flush()
                # Rôle stocké en texte, JSON relu tel quel.
                role = connexion.execute(text("SELECT role FROM utilisateurs WHERE id = :i"), {"i": compte.id}).scalar_one()
                assert role == "etudiant"
                # ON DELETE CASCADE appliqué par PostgreSQL.
                connexion.execute(text("DELETE FROM utilisateurs WHERE id = :i"), {"i": compte.id})
                restantes = connexion.execute(
                    text("SELECT count(*) FROM predictions WHERE utilisateur_id = :i"), {"i": compte.id}
                ).scalar_one()
                assert restantes == 0
        finally:
            transaction.rollback()
