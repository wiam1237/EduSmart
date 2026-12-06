"""Tableau de bord : indicateurs du jeu Kaggle, importance SHAP globale et statistiques personnelles.

Deux sources, jamais mélangées :

- **Jeu Kaggle** (``indicateurs_kaggle``, ``importance_shap_globale``) : la partie
  entraînement du jeu préparé (``data/processed/X_train.csv`` et ``y_train.csv``, 80 % de
  ``train.csv``) et l'importance SHAP calculée sur la validation. Ces chiffres décrivent
  des données synthétiques, pas les utilisateurs de la plateforme.
- **Historique personnel** (``statistiques_personnelles``) : les prédictions enregistrées
  par l'utilisateur connecté, lues en base à chaque appel.

Les indicateurs Kaggle sont calculés une seule fois au démarrage par
``src.exploratory_analysis.indicators.calculer_indicateurs``. Le jeu préparé est
normalisé (``rapport_preparation.json`` : ``normaliser``) : les variables numériques sont
ramenées à leurs unités d'origine avec le ``StandardScaler`` de ``models/preprocesseur.joblib``
(arrondi à 1e-6, ce qui redonne exactement les valeurs de ``train.csv``). Si ``data/processed``
manque, l'API démarre quand même et la route répond 503 avec la commande à lancer.

Après un import validé et recalculé par l'administrateur (``app.services.jeux_donnees``),
les indicateurs peuvent venir du jeu importé : le marqueur ``<dossier des imports>/actif.json``
désigne alors le dossier ``data/imports/<n°>/processed`` (jeu préparé et préprocesseur de cet
import). Sans marqueur, la source reste ``data/processed``. Le modèle de prédiction, lui,
n'est jamais remplacé automatiquement.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import AppError
from app.models.prediction import Prediction
from app.models.utilisateur import Utilisateur
from app.services.prediction import (
    niveau_du_score,
    obtenir_modele,
    rendre_src_importable,
    trouver_racine_projet,
)

logger = logging.getLogger("pfa.indicateurs")

COMMANDE_PIPELINE = "python -m src.data_processing.pipeline (depuis la racine du dépôt)"
FICHIERS_PREPARES = ("X_train.csv", "y_train.csv", "rapport_preparation.json")
NOM_PREPROCESSEUR = "preprocesseur.joblib"
# Marqueur de l'import actif, dans le dossier des imports.
FICHIER_IMPORT_ACTIF = "actif.json"
# Arrondi après dénormalisation : supprime l'erreur flottante (focus_score = 49,9999999 → 50).
DECIMALES_DENORMALISATION = 6
# Points de l'évolution personnelle renvoyés (les plus récents).
POINTS_EVOLUTION_MAX = 50

AVERTISSEMENT_KAGGLE = (
    "Indicateurs du jeu Kaggle synthétique utilisé pour entraîner le modèle. Ils ne décrivent "
    "ni les utilisateurs de la plateforme ni leurs prédictions. Les facteurs associés sont des "
    "corrélations, pas des causes."
)
AVERTISSEMENT_IMPORT = (
    "Indicateurs du train.csv importé par un administrateur (format du jeu Kaggle). Ils ne "
    "décrivent ni les utilisateurs de la plateforme ni leurs prédictions, et le modèle de "
    "prédiction n'est pas réentraîné automatiquement. Les facteurs associés sont des "
    "corrélations, pas des causes."
)
AVERTISSEMENT_PERSONNEL = (
    "Statistiques calculées sur vos seules prédictions enregistrées. Chaque score est une "
    "estimation du modèle à partir de vos saisies, pas une mesure."
)


class IndicateursIndisponibles(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=503)


# --- Indicateurs du jeu Kaggle -----------------------------------------------------------


def charger_jeu_prepare(
    racine: Path | None = None,
    dossier: Path | None = None,
    chemin_preprocesseur: Path | None = None,
) -> tuple[Any, dict[str, Any]]:
    """Jeu d'entraînement préparé en unités d'origine (variables + cible) et sa description.

    Par défaut : ``data/processed`` et ``models/preprocesseur.joblib``. Un import de
    l'administrateur passe son propre dossier préparé et son préprocesseur.
    """
    racine = racine or trouver_racine_projet()
    rendre_src_importable(racine)
    import joblib
    import numpy as np
    import pandas as pd
    import sklearn

    from src.data_processing.pipeline import CIBLE

    dossier = dossier or racine / "data" / "processed"
    absents = [nom for nom in FICHIERS_PREPARES if not (dossier / nom).is_file()]
    if absents:
        raise IndicateursIndisponibles(
            f"Jeu Kaggle préparé absent ({', '.join(absents)} manquant dans {dossier}). Lancer : {COMMANDE_PIPELINE}."
        )

    rapport = json.loads((dossier / "rapport_preparation.json").read_text(encoding="utf-8"))
    X = pd.read_csv(dossier / "X_train.csv")
    y = pd.read_csv(dossier / "y_train.csv")
    if len(X) != len(y) or CIBLE not in y.columns:
        raise IndicateursIndisponibles(
            f"X_train.csv ({len(X)} lignes) et y_train.csv ({len(y)} lignes) ne correspondent pas. "
            f"Relancer : {COMMANDE_PIPELINE}."
        )

    normalise = bool(rapport["parametres"]["normaliser"])
    if normalise:
        chemin = chemin_preprocesseur or racine / "models" / NOM_PREPROCESSEUR
        if not chemin.is_file():
            raise IndicateursIndisponibles(
                f"{chemin} absent : impossible de ramener le jeu préparé à ses unités. Lancer : {COMMANDE_PIPELINE}."
            )
        version = rapport["parametres"].get("version_scikit_learn")
        if version != sklearn.__version__:
            raise IndicateursIndisponibles(
                f"{NOM_PREPROCESSEUR} vient de scikit-learn {version}, installé : {sklearn.__version__}. "
                f"Relancer : {COMMANDE_PIPELINE}."
            )
        numerique = joblib.load(chemin).named_transformers_["numerique"]
        echelle = numerique.named_steps["normalisation"]
        colonnes = list(echelle.feature_names_in_)
        X[colonnes] = np.round(
            X[colonnes].to_numpy() * echelle.scale_ + echelle.mean_, DECIMALES_DENORMALISATION
        )

    description = {
        "type": "jeu_kaggle",
        "description": "Partie entraînement du jeu Kaggle préparé (data/processed), 80 % de train.csv.",
        "lignes": int(len(X)),
        "unites": "d'origine (normalisation inversée)" if normalise else "d'origine",
    }
    return pd.concat([X, y[[CIBLE]]], axis=1), description


def calculer(racine: Path | None = None, import_actif: dict[str, Any] | None = None) -> dict[str, Any]:
    """Réponse complète de /dashboard/indicators (source, avertissement, indicateurs).

    ``import_actif`` (``{"import_id": n, "dossier": "data/imports/0001"}``) : indicateurs
    calculés sur le jeu préparé de cet import au lieu de ``data/processed``.
    """
    racine = racine or trouver_racine_projet()
    if import_actif is None:
        df, source = charger_jeu_prepare(racine)
        avertissement = AVERTISSEMENT_KAGGLE
    else:
        prepare = racine / import_actif["dossier"] / "processed"
        df, source = charger_jeu_prepare(racine, prepare, prepare / NOM_PREPROCESSEUR)
        source.update(
            type="jeu_importe",
            description=(
                f"Partie entraînement (80 %) du train.csv importé n°{import_actif['import_id']} "
                f"({import_actif['dossier']}), préparé par le pipeline."
            ),
            import_id=int(import_actif["import_id"]),
        )
        avertissement = AVERTISSEMENT_IMPORT
    from src.exploratory_analysis.indicators import calculer_indicateurs

    return {"source": source, "avertissement": avertissement, "indicateurs": calculer_indicateurs(df)}


# --- Import actif (marqueur actif.json) ------------------------------------------------------


def lire_import_actif() -> dict[str, Any] | None:
    """Import dont les indicateurs sont servis, ou None (source par défaut : data/processed)."""
    chemin = settings.dossier_imports / FICHIER_IMPORT_ACTIF
    if not chemin.is_file():
        return None
    try:
        marqueur = json.loads(chemin.read_text(encoding="utf-8"))
        return {"import_id": int(marqueur["import_id"]), "dossier": str(marqueur["dossier"])}
    except (ValueError, KeyError, TypeError):
        logger.error("Marqueur %s illisible : source par défaut (data/processed).", chemin)
        return None


def _ecrire_marqueur(import_actif: dict[str, Any] | None) -> None:
    chemin = settings.dossier_imports / FICHIER_IMPORT_ACTIF
    if import_actif is None:
        chemin.unlink(missing_ok=True)
        return
    chemin.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin.with_suffix(".tmp")
    provisoire.write_text(json.dumps(import_actif, ensure_ascii=False), encoding="utf-8")
    os.replace(provisoire, chemin)  # remplacement atomique


def activer_import(import_id: int, dossier: str, racine: Path | None = None) -> dict[str, Any]:
    """Calcule les indicateurs de l'import, puis seulement le déclare actif. Lève AppError sinon."""
    global _indicateurs, _erreur
    import_actif = {"import_id": int(import_id), "dossier": dossier}
    resultat = calculer(racine, import_actif)
    _ecrire_marqueur(import_actif)
    _indicateurs, _erreur = resultat, None
    logger.info("Indicateurs servis depuis l'import n°%d (%d lignes).", import_id, resultat["source"]["lignes"])
    return resultat


def desactiver_import(racine: Path | None = None) -> None:
    """Revient aux indicateurs de data/processed."""
    _ecrire_marqueur(None)
    initialiser(racine, forcer=True)


_indicateurs: dict[str, Any] | None = None
_erreur: str | None = None


def initialiser(racine: Path | None = None, forcer: bool = False) -> None:
    """Calcule les indicateurs au démarrage. Ne lève pas : un échec est journalisé et mémorisé.

    Si un import est actif mais que son dossier est inutilisable, la source par défaut
    (data/processed) est utilisée, et l'erreur est journalisée.
    """
    global _indicateurs, _erreur
    if _indicateurs is not None and not forcer:
        return
    import_actif = lire_import_actif()
    if import_actif is not None:
        try:
            _indicateurs, _erreur = calculer(racine, import_actif), None
            logger.info("Indicateurs calculés depuis l'import n°%d.", import_actif["import_id"])
            return
        except AppError as exc:
            logger.error("Import actif n°%d inutilisable (%s) : retour à data/processed.",
                         import_actif["import_id"], exc.message)
    try:
        _indicateurs, _erreur = calculer(racine), None
    except AppError as exc:
        _indicateurs, _erreur = None, exc.message
        logger.error("Indicateurs du tableau de bord indisponibles : %s", exc.message)
        return
    logger.info("Indicateurs du jeu Kaggle calculés (%d lignes).", _indicateurs["source"]["lignes"])


def indicateurs_kaggle() -> dict[str, Any]:
    if _indicateurs is None:
        raise IndicateursIndisponibles(_erreur or "Indicateurs non calculés : l'API n'a pas encore démarré.")
    return _indicateurs


def importance_shap_globale() -> dict[str, Any]:
    """Importance SHAP globale du modèle chargé (moyenne des |SHAP| sur la validation Kaggle)."""
    charge = obtenir_modele()
    importance = charge.importance_globale
    return {
        "source": {
            "type": "jeu_kaggle",
            "description": f"Jeu de validation Kaggle ({importance['lignes']} lignes), modèle final.",
            "lignes": importance["lignes"],
        },
        "methode": importance["methode"],
        "unite": importance["unite"],
        "valeur_de_base": importance["valeur_de_base"],
        "variables": importance["variables"],
        "avertissement": importance["avertissement"],
        "version_modele": charge.version,
    }


# --- Statistiques personnelles ---------------------------------------------------------------


def statistiques_personnelles(db: Session, utilisateur: Utilisateur) -> dict[str, Any]:
    """Nombre de prédictions, dernier score et évolution, pour le seul utilisateur connecté."""
    filtre = Prediction.utilisateur_id == utilisateur.id
    nombre, moyenne, meilleur, plus_bas = db.execute(
        select(func.count(), func.avg(Prediction.score), func.max(Prediction.score), func.min(Prediction.score))
        .where(filtre)
    ).one()
    recentes = list(
        db.scalars(
            select(Prediction)
            .where(filtre)
            .order_by(Prediction.cree_le.desc(), Prediction.id.desc())
            .limit(POINTS_EVOLUTION_MAX)
        )
    )
    evolution = [{"id": p.id, "cree_le": p.cree_le, "score": p.score} for p in reversed(recentes)]
    derniere = recentes[0] if recentes else None
    return {
        "source": {"type": "historique_personnel", "description": "Vos prédictions enregistrées."},
        "avertissement": AVERTISSEMENT_PERSONNEL,
        "nombre_predictions": int(nombre),
        "dernier_score": derniere.score if derniere else None,
        "dernier_niveau": niveau_du_score(derniere.score) if derniere else None,
        "derniere_prediction_le": derniere.cree_le if derniere else None,
        "variation_depuis_precedente": (
            round(recentes[0].score - recentes[1].score, 2) if len(recentes) >= 2 else None
        ),
        "score_moyen": round(float(moyenne), 2) if moyenne is not None else None,
        "meilleur_score": meilleur,
        "score_le_plus_bas": plus_bas,
        "evolution": evolution,
    }
