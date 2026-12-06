"""Réinitialisation du mot de passe : demande, confirmation, réinitialisation forcée par l'administrateur."""

import re
from datetime import datetime, timedelta, timezone

import pytest
from conftest import MOT_DE_PASSE

from app.core.config import settings
from app.core.roles import UserRole
from app.models.jeton_reinitialisation import JetonReinitialisation
from app.services import reinitialisation

NOUVEAU = "nouveau-mot-de-passe-1"
DEMANDE = "/api/auth/password-reset/request"
CONFIRMATION = "/api/auth/password-reset/confirm"


@pytest.fixture
def journaux(caplog, monkeypatch):
    """Journaux de la réinitialisation, même si une migration a coupé les journaux existants."""
    monkeypatch.setattr(reinitialisation.logger, "disabled", False)
    monkeypatch.setattr(settings, "environment", "development")
    caplog.set_level("INFO", logger="pfa.reinitialisation")
    return caplog


def _jeton_du_lien(journaux) -> str:
    liens = re.findall(r"jeton=([A-Za-z0-9_\-%]+)", journaux.text)
    assert liens, "aucun lien dans les journaux"
    return liens[-1]


def _connexion(client, email: str, mot_de_passe: str):
    return client.post("/api/auth/login", data={"username": email, "password": mot_de_passe})


def test_demande_puis_confirmation(client, creer_compte, journaux, session_factory) -> None:
    creer_compte("alice@exemple.fr")
    reponse = client.post(DEMANDE, json={"email": "Alice@Exemple.fr"})
    assert reponse.status_code == 202
    assert "Si un compte actif correspond" in reponse.json()["message"]
    jeton = _jeton_du_lien(journaux)
    assert f"{settings.frontend_url}/reinitialiser-mot-de-passe?jeton=" in journaux.text

    # Seule l'empreinte est stockée.
    with session_factory() as session:
        enregistre = session.query(JetonReinitialisation).one()
        assert enregistre.jeton_hash == reinitialisation.empreinte(jeton) != jeton
        assert enregistre.origine == "utilisateur"

    reponse = client.post(CONFIRMATION, json={"jeton": jeton, "nouveau_mot_de_passe": NOUVEAU})
    assert reponse.status_code == 200
    assert _connexion(client, "alice@exemple.fr", NOUVEAU).status_code == 200
    assert _connexion(client, "alice@exemple.fr", MOT_DE_PASSE).status_code == 401


def test_reponse_identique_que_le_compte_existe_ou_non(client, creer_compte, journaux, session_factory) -> None:
    creer_compte("alice@exemple.fr")
    creer_compte("inactif@exemple.fr", actif=False)
    reponses = [client.post(DEMANDE, json={"email": email})
                for email in ("alice@exemple.fr", "inconnu@exemple.fr", "inactif@exemple.fr")]
    assert {r.status_code for r in reponses} == {202}
    assert reponses[0].json() == reponses[1].json() == reponses[2].json()
    with session_factory() as session:  # un seul jeton : celui du compte actif
        assert session.query(JetonReinitialisation).count() == 1
    assert "inconnu@exemple.fr" not in journaux.text


def test_jeton_a_usage_unique(client, creer_compte, journaux) -> None:
    creer_compte("alice@exemple.fr")
    client.post(DEMANDE, json={"email": "alice@exemple.fr"})
    jeton = _jeton_du_lien(journaux)
    assert client.post(CONFIRMATION, json={"jeton": jeton, "nouveau_mot_de_passe": NOUVEAU}).status_code == 200
    seconde = client.post(CONFIRMATION, json={"jeton": jeton, "nouveau_mot_de_passe": "encore-un-autre-1"})
    assert seconde.status_code == 400
    assert seconde.json()["detail"] == reinitialisation.MESSAGE_JETON_INVALIDE
    assert _connexion(client, "alice@exemple.fr", NOUVEAU).status_code == 200


def test_jeton_expire_refuse(client, creer_compte, journaux, session_factory) -> None:
    creer_compte("alice@exemple.fr")
    client.post(DEMANDE, json={"email": "alice@exemple.fr"})
    jeton = _jeton_du_lien(journaux)
    with session_factory() as session:
        session.query(JetonReinitialisation).one().expire_le = datetime.now(timezone.utc) - timedelta(seconds=1)
        session.commit()
    assert client.post(CONFIRMATION, json={"jeton": jeton, "nouveau_mot_de_passe": NOUVEAU}).status_code == 400
    assert _connexion(client, "alice@exemple.fr", MOT_DE_PASSE).status_code == 200


def test_duree_courte(client, creer_compte, journaux, session_factory) -> None:
    creer_compte("alice@exemple.fr")
    client.post(DEMANDE, json={"email": "alice@exemple.fr"})
    with session_factory() as session:
        jeton = session.query(JetonReinitialisation).one()
        duree = jeton.expire_le - jeton.cree_le
    assert duree == timedelta(minutes=settings.password_reset_expire_minutes) == timedelta(minutes=30)


def test_nouvelle_demande_invalide_l_ancien_lien(client, creer_compte, journaux) -> None:
    creer_compte("alice@exemple.fr")
    client.post(DEMANDE, json={"email": "alice@exemple.fr"})
    premier = _jeton_du_lien(journaux)
    client.post(DEMANDE, json={"email": "alice@exemple.fr"})
    second = _jeton_du_lien(journaux)
    assert premier != second
    assert client.post(CONFIRMATION, json={"jeton": premier, "nouveau_mot_de_passe": NOUVEAU}).status_code == 400
    assert client.post(CONFIRMATION, json={"jeton": second, "nouveau_mot_de_passe": NOUVEAU}).status_code == 200


@pytest.mark.parametrize("jeton", ["inconnu", "x" * 43])
def test_jeton_inconnu_refuse(client, jeton) -> None:
    reponse = client.post(CONFIRMATION, json={"jeton": jeton, "nouveau_mot_de_passe": NOUVEAU})
    assert reponse.status_code == 400


def test_nouveau_mot_de_passe_trop_court_sans_echo(client, creer_compte, journaux) -> None:
    creer_compte("alice@exemple.fr")
    client.post(DEMANDE, json={"email": "alice@exemple.fr"})
    jeton = _jeton_du_lien(journaux)
    reponse = client.post(CONFIRMATION, json={"jeton": jeton, "nouveau_mot_de_passe": "court"})
    assert reponse.status_code == 422
    assert "court" not in reponse.text.replace("trop court", "") and jeton not in reponse.text
    # Le jeton n'a pas été consommé par l'essai refusé.
    assert client.post(CONFIRMATION, json={"jeton": jeton, "nouveau_mot_de_passe": NOUVEAU}).status_code == 200


def test_sessions_ouvertes_fermees_apres_reinitialisation(client, creer_compte, entetes, journaux) -> None:
    creer_compte("alice@exemple.fr")
    ancienne_session = entetes("alice@exemple.fr")
    assert client.get("/api/users/me", headers=ancienne_session).status_code == 200
    client.post(DEMANDE, json={"email": "alice@exemple.fr"})
    client.post(CONFIRMATION, json={"jeton": _jeton_du_lien(journaux), "nouveau_mot_de_passe": NOUVEAU})
    assert client.get("/api/users/me", headers=ancienne_session).status_code == 401
    nouvelle = entetes("alice@exemple.fr", NOUVEAU)
    assert client.get("/api/users/me", headers=nouvelle).status_code == 200


def test_lien_jamais_journalise_hors_developpement(client, creer_compte, journaux, monkeypatch, session_factory) -> None:
    monkeypatch.setattr(settings, "environment", "production")
    creer_compte("alice@exemple.fr")
    assert client.post(DEMANDE, json={"email": "alice@exemple.fr"}).status_code == 202
    assert "jeton=" not in journaux.text
    assert "aucun service d'email" in journaux.text
    with session_factory() as session:
        assert session.query(JetonReinitialisation).count() == 1


# --- Réinitialisation forcée par un administrateur -------------------------------------------


@pytest.fixture
def admin(creer_compte, entetes):
    creer_compte("admin@exemple.fr", role=UserRole.ADMIN)
    return entetes("admin@exemple.fr")


def test_reinitialisation_forcee(client, creer_compte, entetes, admin, journaux, session_factory) -> None:
    alice = creer_compte("alice@exemple.fr")
    session_alice = entetes("alice@exemple.fr")
    reponse = client.post(f"/api/admin/users/{alice.id}/password-reset", headers=admin)
    assert reponse.status_code == 200
    corps = reponse.json()
    assert "jeton" not in corps and "lien" not in corps  # le lien n'est pas renvoyé
    assert "expire_le" in corps

    # Ancien mot de passe et session ouverte : refusés.
    assert _connexion(client, "alice@exemple.fr", MOT_DE_PASSE).status_code == 401
    assert client.get("/api/users/me", headers=session_alice).status_code == 401
    # Le lien des journaux (développement) permet de choisir un nouveau mot de passe.
    jeton = _jeton_du_lien(journaux)
    assert client.post(CONFIRMATION, json={"jeton": jeton, "nouveau_mot_de_passe": NOUVEAU}).status_code == 200
    assert _connexion(client, "alice@exemple.fr", NOUVEAU).status_code == 200
    with session_factory() as session:
        jeton_enregistre = session.query(JetonReinitialisation).one()
        assert jeton_enregistre.origine == "administrateur"
        assert jeton_enregistre.expire_le - jeton_enregistre.cree_le == timedelta(
            minutes=settings.password_reset_admin_expire_minutes)
    # La session de l'administrateur n'est pas touchée.
    assert client.get("/api/admin/users", headers=admin).status_code == 200


def test_reinitialisation_forcee_droits(client, creer_compte, entetes, admin) -> None:
    alice = creer_compte("alice@exemple.fr")
    creer_compte("bruno@exemple.fr")
    chemin = f"/api/admin/users/{alice.id}/password-reset"
    assert client.post(chemin).status_code == 401
    assert client.post(chemin, headers=entetes("bruno@exemple.fr")).status_code == 403
    assert client.post("/api/admin/users/999999/password-reset", headers=admin).status_code == 404


def test_reinitialisation_forcee_de_son_propre_compte_refusee(client, admin) -> None:
    moi = client.get("/api/auth/me", headers=admin).json()["id"]
    reponse = client.post(f"/api/admin/users/{moi}/password-reset", headers=admin)
    assert reponse.status_code == 400
    assert client.get("/api/auth/me", headers=admin).status_code == 200


def test_jetons_supprimes_avec_le_compte(client, creer_compte, admin, journaux, session_factory) -> None:
    alice = creer_compte("alice@exemple.fr")
    client.post(DEMANDE, json={"email": "alice@exemple.fr"})
    assert client.delete(f"/api/admin/users/{alice.id}", headers=admin).status_code == 204
    with session_factory() as session:
        assert session.query(JetonReinitialisation).count() == 0


def test_routes_documentees() -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        chemins = client.get("/openapi.json").json()["paths"]
    assert {DEMANDE, CONFIRMATION, "/api/admin/users/{utilisateur_id}/password-reset"} <= set(chemins)
