"""Assistant ancré sur les résultats déjà calculés (prédiction, SHAP, recommandations, indicateurs)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import SessionDep, UtilisateurActif
from app.schemas.assistant import QuestionAssistant, ReponseAssistant
from app.services.assistant.dialogue import repondre

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.post("/questions", response_model=ReponseAssistant, summary="Poser une question sur les résultats enregistrés")
def poser_question(question: QuestionAssistant, utilisateur: UtilisateurActif, db: SessionDep) -> dict[str, object]:
    """Répond à partir des données stockées. Si elles manquent, la réponse le dit et ne cite aucun chiffre de remplacement.

    ``prediction_id`` doit appartenir au compte connecté (404 sinon, y compris pour un administrateur).
    """
    return repondre(db, utilisateur, question.question, question.prediction_id)
