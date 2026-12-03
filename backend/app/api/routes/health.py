"""Contrôle de disponibilité de l'API, de PostgreSQL et du modèle de prédiction."""

from fastapi import APIRouter

from app.database.session import check_database
from app.schemas.health import HealthResponse
from app.services.prediction import etat_modele

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        service="pfa-student-productivity-api",
        database=check_database(),
        modele=etat_modele(),
    )
