"""Profil de l'utilisateur connecté (/api/users/me), isolation des comptes et suppression en cascade."""

import pytest
from sqlalchemy import func, select

from app.core.roles import UserRole
from app.models import Prediction, Utilisateur
from app.services.comptes import MESSAGE_DERNIER_ADMIN
from conftest import MOT_DE_PASSE

NOUVEAU = "nouveau-mot-de-passe-2"


@pytest.fixture
def alice(creer_compte):
    return creer_compte("alice@exemple.fr", nom_complet="Alice")


def _prediction(utilisateur_id: int) -> Prediction:
    return Prediction(
        utilisateur_id=utilisateur_id,
        study_hours_per_day=4.0, focus_score=70.0, sleep_hours=7.5,
        phone_usage_hours=3.0, stress_level=4.0, attendance_percentage=85.0,
        score_brut=58.5, score=58.51, score_borne=False,
        explication={"valeur_de_base": 50.3, "contributions": []},
        version_modele="0" * 64,
    )


def test_consulter_son_profil(client, alice, entetes) -> None:
    reponse = client.get("/api/users/me", headers=entetes("alice@exemple.fr"))
    assert reponse.status_code == 200 and reponse.json()["id"] == alice.id


def test_profil_sans_jeton(client) -> None:
    for methode, chemin in [("get", "/api/users/me"), ("patch", "/api/users/me"),
                            ("post", "/api/users/me/password"), ("delete", "/api/users/me")]:
        assert getattr(client, methode)(chemin).status_code == 401


def test_modifier_son_nom(client, alice, entetes, db) -> None:
    en_tetes = entetes("alice@exemple.fr")
    reponse = client.patch("/api/users/me", json={"nom_complet": "  Alice   Durand "}, headers=en_tetes)
    assert reponse.status_code == 200 and reponse.json()["nom_complet"] == "Alice Durand"
    assert db.get(Utilisateur, alice.id).nom_complet == "Alice Durand"
    # Seul le nom est modifiable : ni l'email, ni le rôle, ni l'état.
    for champ in ({"role": "administrateur"}, {"email": "x@exemple.fr"}, {"actif": False}):
        assert client.patch("/api/users/me", json={"nom_complet": "A", **champ}, headers=en_tetes).status_code == 422
    assert client.patch("/api/users/me", json={"nom_complet": "  "}, headers=en_tetes).status_code == 422


def test_changer_son_mot_de_passe(client, alice, entetes) -> None:
    en_tetes = entetes("alice@exemple.fr")
    reponse = client.post("/api/users/me/password",
                          json={"ancien_mot_de_passe": MOT_DE_PASSE, "nouveau_mot_de_passe": NOUVEAU}, headers=en_tetes)
    assert reponse.status_code == 204
    connexion = lambda mdp: client.post("/api/auth/login", data={"username": "alice@exemple.fr", "password": mdp})
    assert connexion(MOT_DE_PASSE).status_code == 401
    assert connexion(NOUVEAU).status_code == 200


def test_changement_refuse_sans_le_bon_ancien_mot_de_passe(client, alice, entetes) -> None:
    en_tetes = entetes("alice@exemple.fr")
    mauvais = client.post("/api/users/me/password",
                          json={"ancien_mot_de_passe": "faux-ancien", "nouveau_mot_de_passe": NOUVEAU}, headers=en_tetes)
    assert mauvais.status_code == 400 and mauvais.json()["detail"] == "L'ancien mot de passe est incorrect."
    sans_ancien = client.post("/api/users/me/password", json={"nouveau_mot_de_passe": NOUVEAU}, headers=en_tetes)
    assert sans_ancien.status_code == 422
    trop_court = client.post("/api/users/me/password",
                             json={"ancien_mot_de_passe": MOT_DE_PASSE, "nouveau_mot_de_passe": "court"}, headers=en_tetes)
    assert trop_court.status_code == 422
    assert client.post("/api/auth/login", data={"username": "alice@exemple.fr", "password": MOT_DE_PASSE}).status_code == 200


def test_supprimer_son_compte_supprime_ses_predictions_en_cascade(client, alice, creer_compte, entetes, db) -> None:
    bob = creer_compte("bob@exemple.fr")
    db.add_all([_prediction(alice.id), _prediction(alice.id), _prediction(bob.id)])
    db.commit()
    en_tetes = entetes("alice@exemple.fr")
    assert client.delete("/api/users/me", headers=en_tetes).status_code == 204
    db.expire_all()
    assert db.get(Utilisateur, alice.id) is None
    compte = lambda uid: db.scalar(select(func.count()).select_from(Prediction).where(Prediction.utilisateur_id == uid))
    assert compte(alice.id) == 0 and compte(bob.id) == 1
    # Le jeton du compte supprimé ne vaut plus rien.
    assert client.get("/api/users/me", headers=en_tetes).status_code == 401


def test_cascade_aussi_au_niveau_de_la_base(alice, creer_compte, db) -> None:
    """ON DELETE CASCADE de la clé étrangère, sans passer par l'ORM."""
    db.add(_prediction(alice.id))
    db.commit()
    db.execute(Utilisateur.__table__.delete().where(Utilisateur.id == alice.id))
    db.commit()
    assert db.scalar(select(func.count()).select_from(Prediction)) == 0


def test_dernier_admin_ne_peut_pas_supprimer_son_propre_compte(client, creer_compte, entetes) -> None:
    creer_compte("admin@exemple.fr", role=UserRole.ADMIN)
    reponse = client.delete("/api/users/me", headers=entetes("admin@exemple.fr"))
    assert reponse.status_code == 409 and reponse.json()["detail"] == MESSAGE_DERNIER_ADMIN


def test_un_etudiant_ne_peut_ni_lire_ni_modifier_un_autre_compte(client, alice, creer_compte, entetes, db) -> None:
    bob = creer_compte("bob@exemple.fr", nom_complet="Bob")
    en_tetes = entetes("alice@exemple.fr")
    # Aucune route de profil ne prend d'identifiant ; les routes avec identifiant sont réservées aux admins.
    assert client.get(f"/api/admin/users/{bob.id}", headers=en_tetes).status_code == 403
    assert client.patch(f"/api/admin/users/{bob.id}", json={"actif": False}, headers=en_tetes).status_code == 403
    assert client.delete(f"/api/admin/users/{bob.id}", headers=en_tetes).status_code == 403
    assert client.get(f"/api/users/{bob.id}", headers=en_tetes).status_code in {404, 405}
    assert client.patch("/api/users/me", json={"nom_complet": "Pirate"}, headers=en_tetes).json()["id"] == alice.id
    db.expire_all()
    bob_relu = db.get(Utilisateur, bob.id)
    assert (bob_relu.nom_complet, bob_relu.actif) == ("Bob", True)


def test_aucune_reponse_ne_contient_le_hash(client, creer_compte, entetes) -> None:
    """Parcourt toutes les routes de comptes et vérifie l'absence du hash et du mot de passe."""
    admin = creer_compte("admin@exemple.fr", role=UserRole.ADMIN)
    inscription = client.post("/api/auth/register",
                              json={"email": "carla@exemple.fr", "mot_de_passe": MOT_DE_PASSE, "nom_complet": "Carla"})
    carla_id = inscription.json()["id"]
    e_admin, e_carla = entetes("admin@exemple.fr"), entetes("carla@exemple.fr")
    reponses = [
        inscription,
        client.post("/api/auth/register", json={"email": "carla@exemple.fr", "mot_de_passe": MOT_DE_PASSE, "nom_complet": "C"}),
        client.post("/api/auth/register", json={"email": "x@exemple.fr", "mot_de_passe": "court", "nom_complet": "C"}),
        client.post("/api/auth/login", data={"username": "carla@exemple.fr", "password": MOT_DE_PASSE}),
        client.post("/api/auth/login", data={"username": "carla@exemple.fr", "password": "faux-mot-de-passe"}),
        client.get("/api/auth/me", headers=e_carla),
        client.get("/api/users/me", headers=e_carla),
        client.patch("/api/users/me", json={"nom_complet": "Carla B"}, headers=e_carla),
        client.post("/api/users/me/password", json={"ancien_mot_de_passe": "faux", "nouveau_mot_de_passe": NOUVEAU}, headers=e_carla),
        client.get("/api/admin/users", headers=e_admin),
        client.get(f"/api/admin/users/{carla_id}", headers=e_admin),
        client.patch(f"/api/admin/users/{carla_id}", json={"role": "administrateur"}, headers=e_admin),
        client.patch(f"/api/admin/users/{admin.id}", json={"actif": True}, headers=e_admin),
    ]
    for reponse in reponses:
        texte = reponse.text
        assert "argon2" not in texte and "mot_de_passe_hash" not in texte, reponse.request.url
        assert MOT_DE_PASSE not in texte and "faux-mot-de-passe" not in texte, reponse.request.url


def test_un_mot_de_passe_refuse_n_est_pas_renvoye_en_clair(client, alice, entetes) -> None:
    """Les erreurs 422 ne recopient pas la valeur reçue (FastAPI le fait par défaut)."""
    secret = "Zx9!kq7"  # 7 caractères : refusé
    reponses = [
        client.post("/api/auth/register", json={"email": "d@exemple.fr", "mot_de_passe": secret, "nom_complet": "D"}),
        client.post("/api/users/me/password", json={"ancien_mot_de_passe": MOT_DE_PASSE, "nouveau_mot_de_passe": secret},
                    headers=entetes("alice@exemple.fr")),
    ]
    for reponse in reponses:
        assert reponse.status_code == 422
        assert secret not in reponse.text
        erreur = reponse.json()["detail"][0]
        assert set(erreur) == {"loc", "msg", "type"}
        assert erreur["msg"] == "le mot de passe doit contenir au moins 8 caractères"
