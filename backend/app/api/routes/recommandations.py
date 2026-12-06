"""Simulation « et si… » (étudiant ou administrateur connecté).

``POST /recommendations/simulation`` : à partir d'une prédiction de l'utilisateur ou d'une
saisie complète, applique des valeurs modifiées et renvoie le nouveau score estimé et
l'écart, sans rien enregistrer. Prévu pour des curseurs dans le frontend.
Les recommandations d'une prédiction sont servies par ``GET /predictions/{id}/recommendations``.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import SessionDep, UtilisateurActif
from app.api.routes.predictions import saisie_refusee
from app.schemas.recommandation import SimulationEntree, SimulationSortie
from app.services import prediction as service

router = APIRouter(prefix="/recommendations", tags=["recommandations"])


@router.post("/simulation", response_model=SimulationSortie, summary="Simuler un changement d'habitudes")
def simulation(entree: SimulationEntree, utilisateur: UtilisateurActif, db: SessionDep) -> SimulationSortie:
    try:
        resultat = service.simuler(
            db, utilisateur, entree.modifications, prediction_id=entree.prediction_id, base=entree.base
        )
    except service.SaisieRefusee as exc:
        raise saisie_refusee(exc) from None
    return SimulationSortie(**resultat)
