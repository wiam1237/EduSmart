"""Modèle final et référence SHAP, chargés une seule fois au démarrage de l'API.

Le code ML vit à la racine du dépôt (``src/``) et ses fichiers dans ``models/`` :
l'API ne réentraîne rien et ne recalcule pas SHAP. Elle réutilise
``src.machine_learning.model_store`` (chargement contrôlé, ``predire_un_etudiant``) et
``src.explainability.shap_explainer`` (``expliquer_un_etudiant``), sans importer ``shap``.

Emplacement du code ML
----------------------
La racine du projet est le premier dossier parent qui contient ``src/paths.py`` :
- en local, la racine du dépôt (parent de ``backend/``) ;
- dans Docker, ``/app``, où ``src/`` et ``models/`` sont montés en lecture seule.

Démarrage
---------
``initialiser()`` (appelé par le lifespan de ``app.main``) charge et contrôle :
le pipeline (version de scikit-learn, empreinte du fichier), ses métadonnées, la
référence SHAP (même empreinte de modèle) et l'importance globale, puis prédit
l'exemple de contrôle des métadonnées, qui doit redonner le score enregistré.

En cas d'échec (``models/`` vide, fichier absent ou incompatible), l'API démarre quand
même : l'erreur est journalisée une fois et les routes qui ont besoin du modèle
répondent 503 avec le même message, qui dit quelle commande lancer.

Prédiction (``predire``)
------------------------
``predire_un_etudiant`` donne le score affiché, ``expliquer_un_etudiant`` l'explication
SHAP ; la prédiction est enregistrée avec la saisie, le score brut et borné, l'explication
et la version du modèle (empreinte de ``modele_final.json``). Le niveau (faible / moyen /
élevé) reprend les seuils de productivité de ``indicators.py``. Les recommandations du
moteur ``src.recommendations.engine`` sont calculées et enregistrées avec la prédiction.

Historique : ``lister_predictions`` (la plus récente d'abord, filtrable par utilisateur),
``obtenir_prediction_de`` (404 si la prédiction est celle d'un autre compte) et
``supprimer_prediction``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError
from app.models.prediction import VARIABLES_SAISIES, Prediction
from app.models.utilisateur import Utilisateur

logger = logging.getLogger("pfa.prediction")

COMMANDES_MODELES = (
    "python -m src.machine_learning.model_store, puis python -m src.explainability.shap_explainer "
    "(depuis la racine du dépôt)"
)


class ModeleIndisponible(AppError):
    """Le modèle ou ses fichiers ne sont pas utilisables : réponse 503 avec un message clair."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=503)


# --- Accès au code ML (src/) -----------------------------------------------------------


def trouver_racine_projet(depart: Path | None = None) -> Path:
    """Premier dossier parent de ``depart`` (ce fichier par défaut) qui contient ``src/paths.py``."""
    depart = (depart or Path(__file__)).resolve()
    for parent in depart.parents:
        if (parent / "src" / "paths.py").is_file():
            return parent
    raise ModeleIndisponible(
        "Code ML introuvable : aucun dossier parent de l'API ne contient src/paths.py. "
        "En local, lancer l'API depuis le dépôt complet ; dans Docker, vérifier le volume "
        "./src:/app/src (docker-compose.yml)."
    )


def rendre_src_importable(racine: Path) -> None:
    """Ajoute la racine du projet à ``sys.path`` pour que ``import src...`` fonctionne."""
    chemin = str(racine)
    if chemin not in sys.path:
        sys.path.insert(0, chemin)


def empreinte_fichier(chemin: Path) -> str:
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


# --- Chargement ------------------------------------------------------------------------------


@dataclass(frozen=True)
class ModeleCharge:
    """Tout ce que l'API garde en mémoire du modèle final."""

    dossier_modeles: Path
    modele: Any  # sklearn.pipeline.Pipeline
    metadonnees: dict[str, Any]
    reference_shap: dict[str, Any]
    importance_globale: dict[str, Any]
    # Empreinte SHA-256 de modele_final.json, enregistrée avec chaque prédiction.
    version: str

    @property
    def variables(self) -> list[dict[str, Any]]:
        return list(self.metadonnees["variables"])


def charger(dossier_modeles: Path | None = None) -> ModeleCharge:
    """Charge et contrôle le modèle, sa référence SHAP et l'importance globale.

    Lève ``ModeleIndisponible`` avec un message qui dit quoi faire si quelque chose manque
    ou ne correspond pas.
    """
    racine = trouver_racine_projet()
    rendre_src_importable(racine)
    dossier = Path(dossier_modeles) if dossier_modeles is not None else racine / "models"
    if not dossier.is_dir() or not any(dossier.iterdir()):
        raise ModeleIndisponible(
            f"Aucun modèle entraîné : le dossier {dossier} est vide ou absent. Lancer : {COMMANDES_MODELES}."
        )

    try:
        from src.explainability.shap_explainer import NOM_IMPORTANCE, charger_reference
        from src.machine_learning.model_store import (
            NOM_METADONNEES,
            ModeleIncompatible,
            charger_metadonnees,
            charger_modele,
            predire_un_etudiant,
        )
    except ImportError as exc:  # dépendance absente (scikit-learn, pandas...) dans l'environnement de l'API
        raise ModeleIndisponible(
            f"Impossible d'importer le code ML ({exc}). Installer backend/requirements.txt."
        ) from exc

    try:
        metadonnees = charger_metadonnees(dossier)
        modele = charger_modele(dossier)
        reference = charger_reference(dossier, metadonnees)
        chemin_importance = dossier / NOM_IMPORTANCE
        if not chemin_importance.is_file():
            raise FileNotFoundError(f"{chemin_importance} absent.")
        importance = json.loads(chemin_importance.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ModeleIndisponible(f"Fichier du modèle manquant : {exc} Lancer : {COMMANDES_MODELES}.") from exc
    except ModeleIncompatible as exc:
        raise ModeleIndisponible(f"Modèle inutilisable : {exc}") from exc

    variables = tuple(v["nom"] for v in metadonnees["variables"])
    if variables != VARIABLES_SAISIES:
        raise ModeleIndisponible(
            f"Le modèle attend {list(variables)}, mais la table predictions stocke {list(VARIABLES_SAISIES)} : "
            "mettre à jour app/models/prediction.py et ajouter une migration."
        )
    if importance.get("fichier_modele", {}).get("sha256") != metadonnees["fichier_modele"]["sha256"]:
        raise ModeleIndisponible(
            f"{NOM_IMPORTANCE} ne correspond pas au modèle sauvegardé : relancer "
            "python -m src.explainability.shap_explainer."
        )

    # Contrôle de bout en bout, qui remplit aussi le cache de model_store : l'exemple
    # enregistré à l'entraînement doit redonner exactement le même score.
    exemple = metadonnees["exemple_de_controle"]
    score = predire_un_etudiant(exemple["saisie"], dossier)
    if score != exemple["score"]:
        raise ModeleIndisponible(
            f"L'exemple de contrôle donne {score} au lieu de {exemple['score']} : modèle à réentraîner."
        )

    return ModeleCharge(
        dossier_modeles=dossier,
        modele=modele,
        metadonnees=metadonnees,
        reference_shap=reference,
        importance_globale=importance,
        version=empreinte_fichier(dossier / NOM_METADONNEES),
    )


# --- État partagé par l'API ------------------------------------------------------------------

_modele: ModeleCharge | None = None
_erreur: str | None = None


def initialiser(dossier_modeles: Path | None = None, forcer: bool = False) -> None:
    """Charge le modèle au démarrage. Ne lève pas : un échec est journalisé et mémorisé.

    Sans ``forcer``, un modèle déjà chargé est gardé (les tests démarrent l'API plusieurs fois).
    """
    global _modele, _erreur
    if _modele is not None and not forcer:
        return
    try:
        _modele, _erreur = charger(dossier_modeles), None
    except ModeleIndisponible as exc:
        _modele, _erreur = None, exc.message
        logger.error("Modèle de prédiction indisponible : %s", exc.message)
        return
    logger.info(
        "Modèle chargé : %s, %d variables, version %s.",
        _modele.metadonnees["nom_modele"],
        len(_modele.variables),
        _modele.version[:12],
    )


def obtenir_modele() -> ModeleCharge:
    """Modèle chargé au démarrage ; ``ModeleIndisponible`` (503) sinon."""
    if _modele is None:
        raise ModeleIndisponible(
            _erreur or "Modèle de prédiction non chargé : l'API n'a pas encore démarré."
        )
    return _modele


def etat_modele() -> str:
    """« up » si le modèle est chargé, « down » sinon (route de santé)."""
    return "up" if _modele is not None else "down"


# --- Niveau du score ----------------------------------------------------------------------------

AVERTISSEMENT_ESTIMATION = (
    "Ce score est une estimation produite par un modèle entraîné sur un jeu de données Kaggle "
    "synthétique. Ce n'est ni une note, ni une évaluation, ni un diagnostic : il sert à repérer "
    "les habitudes qui pèsent le plus dans le calcul."
)
LIBELLES_NIVEAUX = {"faible": "Faible", "moyen": "Moyen", "eleve": "Élevé"}


def seuils_niveaux() -> dict[str, float]:
    """Seuils de productivité de ``src/exploratory_analysis/indicators.py`` (les mêmes que le tableau de bord)."""
    rendre_src_importable(trouver_racine_projet())
    from src.exploratory_analysis.indicators import SEUIL_PRODUCTIVITE_ELEVEE, SEUIL_PRODUCTIVITE_FAIBLE

    return {"faible_si_inferieur_a": SEUIL_PRODUCTIVITE_FAIBLE, "eleve_a_partir_de": SEUIL_PRODUCTIVITE_ELEVEE}


def niveau_du_score(score: float) -> dict[str, Any]:
    """Même règle que les indicateurs : < seuil bas → faible ; < seuil haut → moyen ; sinon élevé."""
    seuils = seuils_niveaux()
    if score < seuils["faible_si_inferieur_a"]:
        code = "faible"
    elif score < seuils["eleve_a_partir_de"]:
        code = "moyen"
    else:
        code = "eleve"
    return {"code": code, "libelle": LIBELLES_NIVEAUX[code], "seuils": seuils}


# --- Schéma du formulaire ------------------------------------------------------------------------


def schema_formulaire() -> dict[str, Any]:
    """Champs du formulaire (ordre, libellés, unités, bornes) lus dans ``modele_final.json``."""
    charge = obtenir_modele()
    libelles = charge.reference_shap["libelles"]
    medianes = charge.metadonnees["pretraitement"]["medianes_entrainement"]
    sortie = charge.metadonnees["sortie"]
    return {
        "champs": [
            {
                "nom": v["nom"],
                "libelle": libelles[v["nom"]]["libelle"],
                "unite": libelles[v["nom"]]["unite"],
                "type": "number",
                "minimum": v["bornes_valides"]["min"],
                "maximum": v["bornes_valides"]["max"],
                "minimum_observe": v["bornes_observees_entrainement"]["min"],
                "maximum_observe": v["bornes_observees_entrainement"]["max"],
                "valeur_par_defaut": medianes.get(v["nom"]),
            }
            for v in charge.variables
        ],
        "score": {"minimum": sortie["minimum"], "maximum": sortie["maximum"], "decimales": sortie["decimales"]},
        "niveaux": seuils_niveaux(),
        "avertissement": AVERTISSEMENT_ESTIMATION,
        "version_modele": charge.version,
    }


# --- Prédiction et historique ----------------------------------------------------------------------

TAILLE_PAGE_MAX = 100
CLES_EXPLICATION = ("valeur_de_base", "somme_contributions", "unite", "contributions", "bornage", "avertissement")


class SaisieRefusee(Exception):
    """Saisie refusée par le modèle ; ``erreurs`` associe un message à chaque champ.

    ``prefixe`` situe les champs dans le corps de la requête (par exemple ``("modifications",)``).
    """

    def __init__(self, erreurs: dict[str, str], prefixe: tuple[str, ...] = ()) -> None:
        self.erreurs = dict(erreurs)
        self.prefixe = prefixe
        super().__init__("Saisie refusée : " + ", ".join(self.erreurs))


class PredictionIntrouvable(AppError):
    def __init__(self) -> None:
        super().__init__("Prédiction introuvable.", status_code=404)


def predire(db: Session, utilisateur: Utilisateur, saisie: dict[str, Any]) -> Prediction:
    """Prédit, explique et enregistre une prédiction pour ``utilisateur``.

    Lève ``SaisieRefusee`` (un message par champ) si la saisie ne passe pas la validation
    du modèle, et ``ModeleIndisponible`` (503) si le modèle n'est pas chargé.
    """
    charge = obtenir_modele()
    from src.explainability.shap_explainer import expliquer_un_etudiant
    from src.machine_learning.model_store import SaisieInvalide, predire_un_etudiant

    try:
        score = predire_un_etudiant(saisie, charge.dossier_modeles)
        explication = expliquer_un_etudiant(saisie, charge.dossier_modeles)
    except SaisieInvalide as exc:
        raise SaisieRefusee(exc.erreurs) from None
    if explication["score_predit"] != score:  # les deux fonctions partagent le modèle : jamais attendu
        raise RuntimeError("Score de l'explication différent du score prédit.")
    valeurs = {v: float(saisie[v]) for v in VARIABLES_SAISIES}

    prediction = Prediction(
        utilisateur_id=utilisateur.id,
        **valeurs,
        score_brut=float(explication["score_brut"]),
        score=float(score),
        score_borne=bool(explication["score_borne"]),
        explication={cle: explication[cle] for cle in CLES_EXPLICATION},
        recommandations=calculer_recommandations(charge, valeurs, explication),
        version_modele=charge.version,
    )
    db.add(prediction)
    db.commit()
    db.refresh(prediction)
    logger.info("Prédiction %d enregistrée pour l'utilisateur %d.", prediction.id, utilisateur.id)
    return prediction


def lister_predictions(
    db: Session, page: int = 1, taille: int = 20, utilisateur_id: int | None = None
) -> tuple[list[Prediction], int, int]:
    """Page de prédictions, la plus récente d'abord ; renvoie (éléments, total, nombre de pages).

    ``utilisateur_id`` limite la liste aux prédictions d'un utilisateur (historique personnel
    ou filtre de l'administrateur).
    """
    filtre = [] if utilisateur_id is None else [Prediction.utilisateur_id == utilisateur_id]
    total = db.scalar(select(func.count()).select_from(Prediction).where(*filtre)) or 0
    elements = list(
        db.scalars(
            select(Prediction)
            .options(selectinload(Prediction.utilisateur))
            .where(*filtre)
            .order_by(Prediction.cree_le.desc(), Prediction.id.desc())
            .offset((page - 1) * taille)
            .limit(taille)
        )
    )
    return elements, total, max(1, math.ceil(total / taille))


def obtenir_prediction_de(db: Session, utilisateur: Utilisateur, prediction_id: int) -> Prediction:
    """Prédiction de ``utilisateur`` ; 404 si elle n'existe pas ou appartient à un autre compte.

    Même réponse dans les deux cas : un utilisateur ne peut pas savoir si l'identifiant d'un
    autre existe.
    """
    prediction = db.get(Prediction, prediction_id)
    if prediction is None or prediction.utilisateur_id != utilisateur.id:
        raise PredictionIntrouvable()
    return prediction


def supprimer_prediction(db: Session, prediction: Prediction) -> None:
    db.delete(prediction)
    db.commit()
    logger.info("Prédiction %d supprimée.", prediction.id)


# --- Recommandations et simulation -------------------------------------------------------------


class RecommandationsIndisponibles(AppError):
    def __init__(self) -> None:
        super().__init__(
            "Cette prédiction a été faite avec une autre version du modèle et n'a pas de "
            "recommandations enregistrées : refaire une prédiction pour en obtenir.",
            status_code=409,
        )


def calculer_recommandations(
    charge: ModeleCharge, valeurs: dict[str, float], explication: dict[str, Any]
) -> dict[str, Any]:
    """Recommandations du moteur pour une saisie validée et son explication SHAP."""
    from src.recommendations.engine import recommander

    return recommander(valeurs, explication, charge.metadonnees["coefficients"]["par_variable"])


def recommandations_de(prediction: Prediction) -> dict[str, Any]:
    """Recommandations enregistrées ; recalculées pour une prédiction antérieure à la migration 0002.

    Le recalcul utilise la saisie et l'explication enregistrées, seulement si la prédiction
    vient du modèle actuellement chargé (sinon 409 : les coefficients ont pu changer).
    """
    if prediction.recommandations is not None:
        return prediction.recommandations
    charge = obtenir_modele()
    if prediction.version_modele != charge.version:
        raise RecommandationsIndisponibles()
    return calculer_recommandations(charge, prediction.saisie, prediction.explication)


def simuler(
    db: Session,
    utilisateur: Utilisateur,
    modifications: dict[str, Any],
    prediction_id: int | None = None,
    base: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Score estimé après modification de certaines valeurs, sans rien enregistrer.

    Départ : une prédiction de ``utilisateur`` (404 sinon) ou une saisie complète ``base``.
    Lève ``SaisieRefusee`` (champs situés sous ``base`` ou ``modifications``).
    """
    charge = obtenir_modele()
    from src.machine_learning.model_store import SaisieInvalide, predire_un_etudiant, valider_saisie
    from src.recommendations.engine import MENTION, valeurs_hors_plage_saine

    if prediction_id is not None:
        depart = obtenir_prediction_de(db, utilisateur, prediction_id).saisie
    else:
        try:
            depart = valider_saisie(base, charge.metadonnees)
        except SaisieInvalide as exc:
            raise SaisieRefusee(exc.erreurs, ("base",)) from None
    try:
        simulee = valider_saisie({**depart, **modifications}, charge.metadonnees)
    except SaisieInvalide as exc:
        raise SaisieRefusee(exc.erreurs, ("modifications",)) from None

    score_initial = predire_un_etudiant(depart, charge.dossier_modeles)
    score_simule = predire_un_etudiant(simulee, charge.dossier_modeles)
    coefficients = charge.metadonnees["coefficients"]["par_variable"]
    libelles = charge.reference_shap["libelles"]
    variations = [
        {
            "variable": v,
            "libelle": libelles[v]["libelle"],
            "unite": libelles[v]["unite"],
            "valeur_initiale": depart[v],
            "valeur_simulee": simulee[v],
            "effet_estime": coefficients[v] * (simulee[v] - depart[v]),
        }
        for v in VARIABLES_SAISIES
        if simulee[v] != depart[v]
    ]
    variations.sort(key=lambda x: -abs(x["effet_estime"]))
    return {
        "prediction_id": prediction_id,
        "score_initial": score_initial,
        "score_simule": score_simule,
        "ecart": round(score_simule - score_initial, 2),
        "niveau_initial": niveau_du_score(score_initial),
        "niveau_simule": niveau_du_score(score_simule),
        "variations": variations,
        "avertissements": valeurs_hors_plage_saine(simulee),
        "mention": MENTION,
    }
