"""Schémas des comptes : entrées (inscription, modifications) et sorties.

Les schémas de sortie n'ont pas de champ pour le mot de passe ni pour son hash :
ils ne peuvent pas apparaître dans une réponse, même par erreur.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.roles import UserRole

LONGUEUR_MIN_MOT_DE_PASSE = 8
LONGUEUR_MAX_MOT_DE_PASSE = 128
LONGUEUR_MAX_NOM = 120


def _valider_mot_de_passe(valeur: str) -> str:
    if len(valeur) < LONGUEUR_MIN_MOT_DE_PASSE:
        raise ValueError(f"le mot de passe doit contenir au moins {LONGUEUR_MIN_MOT_DE_PASSE} caractères")
    if len(valeur) > LONGUEUR_MAX_MOT_DE_PASSE:
        raise ValueError(f"le mot de passe doit contenir au plus {LONGUEUR_MAX_MOT_DE_PASSE} caractères")
    if not valeur.strip():
        raise ValueError("le mot de passe ne peut pas être composé uniquement d'espaces")
    return valeur


def _valider_nom(valeur: str) -> str:
    valeur = " ".join(valeur.split())
    if not valeur:
        raise ValueError("le nom complet est obligatoire")
    if len(valeur) > LONGUEUR_MAX_NOM:
        raise ValueError(f"le nom complet doit contenir au plus {LONGUEUR_MAX_NOM} caractères")
    return valeur


# --- Entrées -----------------------------------------------------------------------


class InscriptionEntree(BaseModel):
    """Création d'un compte étudiant. Le rôle n'est pas un champ : il est imposé par le serveur."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    mot_de_passe: str = Field(repr=False, description=f"Au moins {LONGUEUR_MIN_MOT_DE_PASSE} caractères.")
    nom_complet: str

    @field_validator("mot_de_passe")
    @classmethod
    def valider_mot_de_passe(cls, valeur: str) -> str:
        return _valider_mot_de_passe(valeur)

    @field_validator("nom_complet")
    @classmethod
    def valider_nom(cls, valeur: str) -> str:
        return _valider_nom(valeur)

    @field_validator("email")
    @classmethod
    def _minuscules(cls, email: str) -> str:
        return email.strip().lower()


class ProfilModification(BaseModel):
    """Champs modifiables par l'utilisateur lui-même."""

    model_config = ConfigDict(extra="forbid")

    nom_complet: str

    @field_validator("nom_complet")
    @classmethod
    def valider_nom(cls, valeur: str) -> str:
        return _valider_nom(valeur)


class ChangementMotDePasse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ancien_mot_de_passe: str = Field(repr=False)
    nouveau_mot_de_passe: str = Field(repr=False)

    @field_validator("nouveau_mot_de_passe")
    @classmethod
    def valider_mot_de_passe(cls, valeur: str) -> str:
        return _valider_mot_de_passe(valeur)


class AdminModificationUtilisateur(BaseModel):
    """Modification par un administrateur : activer / désactiver et changer le rôle."""

    model_config = ConfigDict(extra="forbid")

    actif: bool | None = None
    role: UserRole | None = None


# --- Sorties -----------------------------------------------------------------------


class UtilisateurSortie(BaseModel):
    """Compte tel que renvoyé par l'API (jamais le hash du mot de passe)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    nom_complet: str
    role: UserRole
    actif: bool
    cree_le: datetime
    mis_a_jour_le: datetime


class PageUtilisateurs(BaseModel):
    elements: list[UtilisateurSortie]
    total: int
    page: int
    taille: int
    pages: int


class Jeton(BaseModel):
    """Réponse de connexion, au format OAuth2 attendu par le bouton Authorize de /docs."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Durée de validité en secondes.")


# --- Réinitialisation du mot de passe ------------------------------------------------------


class DemandeReinitialisation(BaseModel):
    """Demande de lien de réinitialisation. La réponse ne dit pas si le compte existe."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr

    @field_validator("email")
    @classmethod
    def _minuscules(cls, email: str) -> str:
        return email.strip().lower()


class ConfirmationReinitialisation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jeton: str = Field(repr=False, min_length=1, max_length=200, description="Jeton reçu dans le lien.")
    nouveau_mot_de_passe: str = Field(repr=False, description=f"Au moins {LONGUEUR_MIN_MOT_DE_PASSE} caractères.")

    @field_validator("nouveau_mot_de_passe")
    @classmethod
    def valider_mot_de_passe(cls, valeur: str) -> str:
        return _valider_mot_de_passe(valeur)


class Message(BaseModel):
    message: str


class ReinitialisationForcee(BaseModel):
    message: str
    expire_le: datetime = Field(description="Fin de validité du lien de réinitialisation.")
