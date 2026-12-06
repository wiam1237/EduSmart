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
TABLES = {"utilisateurs", "predictions", "jetons_reinitialisation", "imports_donnees"}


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


def test_migration_0002_aller_retour_garde_les_predictions(tmp_path) -> None:
    """0001 → 0002 → 0001 → 0002 : une prédiction antérieure survit, avec recommandations NULL."""
    url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    config = _config(url)
    moteur = create_engine(url)
    command.upgrade(config, "0001")
    with moteur.begin() as connexion:
        connexion.execute(text(
            "INSERT INTO utilisateurs (email, mot_de_passe_hash, nom_complet, role, actif) "
            "VALUES ('ancien@exemple.fr', 'x', 'Ancien', 'etudiant', 1)"))
        connexion.execute(text(
            "INSERT INTO predictions (utilisateur_id, study_hours_per_day, focus_score, sleep_hours, "
            "phone_usage_hours, stress_level, attendance_percentage, score_brut, score, score_borne, "
            "explication, version_modele) VALUES (1, 4, 70, 7.5, 3, 4, 85, 58.5, 58.51, 0, '{}', :v)"),
            {"v": "0" * 64})

    def colonnes() -> set[str]:
        return {c["name"] for c in inspect(create_engine(url)).get_columns("predictions")}

    assert "recommandations" not in colonnes()
    for cible, presente in (("head", True), ("0001", False), ("head", True)):
        (command.upgrade if cible == "head" else command.downgrade)(config, cible)
        assert ("recommandations" in colonnes()) is presente
        with create_engine(url).connect() as connexion:
            assert connexion.execute(text("SELECT score FROM predictions")).scalar_one() == 58.51
    with Session(create_engine(url)) as session:
        ancienne = session.get(Prediction, 1)
        assert ancienne.recommandations is None
        assert ancienne.saisie["sleep_hours"] == 7.5
    command.check(config)


def test_migration_0003_aller_retour_garde_les_comptes(tmp_path) -> None:
    """0002 → 0003 → 0002 → 0003 : un compte antérieur survit, sans date de modification du mot de passe."""
    url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    config = _config(url)
    command.upgrade(config, "0002")
    with create_engine(url).begin() as connexion:
        connexion.execute(text(
            "INSERT INTO utilisateurs (email, mot_de_passe_hash, nom_complet, role, actif) "
            "VALUES ('ancien@exemple.fr', 'x', 'Ancien', 'etudiant', 1)"))

    def etat() -> tuple[bool, bool]:
        inspecteur = inspect(create_engine(url))
        colonnes = {c["name"] for c in inspecteur.get_columns("utilisateurs")}
        return "mot_de_passe_modifie_le" in colonnes, "jetons_reinitialisation" in inspecteur.get_table_names()

    assert etat() == (False, False)
    for cible, present in (("head", True), ("0002", False), ("head", True)):
        (command.upgrade if cible == "head" else command.downgrade)(config, cible)
        assert etat() == (present, present)
    with Session(create_engine(url)) as session:
        ancien = session.get(Utilisateur, 1)
        assert ancien.email == "ancien@exemple.fr" and ancien.mot_de_passe_modifie_le is None
    command.check(config)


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
        assert type(colonnes["recommandations"]["type"]).__name__ == "JSON"
        assert colonnes["recommandations"]["nullable"] is True
        jetons = {c["name"] for c in inspect(connexion).get_columns("jetons_reinitialisation")}
        assert {"jeton_hash", "expire_le", "utilise_le", "origine"} <= jetons
        assert "mot_de_passe_modifie_le" in {c["name"] for c in inspect(connexion).get_columns("utilisateurs")}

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
