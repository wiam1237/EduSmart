"""Comptes utilisateurs : création, authentification, profil et administration.

Les routes HTTP et le script ``app.scripts.creer_admin`` passent par ces fonctions :
les règles (email unique en minuscules, hachage, protection du dernier administrateur)
sont écrites une seule fois. Les erreurs sont des ``AppError`` au message en français.
"""

from __future__ import annotations

import math

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.roles import UserRole
from app.core.security import hacher_mot_de_passe, verifier_mot_de_passe
from app.models.utilisateur import Utilisateur

MESSAGE_EMAIL_DEJA_UTILISE = "Un compte existe déjà avec cet email."
MESSAGE_UTILISATEUR_INTROUVABLE = "Utilisateur introuvable."
MESSAGE_DERNIER_ADMIN = (
    "Opération refusée : la plateforme doit garder au moins un administrateur actif."
)
MESSAGE_ANCIEN_MOT_DE_PASSE = "L'ancien mot de passe est incorrect."

TAILLE_PAGE_MAX = 100


class EmailDejaUtilise(AppError):
    def __init__(self) -> None:
        super().__init__(MESSAGE_EMAIL_DEJA_UTILISE, status_code=409)


class DernierAdministrateur(AppError):
    def __init__(self) -> None:
        super().__init__(MESSAGE_DERNIER_ADMIN, status_code=409)


class UtilisateurIntrouvable(AppError):
    def __init__(self) -> None:
        super().__init__(MESSAGE_UTILISATEUR_INTROUVABLE, status_code=404)


# --- Lecture ------------------------------------------------------------------------


def normaliser_email(email: str) -> str:
    return email.strip().lower()


def trouver_par_email(db: Session, email: str) -> Utilisateur | None:
    return db.scalar(select(Utilisateur).where(Utilisateur.email == normaliser_email(email)))


def obtenir_utilisateur(db: Session, identifiant: int) -> Utilisateur:
    utilisateur = db.get(Utilisateur, identifiant)
    if utilisateur is None:
        raise UtilisateurIntrouvable()
    return utilisateur


def lister_utilisateurs(
    db: Session, page: int = 1, taille: int = 20, role: UserRole | None = None
) -> tuple[list[Utilisateur], int, int]:
    """Page d'utilisateurs triés par identifiant ; renvoie (éléments, total, nombre de pages)."""
    filtre = [] if role is None else [Utilisateur.role == role]
    total = db.scalar(select(func.count()).select_from(Utilisateur).where(*filtre)) or 0
    elements = list(
        db.scalars(
            select(Utilisateur).where(*filtre).order_by(Utilisateur.id).offset((page - 1) * taille).limit(taille)
        )
    )
    return elements, total, max(1, math.ceil(total / taille))


def compter_admins_actifs(db: Session) -> int:
    return db.scalar(
        select(func.count())
        .select_from(Utilisateur)
        .where(Utilisateur.role == UserRole.ADMIN, Utilisateur.actif.is_(True))
    ) or 0


def _refuser_si_dernier_admin(db: Session, utilisateur: Utilisateur) -> None:
    """Refuse de retirer le dernier administrateur actif (suppression, désactivation, rétrogradation)."""
    if utilisateur.role == UserRole.ADMIN and utilisateur.actif and compter_admins_actifs(db) <= 1:
        raise DernierAdministrateur()


# --- Création et authentification -----------------------------------------------------


def creer_utilisateur(
    db: Session,
    email: str,
    mot_de_passe: str,
    nom_complet: str,
    role: UserRole = UserRole.STUDENT,
) -> Utilisateur:
    """Crée un compte. Lève ``EmailDejaUtilise`` (409) si l'email est déjà pris."""
    email = normaliser_email(email)
    if trouver_par_email(db, email) is not None:
        raise EmailDejaUtilise()
    utilisateur = Utilisateur(
        email=email,
        mot_de_passe_hash=hacher_mot_de_passe(mot_de_passe),
        nom_complet=nom_complet,
        role=role,
        actif=True,
    )
    db.add(utilisateur)
    try:
        db.commit()
    except IntegrityError:  # deux inscriptions simultanées avec le même email
        db.rollback()
        raise EmailDejaUtilise() from None
    db.refresh(utilisateur)
    return utilisateur


def authentifier(db: Session, email: str, mot_de_passe: str) -> Utilisateur | None:
    """Utilisateur si l'email et le mot de passe correspondent, sinon None (sans dire lequel est faux).

    L'état actif n'est pas contrôlé ici : la route de connexion le vérifie ensuite.
    """
    utilisateur = trouver_par_email(db, email)
    valide = verifier_mot_de_passe(mot_de_passe, utilisateur.mot_de_passe_hash if utilisateur else None)
    return utilisateur if valide else None


# --- Profil -------------------------------------------------------------------------------


def modifier_nom(db: Session, utilisateur: Utilisateur, nom_complet: str) -> Utilisateur:
    utilisateur.nom_complet = nom_complet
    db.commit()
    db.refresh(utilisateur)
    return utilisateur


def changer_mot_de_passe(db: Session, utilisateur: Utilisateur, ancien: str, nouveau: str) -> None:
    if not verifier_mot_de_passe(ancien, utilisateur.mot_de_passe_hash):
        raise AppError(MESSAGE_ANCIEN_MOT_DE_PASSE, status_code=400)
    utilisateur.mot_de_passe_hash = hacher_mot_de_passe(nouveau)
    db.commit()


def supprimer_utilisateur(db: Session, utilisateur: Utilisateur) -> None:
    """Supprime le compte et, en cascade, ses prédictions. Refusé pour le dernier administrateur actif."""
    _refuser_si_dernier_admin(db, utilisateur)
    db.delete(utilisateur)
    db.commit()


# --- Administration ------------------------------------------------------------------------


def modifier_par_admin(
    db: Session, utilisateur: Utilisateur, actif: bool | None = None, role: UserRole | None = None
) -> Utilisateur:
    """Active / désactive et change le rôle. Le dernier administrateur actif reste protégé."""
    retire_un_admin = (actif is False and utilisateur.actif) or (
        role is not None and role != UserRole.ADMIN and utilisateur.role == UserRole.ADMIN
    )
    if retire_un_admin:
        _refuser_si_dernier_admin(db, utilisateur)
    if actif is not None:
        utilisateur.actif = actif
    if role is not None:
        utilisateur.role = role
    db.commit()
    db.refresh(utilisateur)
    return utilisateur
