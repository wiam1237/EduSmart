"""Profil de l'utilisateur connecté (/api/users/me).

Aucune route ne prend d'identifiant de compte : un étudiant ne peut agir que sur
son propre compte. Les autres comptes ne sont accessibles qu'aux administrateurs (/api/admin).
"""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from app.api.deps import SessionDep, UtilisateurActif
from app.schemas.utilisateur import ChangementMotDePasse, ProfilModification, UtilisateurSortie
from app.services import comptes

router = APIRouter(prefix="/users/me", tags=["profil"])


@router.get("", response_model=UtilisateurSortie, summary="Consulter son profil")
def consulter(utilisateur: UtilisateurActif) -> UtilisateurSortie:
    return UtilisateurSortie.model_validate(utilisateur)


@router.patch("", response_model=UtilisateurSortie, summary="Modifier son nom complet")
def modifier(modification: ProfilModification, utilisateur: UtilisateurActif, db: SessionDep) -> UtilisateurSortie:
    return UtilisateurSortie.model_validate(comptes.modifier_nom(db, utilisateur, modification.nom_complet))


@router.post(
    "/password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Changer son mot de passe (ancien mot de passe obligatoire)",
)
def changer_mot_de_passe(changement: ChangementMotDePasse, utilisateur: UtilisateurActif, db: SessionDep) -> Response:
    comptes.changer_mot_de_passe(db, utilisateur, changement.ancien_mot_de_passe, changement.nouveau_mot_de_passe)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer son compte (et toutes ses prédictions)",
)
def supprimer(utilisateur: UtilisateurActif, db: SessionDep) -> Response:
    """Suppression définitive. Refusée (409) pour le dernier administrateur actif."""
    comptes.supprimer_utilisateur(db, utilisateur)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
