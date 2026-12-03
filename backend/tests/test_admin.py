"""Rôles, administration des comptes (/api/admin/users) et script du premier administrateur."""

import pytest

from app.core.roles import UserRole
from app.models import Utilisateur
from app.scripts import creer_admin
from app.services.comptes import MESSAGE_DERNIER_ADMIN
from conftest import MOT_DE_PASSE

ROUTES_ADMIN = [
    ("get", "/api/admin/users", None),
    ("get", "/api/admin/users/{id}", None),
    ("patch", "/api/admin/users/{id}", {"actif": False}),
    ("delete", "/api/admin/users/{id}", None),
]


@pytest.fixture
def comptes_de_base(creer_compte):
    admin = creer_compte("admin@exemple.fr", role=UserRole.ADMIN, nom_complet="Admin")
    etudiant = creer_compte("etudiant@exemple.fr", nom_complet="Étudiant")
    autre = creer_compte("autre@exemple.fr", nom_complet="Autre étudiant")
    return admin, etudiant, autre


def _appel(client, methode, chemin, corps, en_tetes=None):
    kwargs = {"headers": en_tetes or {}}
    if corps is not None:
        kwargs["json"] = corps
    return getattr(client, methode)(chemin, **kwargs)


# --- Droits sur chaque route ------------------------------------------------------------


@pytest.mark.parametrize("methode, chemin, corps", ROUTES_ADMIN)
def test_route_admin_sans_jeton_401(client, comptes_de_base, methode, chemin, corps) -> None:
    _, _, autre = comptes_de_base
    assert _appel(client, methode, chemin.format(id=autre.id), corps).status_code == 401


@pytest.mark.parametrize("methode, chemin, corps", ROUTES_ADMIN)
def test_route_admin_interdite_a_un_etudiant(client, comptes_de_base, entetes, db, methode, chemin, corps) -> None:
    _, _, autre = comptes_de_base
    reponse = _appel(client, methode, chemin.format(id=autre.id), corps, entetes("etudiant@exemple.fr"))
    assert reponse.status_code == 403
    assert reponse.json()["detail"] == "Accès réservé aux administrateurs."
    # Rien n'a changé pour l'autre étudiant.
    db.expire_all()
    assert db.get(Utilisateur, autre.id).actif is True


@pytest.mark.parametrize("methode, chemin, corps", ROUTES_ADMIN)
def test_route_admin_interdite_a_un_admin_desactive(client, creer_compte, comptes_de_base, entetes, db,
                                                     methode, chemin, corps) -> None:
    second = creer_compte("admin2@exemple.fr", role=UserRole.ADMIN)
    en_tetes = entetes("admin2@exemple.fr")
    db.get(Utilisateur, second.id).actif = False
    db.commit()
    _, _, autre = comptes_de_base
    assert _appel(client, methode, chemin.format(id=autre.id), corps, en_tetes).status_code == 403


# --- Fonctions d'administration ------------------------------------------------------------


def test_lister_avec_pagination(client, comptes_de_base, creer_compte, entetes) -> None:
    for i in range(4):
        creer_compte(f"e{i}@exemple.fr")
    en_tetes = entetes("admin@exemple.fr")
    page1 = client.get("/api/admin/users", params={"page": 1, "taille": 3}, headers=en_tetes).json()
    page3 = client.get("/api/admin/users", params={"page": 3, "taille": 3}, headers=en_tetes).json()
    assert (page1["total"], page1["pages"], len(page1["elements"])) == (7, 3, 3)
    assert len(page3["elements"]) == 1
    ids = [u["id"] for u in page1["elements"]]
    assert ids == sorted(ids)
    admins = client.get("/api/admin/users", params={"role": "administrateur"}, headers=en_tetes).json()
    assert [u["email"] for u in admins["elements"]] == ["admin@exemple.fr"]
    assert client.get("/api/admin/users", params={"taille": 500}, headers=en_tetes).status_code == 422
    assert client.get("/api/admin/users", params={"page": 0}, headers=en_tetes).status_code == 422


def test_consulter_un_compte(client, comptes_de_base, entetes) -> None:
    _, etudiant, _ = comptes_de_base
    en_tetes = entetes("admin@exemple.fr")
    assert client.get(f"/api/admin/users/{etudiant.id}", headers=en_tetes).json()["email"] == "etudiant@exemple.fr"
    reponse = client.get("/api/admin/users/9999", headers=en_tetes)
    assert reponse.status_code == 404 and reponse.json()["detail"] == "Utilisateur introuvable."


def test_desactiver_puis_reactiver(client, comptes_de_base, entetes) -> None:
    _, etudiant, _ = comptes_de_base
    en_tetes = entetes("admin@exemple.fr")
    assert client.patch(f"/api/admin/users/{etudiant.id}", json={"actif": False}, headers=en_tetes).json()["actif"] is False
    assert client.post("/api/auth/login", data={"username": "etudiant@exemple.fr", "password": MOT_DE_PASSE}).status_code == 403
    assert client.patch(f"/api/admin/users/{etudiant.id}", json={"actif": True}, headers=en_tetes).json()["actif"] is True
    assert client.post("/api/auth/login", data={"username": "etudiant@exemple.fr", "password": MOT_DE_PASSE}).status_code == 200


def test_changer_le_role(client, comptes_de_base, entetes) -> None:
    _, etudiant, autre = comptes_de_base
    en_tetes = entetes("admin@exemple.fr")
    reponse = client.patch(f"/api/admin/users/{etudiant.id}", json={"role": "administrateur"}, headers=en_tetes)
    assert reponse.json()["role"] == "administrateur"
    # Le nouveau rôle s'applique aussitôt, sans nouveau jeton.
    assert client.get("/api/admin/users", headers=entetes("etudiant@exemple.fr")).status_code == 200
    assert client.patch(f"/api/admin/users/{autre.id}", json={"role": "technicien"}, headers=en_tetes).status_code == 422
    assert client.patch(f"/api/admin/users/{autre.id}", json={"email": "x@exemple.fr"}, headers=en_tetes).status_code == 422


def test_supprimer_un_compte(client, comptes_de_base, entetes, db) -> None:
    _, etudiant, _ = comptes_de_base
    en_tetes = entetes("admin@exemple.fr")
    assert client.delete(f"/api/admin/users/{etudiant.id}", headers=en_tetes).status_code == 204
    assert db.get(Utilisateur, etudiant.id) is None
    assert client.delete(f"/api/admin/users/{etudiant.id}", headers=en_tetes).status_code == 404


# --- Dernier administrateur ---------------------------------------------------------------------


@pytest.mark.parametrize("action", ["supprimer", "desactiver", "retrograder"])
def test_dernier_administrateur_protege(client, comptes_de_base, entetes, db, action) -> None:
    admin, _, _ = comptes_de_base
    en_tetes = entetes("admin@exemple.fr")
    chemin = f"/api/admin/users/{admin.id}"
    if action == "supprimer":
        reponse = client.delete(chemin, headers=en_tetes)
    elif action == "desactiver":
        reponse = client.patch(chemin, json={"actif": False}, headers=en_tetes)
    else:
        reponse = client.patch(chemin, json={"role": "etudiant"}, headers=en_tetes)
    assert reponse.status_code == 409
    assert reponse.json()["detail"] == MESSAGE_DERNIER_ADMIN
    db.expire_all()
    restant = db.get(Utilisateur, admin.id)
    assert restant is not None and restant.actif and restant.role == UserRole.ADMIN


def test_un_admin_parmi_deux_peut_etre_retire(client, comptes_de_base, creer_compte, entetes) -> None:
    admin, _, _ = comptes_de_base
    second = creer_compte("admin2@exemple.fr", role=UserRole.ADMIN)
    en_tetes = entetes("admin@exemple.fr")
    assert client.patch(f"/api/admin/users/{second.id}", json={"role": "etudiant"}, headers=en_tetes).status_code == 200
    # Le premier est désormais le dernier : il reste protégé.
    assert client.delete(f"/api/admin/users/{admin.id}", headers=en_tetes).status_code == 409


def test_un_admin_desactive_ne_compte_pas_comme_dernier_admin(client, comptes_de_base, creer_compte, entetes) -> None:
    admin, _, _ = comptes_de_base
    creer_compte("admin-inactif@exemple.fr", role=UserRole.ADMIN, actif=False)
    en_tetes = entetes("admin@exemple.fr")
    assert client.patch(f"/api/admin/users/{admin.id}", json={"actif": False}, headers=en_tetes).status_code == 409


# --- Script du premier administrateur ----------------------------------------------------------------


def test_script_cree_l_admin_depuis_l_environnement(session_factory, monkeypatch, capsys) -> None:
    monkeypatch.setenv(creer_admin.VAR_EMAIL, "Chef@Exemple.fr")
    monkeypatch.setenv(creer_admin.VAR_MOT_DE_PASSE, MOT_DE_PASSE)
    monkeypatch.delenv(creer_admin.VAR_NOM, raising=False)
    monkeypatch.setattr("builtins.input", lambda _invite: "")  # nom : valeur par défaut
    assert creer_admin.main([], fabrique_session=session_factory) == 0
    sortie = capsys.readouterr()
    assert MOT_DE_PASSE not in sortie.out + sortie.err
    with session_factory() as db:
        compte = db.query(Utilisateur).one()
        assert (compte.email, compte.role, compte.nom_complet) == ("chef@exemple.fr", UserRole.ADMIN, "Administrateur")
    # Relancé : rien à faire.
    assert creer_admin.main([], fabrique_session=session_factory) == 0
    assert "déjà administrateur" in capsys.readouterr().out


def test_script_demande_les_valeurs_manquantes(session_factory) -> None:
    reponses = iter(["admin@exemple.fr", "Mme Admin"])
    secrets = iter([MOT_DE_PASSE, MOT_DE_PASSE])
    identifiants = creer_admin.lire_identifiants({}, lire=lambda _: next(reponses), lire_secret=lambda _: next(secrets))
    with session_factory() as db:
        assert "créé" in creer_admin.creer_ou_promouvoir(db, identifiants)


def test_script_refuse_une_saisie_invalide_ou_differente() -> None:
    with pytest.raises(creer_admin.CreationAnnulee, match="ne correspondent pas"):
        creer_admin.lire_identifiants({creer_admin.VAR_EMAIL: "a@exemple.fr", creer_admin.VAR_NOM: "A"},
                                      lire_secret=lambda _invite, r=iter([MOT_DE_PASSE, "autre-mot-de-passe"]): next(r))
    with pytest.raises(creer_admin.CreationAnnulee, match="au moins 8"):
        creer_admin.lire_identifiants({creer_admin.VAR_EMAIL: "a@exemple.fr", creer_admin.VAR_NOM: "A",
                                       creer_admin.VAR_MOT_DE_PASSE: "court"})


def test_script_ne_promeut_un_etudiant_qu_avec_l_option(session_factory, creer_compte, monkeypatch, capsys) -> None:
    creer_compte("etudiant@exemple.fr")
    monkeypatch.setenv(creer_admin.VAR_EMAIL, "etudiant@exemple.fr")
    monkeypatch.setenv(creer_admin.VAR_NOM, "Étudiant")
    monkeypatch.setenv(creer_admin.VAR_MOT_DE_PASSE, "un-autre-mot-de-passe")
    assert creer_admin.main([], fabrique_session=session_factory) == 1
    assert "--promouvoir" in capsys.readouterr().err
    assert creer_admin.main(["--promouvoir"], fabrique_session=session_factory) == 0
    with session_factory() as db:
        compte = db.query(Utilisateur).filter_by(email="etudiant@exemple.fr").one()
        assert compte.role == UserRole.ADMIN
    # Mot de passe inchangé par la promotion.
    from app.services.comptes import authentifier
    with session_factory() as db:
        assert authentifier(db, "etudiant@exemple.fr", MOT_DE_PASSE) is not None
