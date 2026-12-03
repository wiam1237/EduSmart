"""Rend la racine du dépôt et le paquet backend importables pendant les tests.

Fixtures de l'API : chaque test reçoit une base SQLite en mémoire neuve (tables créées
depuis les modèles), branchée à la place de PostgreSQL par surcharge de ``get_db``.
Aucun test de l'API n'a besoin de Docker.
"""

import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"

for path in (str(ROOT), str(BACKEND)):
    if path not in sys.path:
        sys.path.insert(0, path)

MOT_DE_PASSE = "motdepasse-solide-1"

# Les tests de prédiction utilisent le vrai modèle : ignorés si models/ n'a pas été généré.
MODELE_PRESENT = all(
    (ROOT / "models" / nom).is_file()
    for nom in ("modele_final.joblib", "modele_final.json", "shap_reference.json", "shap_importance_globale.json")
)
necessite_modele = pytest.mark.skipif(
    not MODELE_PRESENT,
    reason="models/ vide : python -m src.machine_learning.model_store puis python -m src.explainability.shap_explainer",
)
DONNEES_PREPAREES = all(
    (ROOT / "data" / "processed" / nom).is_file() for nom in ("X_train.csv", "y_train.csv", "rapport_preparation.json")
)
necessite_donnees = pytest.mark.skipif(
    not DONNEES_PREPAREES or not (ROOT / "models" / "preprocesseur.joblib").is_file(),
    reason="data/processed vide : python -m src.data_processing.pipeline",
)


@pytest.fixture
def session_factory():
    """Fabrique de sessions sur une base SQLite en mémoire partagée par une seule connexion."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import app.models  # noqa: F401  (enregistre les tables)
    from app.database.base import Base
    from app.database.session import activer_cles_etrangeres_sqlite

    moteur = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    activer_cles_etrangeres_sqlite(moteur)
    Base.metadata.create_all(moteur)
    fabrique = sessionmaker(bind=moteur, autoflush=False, expire_on_commit=False)
    yield fabrique
    moteur.dispose()


@pytest.fixture
def db(session_factory) -> Iterator:
    session = session_factory()
    yield session
    session.close()


@pytest.fixture
def client(session_factory) -> Iterator:
    """Client HTTP de l'API, branché sur la base SQLite du test."""
    from fastapi.testclient import TestClient

    from app.database.session import get_db
    from app.main import app

    def _get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def creer_compte(session_factory) -> Callable:
    """Crée un compte directement en base (sans passer par l'API) et le renvoie."""
    from app.core.roles import UserRole
    from app.services.comptes import creer_utilisateur

    def _creer(
        email: str,
        role: "UserRole" = UserRole.STUDENT,
        mot_de_passe: str = MOT_DE_PASSE,
        nom_complet: str = "Compte de test",
        actif: bool = True,
    ):
        with session_factory() as session:
            utilisateur = creer_utilisateur(session, email, mot_de_passe, nom_complet, role=role)
            if not actif:
                utilisateur.actif = False
                session.commit()
            return utilisateur

    return _creer


@pytest.fixture
def entetes(client) -> Callable[[str, str], dict[str, str]]:
    """En-têtes d'authentification obtenus par la vraie route de connexion."""

    def _entetes(email: str, mot_de_passe: str = MOT_DE_PASSE) -> dict[str, str]:
        reponse = client.post("/api/auth/login", data={"username": email, "password": mot_de_passe})
        assert reponse.status_code == 200, reponse.text
        return {"Authorization": f"Bearer {reponse.json()['access_token']}"}

    return _entetes
