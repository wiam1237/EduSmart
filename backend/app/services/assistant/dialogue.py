"""Construit le contexte de l'assistant à partir des seuls résultats stockés.

Le fournisseur de langage n'est appelé que lorsque ce contexte suffit. Sinon la
réponse dit quelle donnée manque, sans chiffre de remplacement.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.prediction import Prediction
from app.models.utilisateur import Utilisateur
from app.services import indicateurs as indicateurs_service
from app.services.assistant.provider import FormateurAncre, LanguageModelProvider
from app.services.indicateurs import IndicateursIndisponibles
from app.services.prediction import (
    AVERTISSEMENT_ESTIMATION,
    ModeleIndisponible,
    niveau_du_score,
    obtenir_prediction_de,
)

AVERTISSEMENT_ASSISTANT = (
    "Cette réponse reprend uniquement des résultats déjà calculés. "
    "Une prédiction reste une estimation, pas une mesure."
)
MESSAGE_SANS_PREDICTION = (
    "Aucune prédiction enregistrée pour votre compte. Je ne peux pas citer de score, "
    "de contribution SHAP ni de recommandation tant qu'une prédiction n'a pas été calculée et enregistrée."
)
MESSAGE_SANS_RECOMMANDATIONS = (
    "Cette prédiction n'a pas de recommandations enregistrées. "
    "Je ne propose pas de conseil qui ne viendrait pas du moteur de règles."
)
MESSAGE_SANS_INDICATEURS = (
    "Les indicateurs du jeu d'entraînement ne sont pas disponibles sur le serveur. "
    "Je ne cite aucun chiffre à leur place."
)
MESSAGE_SANS_SHAP = (
    "L'importance SHAP globale du modèle n'est pas disponible. "
    "Je n'ajoute aucune importance qui ne soit pas déjà calculée."
)
PORTEE = (
    "Je réponds uniquement à partir des résultats déjà calculés sur la plateforme : "
    "votre prédiction et ses contributions, vos recommandations, vos statistiques personnelles, "
    "ou les indicateurs du jeu d'entraînement. Je ne complète pas ce qui n'est pas enregistré."
)


def repondre(
    db: Session,
    utilisateur: Utilisateur,
    question: str,
    prediction_id: int | None = None,
    fournisseur: LanguageModelProvider | None = None,
) -> dict[str, Any]:
    """Classe la question, rassemble le contexte, puis rédige ou signale un manque."""
    capacite = classer_question(question)
    prediction = _prediction_demandee(db, utilisateur, prediction_id, capacite)
    contexte = _contexte(db, utilisateur, capacite, question, prediction)
    if not contexte["suffisant"]:
        return _sortie(contexte, contexte["message_manque"])
    texte = (fournisseur or FormateurAncre()).complete(question, contexte)
    return _sortie(contexte, texte)


def classer_question(question: str) -> str:
    """Choisit une capacité du cahier des charges. Les conseils et le jeu Kaggle passent avant le score personnel."""
    texte = question.casefold()
    if _contient(texte, "conseil", "recommand", "que faire", "que dois", "améliorer", "ameliorer", "progresser"):
        return "conseils_personnalises"
    if _portee_tableau(texte) is not None or _contient(
        texte, "indicateur", "kaggle", "corrélation", "correlation", "jeu d'entraînement", "jeu d'entrainement"
    ):
        return "interpretation_indicateurs"
    if _contient(
        texte,
        "importance globale",
        "shap global",
        "variables les plus",
        "facteurs du modèle",
        "facteurs du modele",
        "poids des variables",
    ):
        return "exploitation_shap"
    if _contient(
        texte,
        "pourquoi",
        "expliquer",
        "explication",
        "contribution",
        "mon score",
        "ma prédiction",
        "ma prediction",
        "cette prédiction",
        "cette prediction",
        "shap",
    ):
        return "explication_prediction_individuelle"
    return "questions_productivite"


def _contexte(
    db: Session,
    utilisateur: Utilisateur,
    capacite: str,
    question: str,
    prediction: Prediction | None,
) -> dict[str, Any]:
    contexte: dict[str, Any] = {
        "suffisant": True,
        "capacite": capacite,
        "message_manque": None,
        "donnees_manquantes": [],
        "sources": [],
        "blocs": [],
        "avertissement": AVERTISSEMENT_ASSISTANT,
    }
    if capacite == "questions_productivite":
        contexte["blocs"].append("portee")
        contexte["portee"] = PORTEE
        if _contient(question.casefold(), "évolution", "evolution", "historique", "mes statistiques", "mon suivi"):
            return _ajouter_personnel(db, utilisateur, contexte)
        if prediction is None:
            return contexte
        return _ajouter_prediction(contexte, prediction, avec_recommandations=False)

    if capacite == "interpretation_indicateurs":
        return _ajouter_tableau(db, utilisateur, question, contexte)

    if capacite == "exploitation_shap":
        return _ajouter_shap(contexte)

    if prediction is None:
        return _manque(contexte, "prediction", MESSAGE_SANS_PREDICTION)
    if capacite == "conseils_personnalises":
        if not prediction.recommandations:
            return _manque(contexte, "recommandations", MESSAGE_SANS_RECOMMANDATIONS)
        contexte["blocs"].append("recommandations")
        contexte["recommandations"] = _recommandations(prediction)
        _citer_prediction(contexte, prediction)
        return contexte
    return _ajouter_prediction(contexte, prediction, avec_recommandations=False)


def _ajouter_tableau(db: Session, utilisateur: Utilisateur, question: str, contexte: dict[str, Any]) -> dict[str, Any]:
    portee = _portee_tableau(question.casefold()) or "kaggle"
    if portee in {"kaggle", "les_deux"}:
        try:
            brut = indicateurs_service.indicateurs_kaggle()
        except IndicateursIndisponibles:
            if portee == "kaggle":
                return _manque(contexte, "indicateurs", MESSAGE_SANS_INDICATEURS)
            contexte["donnees_manquantes"].append("indicateurs")
            contexte.setdefault("notes", []).append(MESSAGE_SANS_INDICATEURS)
        else:
            contexte["blocs"].append("indicateurs")
            contexte["indicateurs"] = {
                "avertissement": brut["avertissement"],
                "indicateurs": brut["indicateurs"],
            }
            source = brut["source"]
            contexte["sources"].append(
                {"type": source["type"], "description": source["description"]}
            )
    if portee in {"personnel", "les_deux"}:
        _ajouter_personnel(db, utilisateur, contexte)
    if not contexte["blocs"]:
        return _manque(contexte, "indicateurs", MESSAGE_SANS_INDICATEURS)
    return contexte


def _ajouter_personnel(db: Session, utilisateur: Utilisateur, contexte: dict[str, Any]) -> dict[str, Any]:
    stats = indicateurs_service.statistiques_personnelles(db, utilisateur)
    if stats["nombre_predictions"] == 0:
        if any(bloc != "portee" for bloc in contexte["blocs"]):
            contexte["donnees_manquantes"].append("historique_personnel")
            contexte.setdefault("notes", []).append(MESSAGE_SANS_PREDICTION)
            return contexte
        return _manque(contexte, "prediction", MESSAGE_SANS_PREDICTION)
    contexte["blocs"].append("personnel")
    contexte["personnel"] = stats
    contexte["sources"].append({"type": "historique_personnel", "description": stats["source"]["description"]})
    return contexte


def _ajouter_shap(contexte: dict[str, Any]) -> dict[str, Any]:
    try:
        brut = indicateurs_service.importance_shap_globale()
    except (ModeleIndisponible, IndicateursIndisponibles):
        return _manque(contexte, "shap_global", MESSAGE_SANS_SHAP)
    contexte["blocs"].append("shap")
    contexte["shap"] = brut
    contexte["sources"].append({"type": brut["source"]["type"], "description": brut["source"]["description"]})
    return contexte


def _ajouter_prediction(
    contexte: dict[str, Any], prediction: Prediction, *, avec_recommandations: bool
) -> dict[str, Any]:
    contexte["blocs"].append("prediction")
    contexte["prediction"] = _faits_prediction(prediction)
    _citer_prediction(contexte, prediction)
    if avec_recommandations and prediction.recommandations:
        contexte["blocs"].append("recommandations")
        contexte["recommandations"] = _recommandations(prediction)
    return contexte


def _prediction_demandee(
    db: Session, utilisateur: Utilisateur, prediction_id: int | None, capacite: str
) -> Prediction | None:
    if prediction_id is not None:
        return obtenir_prediction_de(db, utilisateur, prediction_id)
    if capacite in {"explication_prediction_individuelle", "conseils_personnalises", "questions_productivite"}:
        return _derniere_prediction(db, utilisateur)
    return None


def _derniere_prediction(db: Session, utilisateur: Utilisateur) -> Prediction | None:
    return db.scalar(
        select(Prediction)
        .where(Prediction.utilisateur_id == utilisateur.id)
        .order_by(Prediction.cree_le.desc(), Prediction.id.desc())
        .limit(1)
    )


def _faits_prediction(prediction: Prediction) -> dict[str, Any]:
    explication = prediction.explication or {}
    bornage = explication.get("bornage") or {}
    return {
        "id": prediction.id,
        "cree_le": prediction.cree_le,
        "score": prediction.score,
        "niveau": niveau_du_score(prediction.score)["libelle"],
        "score_borne": prediction.score_borne,
        "bornage": bornage.get("message"),
        "avertissement_score": AVERTISSEMENT_ESTIMATION,
        "avertissement_shap": explication.get("avertissement"),
        "contributions": [
            {
                "variable": item.get("variable"),
                "libelle": item.get("libelle"),
                "contribution": item.get("contribution"),
                "sens": item.get("sens"),
                "explication": item.get("explication"),
            }
            for item in explication.get("contributions") or []
            if item.get("contribution") is not None or item.get("explication")
        ],
    }


def _recommandations(prediction: Prediction) -> dict[str, Any]:
    brut = prediction.recommandations or {}
    return {
        "message": brut.get("message"),
        "avertissement": brut.get("avertissement"),
        "score_actuel": brut.get("score_actuel"),
        "score_simule": brut.get("score_simule"),
        "conseils": [
            {
                "titre": conseil["titre"],
                "conseil": conseil["conseil"],
                "mention": conseil["mention"],
                "valeur_actuelle": conseil["valeur_actuelle"],
                "valeur_cible": conseil["valeur_cible"],
                "unite": conseil.get("unite"),
                "gain_estime": conseil["gain_estime"],
            }
            for conseil in brut.get("recommandations") or []
        ],
    }


def _citer_prediction(contexte: dict[str, Any], prediction: Prediction) -> None:
    contexte["sources"].append(
        {
            "type": "prediction",
            "description": f"Prédiction n°{prediction.id} enregistrée sur votre compte.",
        }
    )


def _manque(contexte: dict[str, Any], code: str, message: str) -> dict[str, Any]:
    contexte["suffisant"] = False
    contexte["message_manque"] = message
    contexte["donnees_manquantes"] = [code]
    contexte["blocs"] = []
    return contexte


def _sortie(contexte: dict[str, Any], texte: str) -> dict[str, Any]:
    return {
        "capacite": contexte["capacite"],
        "reponse": texte,
        "sources": contexte["sources"],
        "donnees_manquantes": contexte["donnees_manquantes"],
        "avertissement": AVERTISSEMENT_ASSISTANT,
    }


def _portee_tableau(texte: str) -> str | None:
    personnel = _contient(texte, "évolution", "evolution", "historique", "mes statistiques", "mon suivi", "mes scores")
    kaggle = _contient(
        texte,
        "kaggle",
        "indicateur",
        "corrélation",
        "correlation",
        "répartition",
        "repartition",
        "jeu d'entraînement",
        "jeu d'entrainement",
        "jeu de données",
        "jeu de donnees",
    )
    if "tableau de bord" in texte or (personnel and kaggle):
        return "les_deux"
    if personnel:
        return "personnel"
    if kaggle:
        return "kaggle"
    return None


def _contient(texte: str, *extraits: str) -> bool:
    return any(extrait in texte for extrait in extraits)

