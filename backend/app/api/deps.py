"""Dépendances FastAPI : session de base de données, utilisateur connecté et contrôle des rôles.

- ``get_current_user`` : utilisateur du jeton (401 si jeton absent, invalide, expiré ou émis
  avant la dernière réinitialisation du mot de passe, d'après le claim ``mdp``) ;
- ``get_current_active_user`` : idem, et refuse un compte désactivé (403) ;
- ``require_admin`` : idem, et réservé aux administrateurs (403 pour un étudiant).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.roles import UserRole
from app.core.security import JetonInvalide, lire_jeton_acces_complet, version_mot_de_passe
from app.database.session import get_db
from app.models.utilisateur import Utilisateur

URL_CONNEXION = "/api/auth/login"
MESSAGE_NON_AUTHENTIFIE = "Authentification requise : jeton absent, invalide ou expiré."
MESSAGE_COMPTE_DESACTIVE = "Ce compte est désactivé. Contacter un administrateur."
MESSAGE_ADMIN_REQUIS = "Accès réservé aux administrateurs."

# tokenUrl alimente le bouton Authorize de /docs (flux OAuth2 « password »).
oauth2_scheme = OAuth2PasswordBearer(tokenUrl=URL_CONNEXION, auto_error=False)

SessionDep = Annotated[Session, Depends(get_db)]


def _non_authentifie() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=MESSAGE_NON_AUTHENTIFIE,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(db: SessionDep, jeton: Annotated[str | None, Depends(oauth2_scheme)]) -> Utilisateur:
    if not jeton:
        raise _non_authentifie()
    try:
        identifiant, version = lire_jeton_acces_complet(jeton)
    except JetonInvalide:
        raise _non_authentifie() from None
    utilisateur = db.get(Utilisateur, identifiant)
    if utilisateur is None:  # compte supprimé depuis l'émission du jeton
        raise _non_authentifie()
    if version != version_mot_de_passe(utilisateur.mot_de_passe_modifie_le):  # session antérieure à une réinitialisation
        raise _non_authentifie()
    return utilisateur


def get_current_active_user(utilisateur: Annotated[Utilisateur, Depends(get_current_user)]) -> Utilisateur:
    if not utilisateur.actif:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=MESSAGE_COMPTE_DESACTIVE)
    return utilisateur


def require_admin(utilisateur: Annotated[Utilisateur, Depends(get_current_active_user)]) -> Utilisateur:
    if utilisateur.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=MESSAGE_ADMIN_REQUIS)
    return utilisateur


UtilisateurActif = Annotated[Utilisateur, Depends(get_current_active_user)]
Administrateur = Annotated[Utilisateur, Depends(require_admin)]

__all__ = [
    "Administrateur",
    "SessionDep",
    "UtilisateurActif",
    "get_current_active_user",
    "get_current_user",
    "get_db",
    "require_admin",
]
