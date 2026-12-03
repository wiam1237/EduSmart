"""Administration (réservée aux administrateurs) : comptes et prédictions de tous les utilisateurs.

Le dernier administrateur actif ne peut être ni supprimé, ni désactivé, ni rétrogradé (409).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.deps import Administrateur, SessionDep
from app.core.roles import UserRole
from app.api.routes.predictions import resume
from app.schemas.prediction import PagePredictionsAdmin, PredictionAdminResume
from app.schemas.utilisateur import AdminModificationUtilisateur, PageUtilisateurs, UtilisateurSortie
from app.services import comptes
from app.services import prediction as service_prediction

router = APIRouter(prefix="/admin/users", tags=["administration"])
router_predictions = APIRouter(prefix="/admin/predictions", tags=["administration"])


@router.get("", response_model=PageUtilisateurs, summary="Lister les comptes")
def lister(
    _admin: Administrateur,
    db: SessionDep,
    page: Annotated[int, Query(ge=1, description="Numéro de page, à partir de 1.")] = 1,
    taille: Annotated[int, Query(ge=1, le=comptes.TAILLE_PAGE_MAX, description="Comptes par page.")] = 20,
    role: Annotated[UserRole | None, Query(description="Filtrer par rôle.")] = None,
) -> PageUtilisateurs:
    elements, total, pages = comptes.lister_utilisateurs(db, page, taille, role)
    return PageUtilisateurs(
        elements=[UtilisateurSortie.model_validate(u) for u in elements],
        total=total,
        page=page,
        taille=taille,
        pages=pages,
    )


@router.get("/{utilisateur_id}", response_model=UtilisateurSortie, summary="Consulter un compte")
def consulter(utilisateur_id: int, _admin: Administrateur, db: SessionDep) -> UtilisateurSortie:
    return UtilisateurSortie.model_validate(comptes.obtenir_utilisateur(db, utilisateur_id))


@router.patch(
    "/{utilisateur_id}",
    response_model=UtilisateurSortie,
    summary="Activer / désactiver un compte ou changer son rôle",
)
def modifier(
    utilisateur_id: int, modification: AdminModificationUtilisateur, _admin: Administrateur, db: SessionDep
) -> UtilisateurSortie:
    utilisateur = comptes.obtenir_utilisateur(db, utilisateur_id)
    modifie = comptes.modifier_par_admin(db, utilisateur, actif=modification.actif, role=modification.role)
    return UtilisateurSortie.model_validate(modifie)


@router.delete(
    "/{utilisateur_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer un compte (et ses prédictions)",
)
def supprimer(utilisateur_id: int, _admin: Administrateur, db: SessionDep) -> Response:
    comptes.supprimer_utilisateur(db, comptes.obtenir_utilisateur(db, utilisateur_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router_predictions.get("", response_model=PagePredictionsAdmin, summary="Lister les prédictions de tous les comptes")
def lister_predictions(
    _admin: Administrateur,
    db: SessionDep,
    page: Annotated[int, Query(ge=1, description="Numéro de page, à partir de 1.")] = 1,
    taille: Annotated[
        int, Query(ge=1, le=service_prediction.TAILLE_PAGE_MAX, description="Prédictions par page.")
    ] = 20,
    utilisateur_id: Annotated[int | None, Query(description="Filtrer par compte (404 si le compte n'existe pas).")] = None,
) -> PagePredictionsAdmin:
    if utilisateur_id is not None:
        comptes.obtenir_utilisateur(db, utilisateur_id)
    elements, total, pages = service_prediction.lister_predictions(db, page, taille, utilisateur_id)
    return PagePredictionsAdmin(
        elements=[
            PredictionAdminResume(
                **resume(p).model_dump(), utilisateur_id=p.utilisateur_id, utilisateur_email=p.utilisateur.email
            )
            for p in elements
        ],
        total=total,
        page=page,
        taille=taille,
        pages=pages,
    )
