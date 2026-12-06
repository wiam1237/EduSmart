"""Inscription, connexion JWT et compte connecté (/api/auth)."""

from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core.config import CLE_JWT_EXEMPLE, ConfigurationInvalide, Settings, settings
from app.core.roles import UserRole
from app.core.security import creer_jeton_acces, hacher_mot_de_passe, verifier_mot_de_passe
from app.models import Utilisateur
from conftest import MOT_DE_PASSE

INSCRIPTION = {"email": "Etudiant@Exemple.fr", "mot_de_passe": MOT_DE_PASSE, "nom_complet": "  Alice   Martin "}


def _connexion(client, email, mot_de_passe=MOT_DE_PASSE):
    return client.post("/api/auth/login", data={"username": email, "password": mot_de_passe})


# --- Inscription -----------------------------------------------------------------------


def test_inscription_cree_un_compte_etudiant(client, db) -> None:
    reponse = client.post("/api/auth/register", json=INSCRIPTION)
    assert reponse.status_code == 201
    corps = reponse.json()
    assert corps["email"] == "etudiant@exemple.fr"  # en minuscules
    assert corps["nom_complet"] == "Alice Martin"
    assert corps["role"] == "etudiant" and corps["actif"] is True
    assert set(corps) == {"id", "email", "nom_complet", "role", "actif", "cree_le", "mis_a_jour_le"}

    enregistre = db.get(Utilisateur, corps["id"])
    assert enregistre.mot_de_passe_hash.startswith("$argon2")
    assert MOT_DE_PASSE not in enregistre.mot_de_passe_hash


def test_inscription_ne_permet_pas_de_choisir_le_role(client) -> None:
    reponse = client.post("/api/auth/register", json={**INSCRIPTION, "role": "administrateur"})
    assert reponse.status_code == 422  # champ inconnu refusé


def test_email_en_double_refuse_meme_avec_une_autre_casse(client) -> None:
    assert client.post("/api/auth/register", json=INSCRIPTION).status_code == 201
    reponse = client.post("/api/auth/register", json={**INSCRIPTION, "email": "ETUDIANT@exemple.FR"})
    assert reponse.status_code == 409
    assert reponse.json()["detail"] == "Un compte existe déjà avec cet email."


@pytest.mark.parametrize("modification, champ", [
    ({"mot_de_passe": "court"}, "mot_de_passe"),
    ({"mot_de_passe": " " * 10}, "mot_de_passe"),
    ({"email": "pas-un-email"}, "email"),
    ({"nom_complet": "   "}, "nom_complet"),
])
def test_inscription_invalide(client, modification, champ) -> None:
    reponse = client.post("/api/auth/register", json={**INSCRIPTION, **modification})
    assert reponse.status_code == 422
    assert champ in {e["loc"][-1] for e in reponse.json()["detail"]}


def test_mot_de_passe_de_8_caracteres_accepte(client) -> None:
    assert client.post("/api/auth/register", json={**INSCRIPTION, "mot_de_passe": "12345678"}).status_code == 201


# --- Connexion ---------------------------------------------------------------------------


def test_connexion_reussie_renvoie_un_jeton_bearer(client, creer_compte) -> None:
    creer_compte("alice@exemple.fr")
    reponse = _connexion(client, "  ALICE@exemple.fr ")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["token_type"] == "bearer"
    assert corps["expires_in"] == settings.jwt_expire_minutes * 60
    charge = jwt.decode(corps["access_token"], settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    # Ni email, ni rôle, ni mot de passe ; « mdp » n'est que la version du mot de passe (horodatage).
    assert set(charge) == {"sub", "type", "iat", "exp", "mdp"}
    assert charge["mdp"] == 0  # mot de passe jamais réinitialisé


def test_connexion_echouee_meme_message_pour_email_ou_mot_de_passe(client, creer_compte) -> None:
    creer_compte("alice@exemple.fr")
    mauvais_mdp = _connexion(client, "alice@exemple.fr", "mauvais-mot-de-passe")
    email_inconnu = _connexion(client, "inconnu@exemple.fr")
    assert mauvais_mdp.status_code == email_inconnu.status_code == 401
    assert mauvais_mdp.json() == email_inconnu.json() == {"detail": "Email ou mot de passe incorrect."}
    assert mauvais_mdp.headers["www-authenticate"] == "Bearer"


def test_compte_desactive_refuse_a_la_connexion(client, creer_compte) -> None:
    creer_compte("inactif@exemple.fr", actif=False)
    reponse = _connexion(client, "inactif@exemple.fr")
    assert reponse.status_code == 403
    assert "désactivé" in reponse.json()["detail"]
    # Avec un mauvais mot de passe, le message reste le message générique.
    assert _connexion(client, "inactif@exemple.fr", "mauvais-mot-de-passe").status_code == 401


# --- /me et jetons ------------------------------------------------------------------------


def test_me_renvoie_le_compte_connecte(client, creer_compte, entetes) -> None:
    creer_compte("alice@exemple.fr", nom_complet="Alice")
    reponse = client.get("/api/auth/me", headers=entetes("alice@exemple.fr"))
    assert reponse.status_code == 200
    assert reponse.json()["email"] == "alice@exemple.fr" and reponse.json()["nom_complet"] == "Alice"


def test_me_sans_jeton(client) -> None:
    reponse = client.get("/api/auth/me")
    assert reponse.status_code == 401
    assert reponse.headers["www-authenticate"] == "Bearer"


def test_jeton_expire_refuse(client, creer_compte) -> None:
    utilisateur = creer_compte("alice@exemple.fr")
    il_y_a_deux_heures = datetime.now(timezone.utc) - timedelta(hours=2)
    jeton, _ = creer_jeton_acces(utilisateur.id, duree=timedelta(minutes=30), maintenant=il_y_a_deux_heures)
    reponse = client.get("/api/auth/me", headers={"Authorization": f"Bearer {jeton}"})
    assert reponse.status_code == 401


@pytest.mark.parametrize("falsification", ["autre_cle", "charge_modifiee", "algorithme_none", "mal_forme", "mauvais_type"])
def test_jeton_falsifie_refuse(client, creer_compte, falsification) -> None:
    utilisateur = creer_compte("alice@exemple.fr")
    admin = creer_compte("admin@exemple.fr", role=UserRole.ADMIN)
    maintenant = datetime.now(timezone.utc)
    charge = {"sub": str(utilisateur.id), "type": "access", "iat": maintenant, "exp": maintenant + timedelta(hours=1)}
    if falsification == "autre_cle":
        jeton = jwt.encode(charge, "une-autre-cle-secrete-de-plus-de-32-caracteres", algorithm="HS256")
    elif falsification == "charge_modifiee":
        # Jeton valide de l'étudiant, dont on remplace la charge pour viser l'administrateur.
        valide, _ = creer_jeton_acces(utilisateur.id)
        entete, _, signature = valide.split(".")
        autre = jwt.encode({**charge, "sub": str(admin.id)}, "x" * 32, algorithm="HS256").split(".")[1]
        jeton = f"{entete}.{autre}.{signature}"
    elif falsification == "algorithme_none":
        jeton = jwt.encode(charge, None, algorithm="none")
    elif falsification == "mal_forme":
        jeton = "pas.un.jeton"
    else:
        jeton = jwt.encode({**charge, "type": "refresh"}, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    reponse = client.get("/api/auth/me", headers={"Authorization": f"Bearer {jeton}"})
    assert reponse.status_code == 401


def test_jeton_d_un_compte_supprime_refuse(client, creer_compte, db) -> None:
    utilisateur = creer_compte("alice@exemple.fr")
    jeton, _ = creer_jeton_acces(utilisateur.id)
    db.delete(db.get(Utilisateur, utilisateur.id))
    db.commit()
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {jeton}"}).status_code == 401


def test_jeton_d_un_compte_desactive_ensuite_refuse(client, creer_compte, entetes, db) -> None:
    utilisateur = creer_compte("alice@exemple.fr")
    en_tetes = entetes("alice@exemple.fr")
    db.get(Utilisateur, utilisateur.id).actif = False
    db.commit()
    assert client.get("/api/auth/me", headers=en_tetes).status_code == 403


# --- Hachage et configuration ---------------------------------------------------------------


def test_hachage_argon2_sale() -> None:
    h1, h2 = hacher_mot_de_passe(MOT_DE_PASSE), hacher_mot_de_passe(MOT_DE_PASSE)
    assert h1 != h2 and h1.startswith("$argon2id$")
    assert verifier_mot_de_passe(MOT_DE_PASSE, h1)
    assert not verifier_mot_de_passe("autre", h1)
    assert not verifier_mot_de_passe(MOT_DE_PASSE, None)
    assert not verifier_mot_de_passe(MOT_DE_PASSE, "hash-illisible")


def test_cle_d_exemple_refusee_hors_developpement() -> None:
    with pytest.raises(ValueError, match="clé d'exemple"):
        Settings(_env_file=None, environment="production", jwt_secret_key=CLE_JWT_EXEMPLE)
    with pytest.raises(ValueError, match="au moins 32"):
        Settings(_env_file=None, environment="production", jwt_secret_key="trop-courte")
    assert Settings(_env_file=None, environment="development", jwt_secret_key=CLE_JWT_EXEMPLE)
    assert Settings(_env_file=None, environment="production", jwt_secret_key="k" * 48)
    assert issubclass(ConfigurationInvalide, ValueError)


def test_connexion_documentee_pour_le_bouton_authorize(client) -> None:
    schema = client.get("/openapi.json").json()
    securite = schema["components"]["securitySchemes"]["OAuth2PasswordBearer"]
    assert securite["flows"]["password"]["tokenUrl"] == "/api/auth/login"
    assert {"/api/auth/register", "/api/auth/login", "/api/auth/me"} <= set(schema["paths"])
