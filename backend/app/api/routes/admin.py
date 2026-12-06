"""Administration (réservée aux administrateurs) : comptes, prédictions de tous les utilisateurs,
mise à jour du jeu de données (import d'un train.csv), profils à faible productivité et
statistiques globales de la plateforme (distinctes des indicateurs Kaggle).

Le dernier administrateur actif ne peut être ni supprimé, ni désactivé, ni rétrogradé (409).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Query, Response, UploadFile, status

from app.api.deps import Administrateur, SessionDep
from app.core.roles import UserRole
from app.api.routes.predictions import resume
from app.models.import_donnees import STATUT_VALIDE, ImportDonnees
from app.schemas.plateforme import PageProfilsFaibles, StatistiquesPlateforme
from app.schemas.jeu_donnees import ImportResume, ImportSortie, PageImports, SourceIndicateurs
from app.schemas.prediction import PagePredictionsAdmin, PredictionAdminResume
from app.schemas.utilisateur import (
    AdminModificationUtilisateur,
    PageUtilisateurs,
    ReinitialisationForcee,
    UtilisateurSortie,
)
from app.services import comptes, jeux_donnees, plateforme, reinitialisation
from app.services import prediction as service_prediction

router = APIRouter(prefix="/admin/users", tags=["administration"])
router_predictions = APIRouter(prefix="/admin/predictions", tags=["administration"])
router_donnees = APIRouter(prefix="/admin/dataset", tags=["administration : données"])
router_plateforme = APIRouter(prefix="/admin", tags=["administration : plateforme"])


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


@router.post(
    "/{utilisateur_id}/password-reset",
    response_model=ReinitialisationForcee,
    summary="Forcer la réinitialisation du mot de passe d'un compte",
)
def forcer_reinitialisation(utilisateur_id: int, admin: Administrateur, db: SessionDep) -> ReinitialisationForcee:
    """L'ancien mot de passe et les sessions ouvertes du compte cessent de fonctionner, et un lien de
    réinitialisation est créé. Aucun email : en développement, le lien est écrit dans les journaux."""
    expire_le = reinitialisation.forcer(db, admin, comptes.obtenir_utilisateur(db, utilisateur_id))
    return ReinitialisationForcee(
        message="Mot de passe réinitialisé : l'ancien ne fonctionne plus et les sessions du compte sont fermées. "
        "Transmettre le lien de réinitialisation à l'utilisateur.",
        expire_le=expire_le,
    )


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


# --- Mise à jour des données ------------------------------------------------------------------


def _message_import(trace: ImportDonnees) -> str:
    if trace.statut != STATUT_VALIDE:
        nombre = len(trace.rapport.get("erreurs", []))
        return (f"Fichier refusé : {nombre} erreur(s), détaillées dans le rapport. Rien n'a été stocké ; "
                "corriger le fichier et le renvoyer.")
    if trace.recalcul and trace.recalcul.get("statut") == "reussi":
        return ("Pipeline relancé et indicateurs recalculés : le tableau de bord sert ce jeu. Le modèle de "
                "prédiction n'est pas réentraîné (commande manuelle, voir docs/PASSATION.md).")
    return (f"Fichier validé et stocké dans {trace.dossier}. Pour relancer le pipeline et les indicateurs : "
            f"POST /api/admin/dataset/{trace.id}/recalcul.")


def _sortie_import(trace: ImportDonnees) -> ImportSortie:
    return ImportSortie(
        **ImportResume.model_validate(trace).model_dump(exclude={"actif"}),
        actif=jeux_donnees.import_actif_id() == trace.id,
        message=_message_import(trace),
        rapport=trace.rapport,
        recalcul=trace.recalcul,
    )


@router_donnees.post(
    "",
    response_model=ImportSortie,
    status_code=status.HTTP_201_CREATED,
    summary="Importer un train.csv (validé, tracé, stocké à part)",
    responses={422: {"model": ImportSortie, "description": "Fichier refusé : rapport d'erreurs (import tracé)."},
               413: {"description": "Fichier trop volumineux (import tracé)."}},
)
def importer_jeu(
    admin: Administrateur,
    db: SessionDep,
    response: Response,
    fichier: Annotated[UploadFile, File(description="train.csv au format du jeu Kaggle (UTF-8).")],
) -> ImportSortie:
    """Vérifie colonnes, types et bornes. Valide : stocké dans data/imports/<n°>/ (data/raw/train.csv n'est
    jamais écrasé), 201. Refusé : 422 avec le même corps et le rapport d'erreurs. Chaque envoi est tracé."""
    try:
        contenu = jeux_donnees.lire_televersement(fichier.file)
    except jeux_donnees.FichierTropVolumineux:
        jeux_donnees.tracer_refus_taille(db, admin, fichier.filename)
        raise
    trace = jeux_donnees.importer(db, admin, fichier.filename, contenu)
    if trace.statut != STATUT_VALIDE:
        response.status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    return _sortie_import(trace)


@router_donnees.get("", response_model=PageImports, summary="Historique des imports (qui, quand, résultat)")
def lister_imports(
    _admin: Administrateur,
    db: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    taille: Annotated[int, Query(ge=1, le=jeux_donnees.TAILLE_PAGE_MAX)] = 20,
) -> PageImports:
    elements, total, pages = jeux_donnees.lister(db, page, taille)
    actif = jeux_donnees.import_actif_id()
    return PageImports(
        elements=[ImportResume.model_validate(t).model_copy(update={"actif": t.id == actif}) for t in elements],
        total=total, page=page, taille=taille, pages=pages, import_actif=actif,
    )


@router_donnees.delete(
    "/actif",
    response_model=SourceIndicateurs,
    summary="Revenir aux indicateurs du jeu de référence (data/processed)",
)
def desactiver_import(_admin: Administrateur) -> SourceIndicateurs:
    jeux_donnees.desactiver()
    return SourceIndicateurs(import_actif=None, message="Indicateurs recalculés depuis data/processed.")


@router_donnees.get("/{import_id}", response_model=ImportSortie, summary="Consulter un import et son rapport")
def consulter_import(import_id: int, _admin: Administrateur, db: SessionDep) -> ImportSortie:
    return _sortie_import(jeux_donnees.obtenir(db, import_id))


@router_donnees.post(
    "/{import_id}/recalcul",
    response_model=ImportSortie,
    summary="Relancer le pipeline et les indicateurs sur un import validé",
)
def recalculer_import(import_id: int, admin: Administrateur, db: SessionDep) -> ImportSortie:
    """Pipeline de préparation sur data/imports/<n°>/ (sortie dans processed/), puis indicateurs du tableau
    de bord recalculés et servis depuis cet import. 409 si l'import est refusé ou si le pipeline échoue.
    Le modèle n'est pas réentraîné."""
    return _sortie_import(jeux_donnees.recalculer(db, admin, jeux_donnees.obtenir(db, import_id)))


# --- Suivi de la plateforme -------------------------------------------------------------------


@router_plateforme.get(
    "/profils-faibles",
    response_model=PageProfilsFaibles,
    summary="Utilisateurs de niveau faible (dernière prédiction) et leurs facteurs SHAP négatifs",
)
def profils_faibles(
    _admin: Administrateur,
    db: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    taille: Annotated[int, Query(ge=1, le=plateforme.TAILLE_PAGE_MAX)] = 20,
    facteurs: Annotated[
        int, Query(ge=1, le=plateforme.FACTEURS_MAX, description="Facteurs négatifs par profil.")
    ] = plateforme.FACTEURS_PAR_DEFAUT,
) -> PageProfilsFaibles:
    return PageProfilsFaibles.model_validate(plateforme.profils_faibles(db, page, taille, facteurs))


@router_plateforme.get(
    "/statistiques",
    response_model=StatistiquesPlateforme,
    summary="Performances globales de la plateforme (comptes, prédictions, niveaux, activité)",
)
def statistiques(_admin: Administrateur, db: SessionDep) -> StatistiquesPlateforme:
    """Calculées sur les comptes et prédictions en base, jamais sur le jeu Kaggle
    (voir /api/dashboard/indicators pour celui-ci)."""
    return StatistiquesPlateforme.model_validate(plateforme.statistiques(db))
