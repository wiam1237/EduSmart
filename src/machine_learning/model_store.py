"""Modèle final : construction, sauvegarde, chargement et prédiction individuelle.

Point d'entrée : ``python -m src.machine_learning.model_store`` depuis la racine du dépôt.

Choix repris de l'étape 3 (``models/optimisation_hyperparametres.json``) : régression
linéaire (``LinearRegression``, ``fit_intercept=True``) sur les variables retenues par
la sélection (``models/selection_variables.json``). Le module vérifie que ces deux
fichiers confirment bien ce choix avant de construire quoi que ce soit.

Un seul ``Pipeline`` scikit-learn
---------------------------------
``preprocesseur`` (``construire_preprocesseur`` limité aux variables retenues) puis
``modele``. Le pipeline reçoit les valeurs brutes saisies dans le formulaire :
l'API n'a rien à transformer elle-même, et le préprocesseur ne peut pas être
oublié ou désynchronisé du modèle.

- Lignes d'ajustement : la partie entraînement de la séparation 80/20 de la
  semaine 1 (même ``random_state``), prise *avant* imputation et normalisation.
  Le préprocesseur et le modèle sont ajustés sur ces lignes seulement.
- Normalisation désactivée : les prédictions d'une ``LinearRegression`` non
  régularisée sont les mêmes avec ou sans, et les coefficients restent en unités
  d'origine (points de score par heure d'étude, par point de stress...), donc
  lisibles dans le tableau de bord.
- Le jeu de validation sert une seule fois, à mesurer le modèle ajusté. Ses métriques
  sont comparées à celles de l'étape 3 : le même modèle sur les mêmes lignes doit
  donner la même RMSE (à l'arrondi numérique près), sinon rien n'est sauvegardé.

Fichiers écrits dans ``models/`` (ignorés par Git) : ``modele_final.joblib`` et
``modele_final.json`` (métadonnées). Ces métadonnées décrivent aussi le formulaire :
variables attendues, dans l'ordre, avec leur type et leurs bornes.

Utilisation par l'API (semaine 4)
---------------------------------
``charger_modele()`` recharge le pipeline après avoir contrôlé la version de
scikit-learn et l'empreinte du fichier. ``predire_un_etudiant(saisie)`` valide la
saisie, prédit et renvoie un score entre 0 et 100, arrondi au centième. Une saisie
invalide lève ``SaisieInvalide`` (sous-classe de ``ValueError``), dont l'attribut
``erreurs`` donne un message par champ, prêt pour une réponse 422.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import numbers
import platform
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Any, Mapping

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import Pipeline

from src.data_processing.contract import EXPECTED_RAW_FILES, raw_directory
from src.data_processing.pipeline import (
    BORNES_VALIDES,
    CIBLE,
    COLONNES_CATEGORIELLES,
    COLONNES_NUMERIQUES,
    RANDOM_STATE,
    TAILLE_VALIDATION,
    construire_preprocesseur,
    preparer,
)
from src.evaluation.metrics import calculer_metriques
from src.paths import project_root

# --- Paramètres -----------------------------------------------------------------

NOM_MODELE_FICHIER = "modele_final.joblib"
NOM_METADONNEES = "modele_final.json"

NOM_DU_MODELE = "linear_regression"
HYPERPARAMETRES = {"fit_intercept": True}
NORMALISER = False

# Le score de productivité est défini entre 0 et 100 et publié au centième.
SCORE_MINIMUM = 0.0
SCORE_MAXIMUM = 100.0
DECIMALES = 2

# Écart de RMSE de validation accepté avec l'étape 3. Le modèle de l'étape 3 voyait des
# variables normalisées : seules les erreurs d'arrondi en virgule flottante (de l'ordre
# de 1e-15) doivent séparer les deux mesures. 1e-6 reste très loin de la RMSE (2,9e-3).
TOLERANCE_COHERENCE_RMSE = 1e-6


class SaisieInvalide(ValueError):
    """Saisie du formulaire refusée. ``erreurs`` associe un message à chaque champ en cause."""

    def __init__(self, erreurs: dict[str, str]) -> None:
        self.erreurs = dict(erreurs)
        super().__init__("Saisie invalide : " + " ; ".join(f"{c} : {m}" for c, m in self.erreurs.items()))


class ModeleIncompatible(RuntimeError):
    """Le fichier du modèle ne peut pas être rechargé sans risque (version ou contenu différents)."""


# --- Lecture des décisions des étapes 2 et 3 -----------------------------------------


def _dossier_modeles(dossier_modeles: Path | None) -> Path:
    return Path(dossier_modeles) if dossier_modeles is not None else project_root() / "models"


def _lire_json(chemin: Path, commande: str) -> dict[str, Any]:
    if not chemin.is_file():
        raise FileNotFoundError(f"{chemin} absent. Lancer d'abord : {commande}")
    return json.loads(chemin.read_text(encoding="utf-8"))


def lire_variables_retenues(dossier_modeles: Path | None = None) -> list[str]:
    """Variables d'origine retenues par la sélection, dans l'ordre du fichier de l'étape 2."""
    # Import local : selection importe xgboost (via training), inutile à l'API.
    from src.machine_learning.selection import NOM_SELECTION

    selection = _lire_json(
        _dossier_modeles(dossier_modeles) / NOM_SELECTION, "python -m src.machine_learning.selection"
    )
    if not selection.get("selection_confirmee"):
        raise ValueError("La sélection des variables n'est pas confirmée : modèle final non construit.")
    variables = list(selection["variables_retenues"])
    inconnues = [v for v in variables if v not in COLONNES_NUMERIQUES + COLONNES_CATEGORIELLES]
    if inconnues or not variables:
        raise ValueError(f"Variables retenues inutilisables : {inconnues or 'liste vide'}")
    return variables


def lire_choix_etape_3(dossier_modeles: Path | None = None) -> dict[str, Any]:
    """Rapport de l'étape 3, après contrôle qu'il désigne bien le modèle construit ici."""
    # Import local : tuning importe xgboost, inutile à l'API.
    from src.machine_learning.tuning import NOM_OPTIMISATION

    rapport = _lire_json(
        _dossier_modeles(dossier_modeles) / NOM_OPTIMISATION, "python -m src.machine_learning.tuning"
    )
    choisi = rapport["choix"]["modele_choisi"]
    if choisi != NOM_DU_MODELE:
        raise ValueError(
            f"L'étape 3 a choisi {choisi}, mais ce module construit {NOM_DU_MODELE} : "
            "mettre à jour model_store.py avant de sauvegarder."
        )
    parametres = rapport["modeles"][NOM_DU_MODELE]["meilleurs_parametres"]
    attendus = {"modele": "LinearRegression", **{f"modele__{k}": v for k, v in HYPERPARAMETRES.items()}}
    if parametres != attendus:
        raise ValueError(f"Réglage de l'étape 3 différent de celui du module : {parametres} au lieu de {attendus}")
    return rapport


# --- Construction ---------------------------------------------------------------------


def construire_modele_final(variables: list[str]) -> Pipeline:
    """Pipeline non ajusté : préprocesseur limité à ``variables``, puis ``LinearRegression``."""
    preprocesseur = construire_preprocesseur(
        normaliser=NORMALISER,
        numeriques=[v for v in variables if v in COLONNES_NUMERIQUES],
        categorielles=[v for v in variables if v in COLONNES_CATEGORIELLES],
    )
    return Pipeline([("preprocesseur", preprocesseur), ("modele", LinearRegression(**HYPERPARAMETRES))])


@dataclass
class ResultatModeleFinal:
    """Pipeline ajusté, métadonnées à sauvegarder et mesures sur la validation."""

    modele: Pipeline
    metadonnees: dict[str, Any]
    X_validation: pd.DataFrame
    y_validation: pd.Series
    predictions_validation: np.ndarray


def _nombre(valeur: Any) -> float | None:
    """Nombre JSON ; l'infini (borne ouverte) devient None."""
    valeur = float(valeur)
    return None if math.isinf(valeur) or math.isnan(valeur) else valeur


def _version(paquet: str) -> str | None:
    try:
        return importlib_metadata.version(paquet)
    except importlib_metadata.PackageNotFoundError:
        return None


def _versions() -> dict[str, str | None]:
    return {
        "python": platform.python_version(),
        "scikit-learn": sklearn.__version__,
        "xgboost": _version("xgboost"),
        "pandas": pd.__version__,
        "numpy": np.__version__,
        "joblib": joblib.__version__,
    }


def _borner(prediction: float) -> float:
    return round(float(min(max(prediction, SCORE_MINIMUM), SCORE_MAXIMUM)), DECIMALES)


def construire_et_evaluer(
    dossier_brut: Path | None = None,
    dossier_modeles: Path | None = None,
    random_state: int = RANDOM_STATE,
) -> ResultatModeleFinal:
    """Ajuste le pipeline final sur l'entraînement, le mesure une fois sur la validation.

    N'écrit aucun fichier. Lève ``ValueError`` si les métriques de validation s'écartent
    de celles de l'étape 3 : ce ne serait alors pas le modèle qui a été choisi.
    """
    variables = lire_variables_retenues(dossier_modeles)
    rapport_etape_3 = lire_choix_etape_3(dossier_modeles)

    dossier_brut = Path(dossier_brut) if dossier_brut is not None else raw_directory()
    absents = [nom for nom in EXPECTED_RAW_FILES if not (dossier_brut / nom).is_file()]
    if absents:
        raise FileNotFoundError(f"Fichiers absents de {dossier_brut} : {', '.join(absents)}")
    # Même préparation ligne à ligne et même séparation que la semaine 1 ; data/raw est lu seulement.
    jeux = preparer(
        pd.read_csv(dossier_brut / "train.csv"),
        pd.read_csv(dossier_brut / "test.csv"),
        pd.read_csv(dossier_brut / "sample_submission.csv"),
        normaliser=NORMALISER,
        taille_validation=TAILLE_VALIDATION,
        random_state=random_state,
    )
    X_ent, y_ent = jeux.X_entrainement_brut[variables], jeux.y_entrainement
    X_val, y_val = jeux.X_validation_brut[variables], jeux.y_validation

    attendues = rapport_etape_3["parametres"]["lignes"]
    if {"entrainement": len(X_ent), "validation": len(X_val)} != attendues:
        raise ValueError(f"Séparation différente de l'étape 3 : {len(X_ent)} / {len(X_val)} lignes au lieu de {attendues}")

    modele = construire_modele_final(variables).fit(X_ent, y_ent)
    predictions = modele.predict(X_val)
    metriques = calculer_metriques(y_val, predictions)

    rmse_etape_3 = rapport_etape_3["modeles"][NOM_DU_MODELE]["validation"]["rmse"]
    ecart = abs(metriques["rmse"] - rmse_etape_3)
    if ecart > TOLERANCE_COHERENCE_RMSE:
        raise ValueError(
            f"RMSE de validation {metriques['rmse']:.6g} différente de l'étape 3 ({rmse_etape_3:.6g}) : "
            "relancer les étapes 1 à 3 avant de sauvegarder."
        )

    regression: LinearRegression = modele.named_steps["modele"]
    preprocesseur = modele.named_steps["preprocesseur"]
    medianes: dict[str, float] = {}
    if "numerique" in preprocesseur.named_transformers_:
        imputeur = preprocesseur.named_transformers_["numerique"].named_steps["imputation"]
        medianes = dict(zip(imputeur.feature_names_in_, imputeur.statistics_))
    colonnes_modele = list(regression.feature_names_in_)

    # Exemple de contrôle : première ligne de validation, prédite seule, comme le fera
    # l'API (une ligne prédite dans un lot peut différer au dernier bit près, le calcul
    # matriciel n'étant pas le même). Le modèle rechargé doit redonner exactement cette
    # prédiction (exigence du cahier des charges).
    exemple = {v: float(X_val.iloc[0][v]) for v in variables}
    prediction_exemple = float(modele.predict(pd.DataFrame([exemple], columns=variables))[0])

    metadonnees: dict[str, Any] = {
        "nom_modele": NOM_DU_MODELE,
        "classe": "sklearn.pipeline.Pipeline(preprocesseur, sklearn.linear_model.LinearRegression)",
        "hyperparametres": {k: v for k, v in regression.get_params().items()},
        "pretraitement": {
            "imputation": "médiane de l'entraînement pour une valeur manquante",
            "normalisation": NORMALISER,
            "medianes_entrainement": {v: float(m) for v, m in medianes.items()},
        },
        "variables": [
            {
                "nom": v,
                "type": "numérique (float)" if v in COLONNES_NUMERIQUES else "catégorielle (str)",
                "bornes_observees_entrainement": {"min": _nombre(X_ent[v].min()), "max": _nombre(X_ent[v].max())},
                "bornes_valides": {"min": _nombre(BORNES_VALIDES[v][0]), "max": _nombre(BORNES_VALIDES[v][1])},
            }
            for v in variables
        ],
        "coefficients": {
            "constante": float(regression.intercept_),
            "par_variable": {c: float(w) for c, w in zip(colonnes_modele, regression.coef_)},
            "unite": "points de score par unité de la variable (variables non normalisées)",
        },
        "metriques_validation": metriques,
        "coherence_etape_3": {
            "rmse_validation_etape_3": rmse_etape_3,
            "ecart_absolu": ecart,
            "tolerance": TOLERANCE_COHERENCE_RMSE,
        },
        "exemple_de_controle": {
            "source": "première ligne du jeu de validation",
            "saisie": exemple,
            "score_reel": float(y_val.iloc[0]),
            "prediction_brute": prediction_exemple,
            "score": _borner(prediction_exemple),
        },
        "sortie": {"cible": CIBLE, "minimum": SCORE_MINIMUM, "maximum": SCORE_MAXIMUM, "decimales": DECIMALES},
        "separation": {
            "taille_validation": TAILLE_VALIDATION,
            "lignes_entrainement": len(X_ent),
            "lignes_validation": len(X_val),
        },
        "random_state": random_state,
        "versions": _versions(),
        "date_entrainement": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "limites": [
            "Jeu synthétique : la cible est une formule linéaire exacte des six variables ; "
            "l'erreur restante correspond à l'arrondi du score au centième.",
            "Les bornes valides sont physiques (0 à 24 h, 0 à 100 %...) ; une saisie hors des bornes "
            "observées reste acceptée mais le modèle y extrapole.",
            "La somme des heures (étude + sommeil + téléphone) peut dépasser 24 h dans l'entraînement : "
            "elle n'est pas contrôlée à la saisie.",
        ],
    }
    return ResultatModeleFinal(modele, metadonnees, X_val, y_val, predictions)


# --- Sauvegarde et chargement --------------------------------------------------------------


def _empreinte(chemin: Path) -> str:
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


def sauvegarder(resultat: ResultatModeleFinal, dossier_modeles: Path | None = None) -> dict[str, Path]:
    """Écrit le pipeline (joblib) et ses métadonnées (JSON, avec l'empreinte SHA-256 du joblib)."""
    dossier = _dossier_modeles(dossier_modeles)
    dossier.mkdir(parents=True, exist_ok=True)
    chemin_modele, chemin_meta = dossier / NOM_MODELE_FICHIER, dossier / NOM_METADONNEES
    joblib.dump(resultat.modele, chemin_modele)
    resultat.metadonnees["fichier_modele"] = {"nom": NOM_MODELE_FICHIER, "sha256": _empreinte(chemin_modele)}
    chemin_meta.write_text(json.dumps(resultat.metadonnees, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"modele": chemin_modele, "metadonnees": chemin_meta}


def charger_metadonnees(dossier_modeles: Path | None = None) -> dict[str, Any]:
    """Relit models/modele_final.json (variables, bornes, coefficients, versions, empreinte)."""
    return _lire_json(_dossier_modeles(dossier_modeles) / NOM_METADONNEES, "python -m src.machine_learning.model_store")


def charger_modele(dossier_modeles: Path | None = None) -> Pipeline:
    """Recharge le pipeline final après contrôle de la version de scikit-learn et du fichier.

    Lève ``ModeleIncompatible`` si scikit-learn n'a pas la version des métadonnées
    (un pipeline rechargé avec une autre version peut échouer ou prédire autrement),
    si le fichier ne correspond pas à son empreinte, ou si les variables attendues
    par le modèle diffèrent de celles des métadonnées.
    """
    dossier = _dossier_modeles(dossier_modeles)
    metadonnees = charger_metadonnees(dossier)
    chemin = dossier / NOM_MODELE_FICHIER
    if not chemin.is_file():
        raise FileNotFoundError(f"{chemin} absent. Lancer d'abord : python -m src.machine_learning.model_store")

    version_entrainement = metadonnees["versions"]["scikit-learn"]
    if version_entrainement != sklearn.__version__:
        raise ModeleIncompatible(
            f"Le modèle a été entraîné avec scikit-learn {version_entrainement}, mais la version installée "
            f"est {sklearn.__version__}. Installer scikit-learn=={version_entrainement} ou réentraîner le "
            "modèle : python -m src.machine_learning.model_store"
        )
    if _empreinte(chemin) != metadonnees["fichier_modele"]["sha256"]:
        raise ModeleIncompatible(
            f"{chemin.name} ne correspond pas à {NOM_METADONNEES} (empreinte SHA-256 différente) : "
            "les deux fichiers doivent venir de la même exécution."
        )
    modele = joblib.load(chemin)
    attendues = [v["nom"] for v in metadonnees["variables"]]
    if not isinstance(modele, Pipeline) or list(getattr(modele, "feature_names_in_", [])) != attendues:
        raise ModeleIncompatible(f"Le modèle rechargé n'attend pas les variables {attendues}.")
    return modele


# Cache : l'API recharge le modèle seulement si l'un des deux fichiers a changé.
_CACHE: dict[str, tuple[tuple[int, int], Pipeline, dict[str, Any]]] = {}


def _modele_en_cache(dossier_modeles: Path | None) -> tuple[Pipeline, dict[str, Any]]:
    dossier = _dossier_modeles(dossier_modeles).resolve()
    chemin_modele, chemin_meta = dossier / NOM_MODELE_FICHIER, dossier / NOM_METADONNEES
    if not chemin_modele.is_file() or not chemin_meta.is_file():
        raise FileNotFoundError(f"Modèle final absent de {dossier}. Lancer : python -m src.machine_learning.model_store")
    signature = (chemin_modele.stat().st_mtime_ns, chemin_meta.stat().st_mtime_ns)
    cle = str(dossier)
    if cle not in _CACHE or _CACHE[cle][0] != signature:
        _CACHE[cle] = (signature, charger_modele(dossier), charger_metadonnees(dossier))
    return _CACHE[cle][1], _CACHE[cle][2]


# --- Prédiction individuelle ----------------------------------------------------------------


def valider_saisie(saisie: Any, metadonnees: Mapping[str, Any]) -> dict[str, float]:
    """Contrôle la saisie et renvoie les valeurs dans l'ordre des variables du modèle.

    Refuse : un champ manquant, un champ inconnu, une valeur non numérique (texte,
    booléen, None), non finie ou hors des bornes valides (bornes incluses).
    Tous les problèmes sont rapportés ensemble.
    """
    if not isinstance(saisie, Mapping):
        raise SaisieInvalide({"saisie": "un dictionnaire champ -> valeur est attendu"})
    variables = {v["nom"]: v for v in metadonnees["variables"]}
    erreurs: dict[str, str] = {}
    for champ in saisie:
        if champ not in variables:
            erreurs[str(champ)] = f"champ inconnu (champs attendus : {', '.join(variables)})"
    valeurs: dict[str, float] = {}
    for nom, description in variables.items():
        if nom not in saisie:
            erreurs[nom] = "champ manquant"
            continue
        valeur = saisie[nom]
        if isinstance(valeur, (bool, np.bool_)) or not isinstance(valeur, numbers.Real):
            erreurs[nom] = f"valeur numérique attendue, reçu {type(valeur).__name__}"
            continue
        valeur = float(valeur)
        if not math.isfinite(valeur):
            erreurs[nom] = "valeur finie attendue"
            continue
        minimum, maximum = description["bornes_valides"]["min"], description["bornes_valides"]["max"]
        if (minimum is not None and valeur < minimum) or (maximum is not None and valeur > maximum):
            erreurs[nom] = f"{valeur:g} hors des bornes [{minimum:g} ; {maximum:g}]"
            continue
        valeurs[nom] = valeur
    if erreurs:
        raise SaisieInvalide(erreurs)
    return valeurs


def predire_un_etudiant(saisie: dict[str, Any], dossier_modeles: Path | None = None) -> float:
    """Score de productivité prédit pour un étudiant, borné à [0 ; 100] et arrondi au centième.

    ``saisie`` contient exactement les variables du modèle (voir ``modele_final.json``).
    Lève ``SaisieInvalide`` si elle est incomplète, contient un champ inconnu ou une
    valeur non numérique ou hors bornes.
    """
    modele, metadonnees = _modele_en_cache(dossier_modeles)
    valeurs = valider_saisie(saisie, metadonnees)
    ligne = pd.DataFrame([valeurs], columns=[v["nom"] for v in metadonnees["variables"]])
    return _borner(modele.predict(ligne)[0])


# --- Exécution complète -----------------------------------------------------------------------


def executer(
    dossier_brut: Path | None = None,
    dossier_modeles: Path | None = None,
    random_state: int = RANDOM_STATE,
) -> ResultatModeleFinal:
    """Construit, évalue, sauvegarde, puis vérifie que le modèle rechargé prédit à l'identique."""
    resultat = construire_et_evaluer(dossier_brut, dossier_modeles, random_state)
    sauvegarder(resultat, dossier_modeles)
    recharge = charger_modele(dossier_modeles)
    if not np.array_equal(recharge.predict(resultat.X_validation), resultat.predictions_validation):
        raise ModeleIncompatible("Le modèle rechargé ne redonne pas exactement les mêmes prédictions.")
    return resultat


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Construit et sauvegarde le modèle final EduSmart.")
    parser.add_argument("--random-state", type=int, default=RANDOM_STATE)
    args = parser.parse_args(arguments)
    resultat = executer(random_state=args.random_state)
    meta = resultat.metadonnees
    print(f"Modèle : {meta['nom_modele']} {meta['hyperparametres']}")
    print("Variables :", [v["nom"] for v in meta["variables"]])
    print("Validation :", {k: round(v, 8) for k, v in meta["metriques_validation"].items() if v is not None})
    print(f"Écart de RMSE avec l'étape 3 : {meta['coherence_etape_3']['ecart_absolu']:.2e}")
    print(f"Écrit : models/{NOM_MODELE_FICHIER}, models/{NOM_METADONNEES}")


if __name__ == "__main__":
    main()
