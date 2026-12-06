"""Inscription, connexion (OAuth2 « password », jeton JWT), compte connecté et mot de passe oublié."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import MESSAGE_COMPTE_DESACTIVE, SessionDep, UtilisateurActif
from app.core.roles import UserRole
from app.core.security import creer_jeton_acces, version_mot_de_passe
from app.schemas.utilisateur import (
    ConfirmationReinitialisation,
    DemandeReinitialisation,
    InscriptionEntree,
    Jeton,
    Message,
    UtilisateurSortie,
)
from app.services import comptes, reinitialisation

logger = logging.getLogger("pfa.auth")

router = APIRouter(prefix="/auth", tags=["authentification"])

MESSAGE_IDENTIFIANTS_INCORRECTS = "Email ou mot de passe incorrect."


@router.post(
    "/register",
    response_model=UtilisateurSortie,
    status_code=status.HTTP_201_CREATED,
    summary="Créer un compte étudiant",
)
def inscrire(entree: InscriptionEntree, db: SessionDep) -> UtilisateurSortie:
    """Crée un compte **étudiant** (le rôle ne peut pas être choisi). 409 si l'email est déjà utilisé."""
    utilisateur = comptes.creer_utilisateur(
        db, entree.email, entree.mot_de_passe, entree.nom_complet, role=UserRole.STUDENT
    )
    logger.info("Compte étudiant créé (id=%s).", utilisateur.id)
    return UtilisateurSortie.model_validate(utilisateur)


@router.post("/login", response_model=Jeton, summary="Se connecter et obtenir un jeton")
def connecter(formulaire: Annotated[OAuth2PasswordRequestForm, Depends()], db: SessionDep) -> Jeton:
    """Formulaire OAuth2 : ``username`` = email, ``password`` = mot de passe.

    Le même message est renvoyé que l'email ou le mot de passe soit faux.
    """
    utilisateur = comptes.authentifier(db, formulaire.username, formulaire.password)
    if utilisateur is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MESSAGE_IDENTIFIANTS_INCORRECTS,
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not utilisateur.actif:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=MESSAGE_COMPTE_DESACTIVE)
    jeton, duree = creer_jeton_acces(
        utilisateur.id, version_mdp=version_mot_de_passe(utilisateur.mot_de_passe_modifie_le)
    )
    return Jeton(access_token=jeton, expires_in=duree)


@router.get("/me", response_model=UtilisateurSortie, summary="Compte connecté")
def moi(utilisateur: UtilisateurActif) -> UtilisateurSortie:
    return UtilisateurSortie.model_validate(utilisateur)


@router.post(
    "/password-reset/request",
    response_model=Message,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Mot de passe oublié : demander un lien",
)
def demander_reinitialisation(demande: DemandeReinitialisation, db: SessionDep) -> Message:
    """Même réponse que l'email corresponde à un compte ou non. Aucun email n'est envoyé :
    en développement, le lien est écrit dans les journaux de l'API."""
    return Message(message=reinitialisation.demander(db, demande.email))


@router.post("/password-reset/confirm", response_model=Message, summary="Mot de passe oublié : choisir le nouveau")
def confirmer_reinitialisation(confirmation: ConfirmationReinitialisation, db: SessionDep) -> Message:
    """400 si le jeton est inconnu, expiré ou déjà utilisé. Les sessions ouvertes sont fermées."""
    reinitialisation.confirmer(db, confirmation.jeton, confirmation.nouveau_mot_de_passe)
    return Message(message=reinitialisation.MESSAGE_CONFIRME)
