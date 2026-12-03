"""Historique des prédictions : liste paginée, consultation, suppression, vue administrateur."""

from datetime import datetime, timedelta, timezone

import pytest
from conftest import necessite_modele

from app.core.roles import UserRole
from app.models.prediction import Prediction

pytestmark = necessite_modele

SAISIE = {
    "study_hours_per_day": 5.5,
    "focus_score": 70,
    "sleep_hours": 7,
    "phone_usage_hours": 4,
    "stress_level": 5,
    "attendance_percentage": 85,
}


@pytest.fixture
def comptes(creer_compte, entetes):
    """Deux étudiants et un administrateur, avec leurs en-têtes et identifiants."""
    alice = creer_compte("alice@edusmart.fr")
    bruno = creer_compte("bruno@edusmart.fr")
    admin = creer_compte("admin@edusmart.fr", role=UserRole.ADMIN)
    return {
        "alice": (alice.id, entetes("alice@edusmart.fr")),
        "bruno": (bruno.id, entetes("bruno@edusmart.fr")),
        "admin": (admin.id, entetes("admin@edusmart.fr")),
    }


def _predire(client, en_tetes, heures: float = 5.5) -> dict:
    reponse = client.post("/api/predictions", json={**SAISIE, "study_hours_per_day": heures}, headers=en_tetes)
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def test_historique_pagine_le_plus_recent_d_abord(client, comptes, session_factory) -> None:
    _, alice = comptes["alice"]
    ids = [_predire(client, alice, heures)["id"] for heures in (1, 2, 3, 4, 5)]
    # Dates explicites, dans le désordre des identifiants : le tri suit la date.
    base = datetime(2026, 12, 1, tzinfo=timezone.utc)
    with session_factory() as session:
        for decalage, identifiant in zip((3, 1, 4, 0, 2), ids):
            session.get(Prediction, identifiant).cree_le = base + timedelta(hours=decalage)
        session.commit()
    attendu = [ids[2], ids[0], ids[4], ids[1], ids[3]]

    page1 = client.get("/api/predictions/me", params={"page": 1, "taille": 2}, headers=alice).json()
    page3 = client.get("/api/predictions/me", params={"page": 3, "taille": 2}, headers=alice).json()
    assert (page1["total"], page1["pages"], page1["page"], page1["taille"]) == (5, 3, 1, 2)
    assert [e["id"] for e in page1["elements"]] == attendu[:2]
    assert [e["id"] for e in page3["elements"]] == attendu[4:]
    tout = client.get("/api/predictions/me", params={"taille": 100}, headers=alice).json()
    assert [e["id"] for e in tout["elements"]] == attendu

    element = page1["elements"][0]
    assert set(element) == {"id", "cree_le", "saisie", "score", "score_borne", "niveau", "version_modele"}


def test_historique_vide(client, comptes) -> None:
    corps = client.get("/api/predictions/me", headers=comptes["alice"][1]).json()
    assert corps == {"elements": [], "total": 0, "page": 1, "taille": 20, "pages": 1}


@pytest.mark.parametrize("params", [{"page": 0}, {"taille": 0}, {"taille": 101}])
def test_pagination_invalide(client, comptes, params) -> None:
    assert client.get("/api/predictions/me", params=params, headers=comptes["alice"][1]).status_code == 422


def test_historiques_isoles_entre_etudiants(client, comptes) -> None:
    _, alice = comptes["alice"]
    _, bruno = comptes["bruno"]
    a = _predire(client, alice)
    _predire(client, bruno)
    _predire(client, bruno)

    assert [e["id"] for e in client.get("/api/predictions/me", headers=alice).json()["elements"]] == [a["id"]]
    assert client.get("/api/predictions/me", headers=bruno).json()["total"] == 2
    # La prédiction d'Alice n'existe pas pour Bruno : 404, comme un identifiant inconnu.
    for reponse in (client.get(f"/api/predictions/{a['id']}", headers=bruno),
                    client.delete(f"/api/predictions/{a['id']}", headers=bruno),
                    client.get("/api/predictions/999999", headers=bruno)):
        assert reponse.status_code == 404
        assert reponse.json() == {"detail": "Prédiction introuvable."}
    assert client.get(f"/api/predictions/{a['id']}", headers=alice).status_code == 200


def test_consulter_redonne_la_prediction_complete(client, comptes) -> None:
    _, alice = comptes["alice"]
    creee = _predire(client, alice)
    relue = client.get(f"/api/predictions/{creee['id']}", headers=alice).json()
    assert relue == creee


def test_supprimer(client, comptes, session_factory) -> None:
    _, alice = comptes["alice"]
    gardee, supprimee = _predire(client, alice), _predire(client, alice)
    reponse = client.delete(f"/api/predictions/{supprimee['id']}", headers=alice)
    assert reponse.status_code == 204
    assert reponse.content == b""
    assert client.get(f"/api/predictions/{supprimee['id']}", headers=alice).status_code == 404
    assert client.delete(f"/api/predictions/{supprimee['id']}", headers=alice).status_code == 404
    with session_factory() as session:
        assert [p.id for p in session.query(Prediction)] == [gardee["id"]]


def test_sans_jeton_401(client, comptes) -> None:
    identifiant = _predire(client, comptes["alice"][1])["id"]
    for reponse in (client.get("/api/predictions/me"),
                    client.get(f"/api/predictions/{identifiant}"),
                    client.delete(f"/api/predictions/{identifiant}"),
                    client.get("/api/admin/predictions")):
        assert reponse.status_code == 401


def test_admin_liste_toutes_les_predictions(client, comptes) -> None:
    alice_id, alice = comptes["alice"]
    bruno_id, bruno = comptes["bruno"]
    _, admin = comptes["admin"]
    _predire(client, alice)
    _predire(client, bruno)
    _predire(client, bruno)

    corps = client.get("/api/admin/predictions", headers=admin).json()
    assert corps["total"] == 3
    assert {(e["utilisateur_id"], e["utilisateur_email"]) for e in corps["elements"]} == {
        (alice_id, "alice@edusmart.fr"), (bruno_id, "bruno@edusmart.fr")}

    filtre = client.get("/api/admin/predictions", params={"utilisateur_id": bruno_id}, headers=admin).json()
    assert filtre["total"] == 2
    assert {e["utilisateur_id"] for e in filtre["elements"]} == {bruno_id}
    assert client.get("/api/admin/predictions", params={"utilisateur_id": 999999}, headers=admin).status_code == 404


def test_admin_predictions_interdit_aux_etudiants(client, comptes) -> None:
    reponse = client.get("/api/admin/predictions", headers=comptes["alice"][1])
    assert reponse.status_code == 403


def test_admin_ne_consulte_pas_par_la_route_personnelle(client, comptes) -> None:
    """Un administrateur voit les prédictions des autres via /admin/predictions, pas via /predictions/{id}."""
    identifiant = _predire(client, comptes["alice"][1])["id"]
    assert client.get(f"/api/predictions/{identifiant}", headers=comptes["admin"][1]).status_code == 404


def test_suppression_du_compte_supprime_l_historique(client, comptes, session_factory) -> None:
    alice_id, alice = comptes["alice"]
    _predire(client, alice)
    assert client.delete(f"/api/admin/users/{alice_id}", headers=comptes["admin"][1]).status_code == 204
    with session_factory() as session:
        assert session.query(Prediction).count() == 0
