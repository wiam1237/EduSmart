"""Prédictions du score de productivité (étudiant ou administrateur connecté).

- ``POST /predictions`` : prédit, explique (SHAP) et enregistre ;
- ``GET /predictions/schema`` : champs du formulaire, libellés, unités et bornes du modèle ;
- ``GET /predictions/me`` : historique personnel paginé, la plus récente d'abord ;
- ``GET /predictions/{id}`` et ``DELETE /predictions/{id}`` : une prédiction de l'utilisateur
  connecté (404 si elle appartient à un autre compte, y compris pour un administrateur, qui
  passe par ``/admin/predictions``) ;
- ``GET /predictions/{id}/recommendations`` : ses recommandations (propriétaire uniquement).

Une saisie refusée donne 422 avec un message par champ (``loc = ["body", "<champ>"]``).
Si le modèle n'est pas chargé, ces routes répondent 503 avec le message du démarrage.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status

from app.api.deps import SessionDep, UtilisateurActif
from app.models.prediction import Prediction
from app.schemas.prediction import (
    PagePredictions,
    PredictionResume,
    PredictionSortie,
    Recommandations,
    SaisiePrediction,
    SchemaFormulaire,
)
from app.services import prediction as service

router = APIRouter(prefix="/predictions", tags=["predictions"])


def resume(prediction: Prediction) -> PredictionResume:
    return PredictionResume(
        id=prediction.id,
        cree_le=prediction.cree_le,
        saisie=prediction.saisie,
        score=prediction.score,
        score_borne=prediction.score_borne,
        niveau=service.niveau_du_score(prediction.score),
        version_modele=prediction.version_modele,
    )


def sortie(prediction: Prediction) -> PredictionSortie:
    return PredictionSortie(
        **resume(prediction).model_dump(),
        score_brut=prediction.score_brut,
        explication=prediction.explication,
        recommandations=prediction.recommandations,
        avertissement=service.AVERTISSEMENT_ESTIMATION,
    )


def _erreurs_par_champ(erreurs: dict[str, str], prefixe: tuple[str, ...] = ()) -> list[dict[str, object]]:
    """Même forme que les autres 422 de l'API : un élément par champ, sans la valeur reçue."""
    return [
        {
            "loc": ["body", *prefixe] if champ == "saisie" else ["body", *prefixe, champ],
            "msg": message,
            "type": "saisie_invalide",
        }
        for champ, message in erreurs.items()
    ]


def saisie_refusee(exc: service.SaisieRefusee) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT, detail=_erreurs_par_champ(exc.erreurs, exc.prefixe)
    )


@router.post(
    "",
    response_model=PredictionSortie,
    status_code=status.HTTP_201_CREATED,
    summary="Prédire, expliquer et enregistrer un score",
)
def creer(saisie: SaisiePrediction, utilisateur: UtilisateurActif, db: SessionDep) -> PredictionSortie:
    try:
        prediction = service.predire(db, utilisateur, saisie.valeurs_recues())
    except service.SaisieRefusee as exc:
        raise saisie_refusee(exc) from None
    return sortie(prediction)


@router.get("/schema", response_model=SchemaFormulaire, summary="Champs du formulaire de prédiction")
def schema(_utilisateur: UtilisateurActif) -> SchemaFormulaire:
    return SchemaFormulaire(**service.schema_formulaire())


Page = Annotated[int, Query(ge=1, description="Numéro de page, à partir de 1.")]
Taille = Annotated[int, Query(ge=1, le=service.TAILLE_PAGE_MAX, description="Prédictions par page.")]


@router.get("/me", response_model=PagePredictions, summary="Mon historique de prédictions")
def historique(utilisateur: UtilisateurActif, db: SessionDep, page: Page = 1, taille: Taille = 20) -> PagePredictions:
    elements, total, pages = service.lister_predictions(db, page, taille, utilisateur_id=utilisateur.id)
    return PagePredictions(elements=[resume(p) for p in elements], total=total, page=page, taille=taille, pages=pages)


@router.get("/{prediction_id}", response_model=PredictionSortie, summary="Consulter une de mes prédictions")
def consulter(prediction_id: int, utilisateur: UtilisateurActif, db: SessionDep) -> PredictionSortie:
    return sortie(service.obtenir_prediction_de(db, utilisateur, prediction_id))


@router.delete("/{prediction_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Supprimer une de mes prédictions")
def supprimer(prediction_id: int, utilisateur: UtilisateurActif, db: SessionDep) -> Response:
    service.supprimer_prediction(db, service.obtenir_prediction_de(db, utilisateur, prediction_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{prediction_id}/recommendations",
    response_model=Recommandations,
    summary="Recommandations d'une de mes prédictions",
)
def recommandations(prediction_id: int, utilisateur: UtilisateurActif, db: SessionDep) -> Recommandations:
    return Recommandations(**service.recommandations_de(service.obtenir_prediction_de(db, utilisateur, prediction_id)))
