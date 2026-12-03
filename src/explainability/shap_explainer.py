"""Explicabilité SHAP du modèle final : importance globale et explication individuelle.

Point d'entrée : ``python -m src.explainability.shap_explainer`` depuis la racine du dépôt,
après ``python -m src.machine_learning.model_store``.

Pourquoi c'est exact pour ce modèle
-----------------------------------
Le modèle final est une ``LinearRegression`` (constante ``b``, coefficients ``w``) placée
derrière un préprocesseur qui, pour une saisie complète, laisse les valeurs inchangées
(imputation seulement, pas de normalisation). Avec des variables supposées indépendantes
(``shap.maskers.Independent``), la valeur SHAP de la variable ``j`` pour un étudiant ``x``
vaut exactement ::

    phi_j(x) = w_j * (x_j - moyenne_j)

où ``moyenne_j`` est la moyenne de la variable sur les données de référence, et la valeur
de base vaut ``b + somme_j w_j * moyenne_j`` (la prédiction moyenne sur ces données).
Additivité : ``valeur de base + somme des phi_j = prédiction du modèle``.

Construction (``executer``)
---------------------------
- Données de référence : les lignes d'entraînement du modèle final (séparation 80/20 de
  la semaine 1, même ``random_state``), passées par le préprocesseur du modèle sauvegardé.
  ``shap.LinearExplainer`` reçoit un masqueur ``Independent`` qui garde *toutes* ces
  lignes : avec un simple DataFrame, SHAP n'en tirerait que 100 au hasard et la valeur de
  base dépendrait de ce tirage.
- Contrôles, sinon rien n'est écrit : les valeurs SHAP de ``shap`` sont égales à
  ``coefficient × (valeur − moyenne)`` sur toute la validation, la valeur de base de
  ``shap`` est égale à ``constante + coefficients · moyennes``, l'additivité tient pour
  chaque ligne, et le modèle rechargé retrouve la RMSE de validation de ses métadonnées
  (preuve que ce sont les mêmes lignes).
- Importance globale : moyenne des |SHAP| sur le jeu de validation.

Fichiers écrits dans ``models/`` (ignorés par Git) : ``shap_reference.json`` (valeur de
base, moyennes de référence, coefficients, empreinte du modèle) et
``shap_importance_globale.json``.

Utilisation par l'API
---------------------
``expliquer_un_etudiant(saisie)`` n'importe pas ``shap`` et ne lit aucun CSV : il applique
la formule ci-dessus avec ``shap_reference.json``, après la même validation de saisie que
``predire_un_etudiant``. La réponse est sérialisable en JSON. Le fichier de référence est
refusé (``ModeleIncompatible``) s'il ne provient pas du modèle actuellement sauvegardé.

Limite d'interprétation : ces contributions décrivent le comportement du modèle, qui
reproduit la formule du jeu synthétique. Elles ne mesurent pas un effet causal chez de
vrais étudiants.
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.pipeline import Pipeline

from src.data_processing.contract import EXPECTED_RAW_FILES, raw_directory
from src.data_processing.pipeline import RANDOM_STATE, TAILLE_VALIDATION, preparer
from src.evaluation.metrics import calculer_metriques
from src.machine_learning.model_store import (
    NOM_METADONNEES,
    NOM_MODELE_FICHIER,
    SCORE_MAXIMUM,
    SCORE_MINIMUM,
    ModeleIncompatible,
    _borner,
    _dossier_modeles,
    _lire_json,
    _modele_en_cache,
    charger_metadonnees,
    charger_modele,
    valider_saisie,
)

# --- Paramètres -----------------------------------------------------------------

NOM_REFERENCE = "shap_reference.json"
NOM_IMPORTANCE = "shap_importance_globale.json"

# Écart toléré entre deux calculs de la même quantité (SHAP contre formule, somme des
# contributions contre prédiction). Les scores valent quelques dizaines de points : seules
# les erreurs d'arrondi en virgule flottante (~1e-13) doivent les séparer.
TOLERANCE = 1e-9

# Écart toléré entre la RMSE recalculée et celle des métadonnées (même règle que model_store).
TOLERANCE_RMSE = 1e-6

LIBELLES: dict[str, dict[str, str]] = {
    "study_hours_per_day": {"libelle": "Heures d'étude par jour", "unite": "h"},
    "focus_score": {"libelle": "Score de concentration", "unite": "/100"},
    "sleep_hours": {"libelle": "Heures de sommeil", "unite": "h"},
    "phone_usage_hours": {"libelle": "Temps d'utilisation du téléphone", "unite": "h"},
    "stress_level": {"libelle": "Niveau de stress", "unite": "/10"},
    "attendance_percentage": {"libelle": "Taux de présence", "unite": "%"},
}

AVERTISSEMENT = (
    "Ces contributions décrivent le comportement du modèle, qui reproduit la formule du jeu "
    "de données synthétique. Elles ne mesurent pas l'effet réel (causal) d'un changement "
    "d'habitude chez un étudiant."
)


class ErreurAdditivite(RuntimeError):
    """La valeur de base plus les contributions ne redonnent pas la prédiction du modèle."""


# --- Formule SHAP linéaire --------------------------------------------------------------


def valeurs_shap_lineaires(X: pd.DataFrame | np.ndarray, coefficients: np.ndarray, moyennes: np.ndarray) -> np.ndarray:
    """``coefficient × (valeur − moyenne)`` pour chaque ligne et chaque variable."""
    return (np.asarray(X, dtype=float) - np.asarray(moyennes, dtype=float)) * np.asarray(coefficients, dtype=float)


def _libelle(variable: str) -> dict[str, str]:
    return LIBELLES.get(variable, {"libelle": variable.replace("_", " "), "unite": ""})


def _nombre_fr(valeur: float, decimales: int = 2) -> str:
    texte = f"{valeur:.{decimales}f}".rstrip("0").rstrip(".") if decimales else f"{valeur:.0f}"
    return (texte if texte not in ("-0", "") else "0").replace(".", ",")


def _avec_unite(valeur: float, unite: str) -> str:
    if unite.startswith("/"):
        return f"{_nombre_fr(valeur)}{unite}"
    return f"{_nombre_fr(valeur)} {unite}".rstrip()


# --- Construction de la référence -------------------------------------------------------


@dataclass
class ResultatExplicabilite:
    """Contenu des deux fichiers JSON et objets utiles au notebook (explainer, données, valeurs SHAP)."""

    reference: dict[str, Any]
    importance: dict[str, Any]
    explainer: Any  # shap.LinearExplainer
    X_reference: pd.DataFrame
    X_validation: pd.DataFrame
    y_validation: pd.Series
    valeurs_shap_validation: Any  # shap.Explanation


def _donnees_du_modele(
    metadonnees: dict[str, Any], dossier_brut: Path | None, random_state: int
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """Lignes d'entraînement et de validation du modèle final (valeurs brutes), relues dans data/raw."""
    dossier_brut = Path(dossier_brut) if dossier_brut is not None else raw_directory()
    absents = [nom for nom in EXPECTED_RAW_FILES if not (dossier_brut / nom).is_file()]
    if absents:
        raise FileNotFoundError(f"Fichiers absents de {dossier_brut} : {', '.join(absents)}")
    if random_state != metadonnees["random_state"]:
        raise ValueError(
            f"random_state {random_state} différent de celui du modèle final ({metadonnees['random_state']})."
        )
    jeux = preparer(
        pd.read_csv(dossier_brut / "train.csv"),
        pd.read_csv(dossier_brut / "test.csv"),
        pd.read_csv(dossier_brut / "sample_submission.csv"),
        normaliser=metadonnees["pretraitement"]["normalisation"],
        taille_validation=metadonnees["separation"].get("taille_validation", TAILLE_VALIDATION),
        random_state=random_state,
    )
    variables = [v["nom"] for v in metadonnees["variables"]]
    X_ent, X_val = jeux.X_entrainement_brut[variables], jeux.X_validation_brut[variables]
    attendues = (metadonnees["separation"]["lignes_entrainement"], metadonnees["separation"]["lignes_validation"])
    if (len(X_ent), len(X_val)) != attendues:
        raise ValueError(f"Séparation différente du modèle final : {len(X_ent)} / {len(X_val)} lignes au lieu de {attendues}")
    return X_ent, X_val, jeux.y_validation


def _transformer(modele: Pipeline, X: pd.DataFrame) -> pd.DataFrame:
    """Valeurs telles que la régression les reçoit (sortie du préprocesseur du modèle)."""
    sortie = modele.named_steps["preprocesseur"].transform(X)
    colonnes = list(modele.named_steps["modele"].feature_names_in_)
    return pd.DataFrame(np.asarray(sortie, dtype=float), columns=colonnes, index=X.index)


def construire_explainer(modele: Pipeline, X_reference: pd.DataFrame) -> Any:
    """``shap.LinearExplainer`` de la régression, avec toutes les lignes de ``X_reference`` comme référence.

    ``X_reference`` est déjà passé par le préprocesseur (voir ``_transformer``).
    """
    import shap  # import local : l'API n'a pas besoin de shap pour expliquer une prédiction

    masqueur = shap.maskers.Independent(X_reference, max_samples=len(X_reference))
    return shap.LinearExplainer(modele.named_steps["modele"], masqueur)


def verifier_formule_lineaire(explainer: Any, modele: Pipeline, X_reference: pd.DataFrame, X: pd.DataFrame) -> dict[str, float]:
    """Vérifie que SHAP (``explainer``) et la formule ``w × (x − moyenne)`` donnent les mêmes valeurs.

    ``X_reference`` et ``X`` sont déjà transformés. Contrôle aussi la valeur de base et
    l'additivité sur chaque ligne de ``X``. Lève ``ErreurAdditivite`` en cas d'écart.
    Renvoie les écarts maximaux observés.
    """
    regression = modele.named_steps["modele"]
    coefficients = np.asarray(regression.coef_, dtype=float)
    moyennes = X_reference.to_numpy(dtype=float).mean(axis=0)
    base_formule = float(regression.intercept_ + coefficients @ moyennes)

    explication = explainer(X)
    valeurs_shap = np.asarray(explication.values, dtype=float)
    formule = valeurs_shap_lineaires(X, coefficients, moyennes)
    predictions = regression.predict(X)

    ecarts = {
        "moyennes": float(np.max(np.abs(np.asarray(explainer.mean, dtype=float) - moyennes))),
        "valeur_de_base": abs(float(np.ravel(explainer.expected_value)[0]) - base_formule),
        "valeurs_shap": float(np.max(np.abs(valeurs_shap - formule))),
        "additivite": float(np.max(np.abs(base_formule + formule.sum(axis=1) - predictions))),
    }
    # Tolérance relative pour les moyennes (jusqu'à 100) ; absolue, en points de score, ailleurs.
    if ecarts["moyennes"] > TOLERANCE * max(1.0, float(np.max(np.abs(moyennes)))):
        raise ErreurAdditivite(f"Moyennes de référence de SHAP différentes de celles des données : {ecarts['moyennes']:.3g}")
    for nom in ("valeur_de_base", "valeurs_shap", "additivite"):
        if ecarts[nom] > TOLERANCE:
            raise ErreurAdditivite(f"Écart {nom} = {ecarts[nom]:.3g} entre SHAP et la formule linéaire (tolérance {TOLERANCE:g}).")
    return ecarts


def construire(
    dossier_brut: Path | None = None,
    dossier_modeles: Path | None = None,
    random_state: int = RANDOM_STATE,
) -> ResultatExplicabilite:
    """Construit l'explainer sur le modèle sauvegardé, vérifie la formule, calcule l'importance. N'écrit rien."""
    import shap

    dossier = _dossier_modeles(dossier_modeles)
    modele = charger_modele(dossier)
    metadonnees = charger_metadonnees(dossier)
    variables = [v["nom"] for v in metadonnees["variables"]]

    X_ent_brut, X_val_brut, y_val = _donnees_du_modele(metadonnees, dossier_brut, random_state)

    # Même lignes que le modèle final : il doit retrouver exactement sa RMSE de validation.
    rmse = calculer_metriques(y_val, modele.predict(X_val_brut))["rmse"]
    rmse_attendue = metadonnees["metriques_validation"]["rmse"]
    if abs(rmse - rmse_attendue) > TOLERANCE_RMSE:
        raise ValueError(
            f"RMSE de validation {rmse:.6g} différente de celle du modèle final ({rmse_attendue:.6g}) : "
            "données ou modèle modifiés, relancer python -m src.machine_learning.model_store."
        )

    X_ref, X_val = _transformer(modele, X_ent_brut), _transformer(modele, X_val_brut)
    explainer = construire_explainer(modele, X_ref)
    ecarts = verifier_formule_lineaire(explainer, modele, X_ref, X_val)
    explication_validation = explainer(X_val)

    regression = modele.named_steps["modele"]
    coefficients = {c: float(w) for c, w in zip(regression.feature_names_in_, regression.coef_)}
    moyennes = {c: float(m) for c, m in zip(X_ref.columns, X_ref.to_numpy(dtype=float).mean(axis=0))}
    valeur_de_base = float(np.ravel(explainer.expected_value)[0])
    empreinte = metadonnees["fichier_modele"]["sha256"]
    date = datetime.now(timezone.utc).isoformat(timespec="seconds")

    reference = {
        "methode": "shap.LinearExplainer, masqueur Independent (variables supposées indépendantes)",
        "formule": "contribution = coefficient × (valeur − moyenne de référence) ; "
                   "valeur de base + somme des contributions = prédiction du modèle",
        "donnees_de_reference": {
            "source": "lignes d'entraînement du modèle final (séparation 80/20, avant imputation, puis préprocesseur du modèle)",
            "lignes": len(X_ref),
            "random_state": random_state,
        },
        "variables": variables,
        "valeur_de_base": valeur_de_base,
        "moyennes_reference": moyennes,
        "coefficients": coefficients,
        "constante": float(regression.intercept_),
        "libelles": {v: _libelle(v) for v in variables},
        "sortie": {"minimum": SCORE_MINIMUM, "maximum": SCORE_MAXIMUM, "unite": "points de score de productivité"},
        "verification": {
            "lignes_controlees": len(X_val),
            "jeu_controle": "validation",
            "ecarts_maximaux": ecarts,
            "tolerance": TOLERANCE,
        },
        "fichier_modele": {"nom": NOM_MODELE_FICHIER, "sha256": empreinte},
        "versions": {"shap": shap.__version__},
        "date_creation": date,
        "avertissement": AVERTISSEMENT,
    }

    moyenne_abs = np.abs(np.asarray(explication_validation.values, dtype=float)).mean(axis=0)
    total = float(moyenne_abs.sum())
    ordre = np.argsort(-moyenne_abs, kind="stable")
    importance = {
        "methode": "moyenne des |valeurs SHAP| sur le jeu de validation",
        "unite": "points de score de productivité",
        "lignes": len(X_val),
        "valeur_de_base": valeur_de_base,
        "variables": [
            {
                "rang": rang,
                "variable": variables[j],
                "libelle": _libelle(variables[j])["libelle"],
                "importance_moyenne_abs": float(moyenne_abs[j]),
                "part_pourcent": 100.0 * float(moyenne_abs[j]) / total if total else 0.0,
                "coefficient": coefficients[variables[j]],
                "sens": "augmente le score quand la variable augmente" if coefficients[variables[j]] > 0
                        else "diminue le score quand la variable augmente",
            }
            for rang, j in enumerate(ordre, start=1)
        ],
        "fichier_modele": {"nom": NOM_MODELE_FICHIER, "sha256": empreinte},
        "versions": {"shap": shap.__version__},
        "date_creation": date,
        "avertissement": AVERTISSEMENT,
    }
    return ResultatExplicabilite(reference, importance, explainer, X_ref, X_val, y_val, explication_validation)


def sauvegarder(resultat: ResultatExplicabilite, dossier_modeles: Path | None = None) -> dict[str, Path]:
    """Écrit shap_reference.json et shap_importance_globale.json dans models/ ; renvoie leurs chemins."""
    dossier = _dossier_modeles(dossier_modeles)
    chemins = {"reference": dossier / NOM_REFERENCE, "importance": dossier / NOM_IMPORTANCE}
    for cle, contenu in (("reference", resultat.reference), ("importance", resultat.importance)):
        chemins[cle].write_text(json.dumps(contenu, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    return chemins


def executer(
    dossier_brut: Path | None = None,
    dossier_modeles: Path | None = None,
    random_state: int = RANDOM_STATE,
) -> ResultatExplicabilite:
    """Construit, vérifie, sauvegarde, puis contrôle une explication relue depuis les fichiers."""
    resultat = construire(dossier_brut, dossier_modeles, random_state)
    sauvegarder(resultat, dossier_modeles)
    # Contrôle de bout en bout : l'explication de l'API (sans shap) égale celle de shap.
    exemple = charger_metadonnees(dossier_modeles)["exemple_de_controle"]["saisie"]
    explication = expliquer_un_etudiant(exemple, dossier_modeles)
    ligne = _transformer(charger_modele(dossier_modeles), pd.DataFrame([exemple], columns=resultat.reference["variables"]))
    attendu = dict(zip(ligne.columns, np.asarray(resultat.explainer(ligne).values, dtype=float)[0]))
    ecart = max(abs(c["contribution"] - attendu[c["variable"]]) for c in explication["contributions"])
    if ecart > TOLERANCE:
        raise ErreurAdditivite(f"Explication relue différente de SHAP (écart {ecart:.3g}).")
    return resultat


# --- Explication individuelle (API) -------------------------------------------------------


def charger_reference(dossier_modeles: Path | None = None, metadonnees: dict[str, Any] | None = None) -> dict[str, Any]:
    """Relit ``shap_reference.json`` et vérifie qu'il correspond au modèle sauvegardé."""
    dossier = _dossier_modeles(dossier_modeles)
    reference = _lire_json(dossier / NOM_REFERENCE, "python -m src.explainability.shap_explainer")
    metadonnees = metadonnees if metadonnees is not None else charger_metadonnees(dossier)
    if reference["fichier_modele"]["sha256"] != metadonnees["fichier_modele"]["sha256"]:
        raise ModeleIncompatible(
            f"{NOM_REFERENCE} ne correspond pas au modèle sauvegardé (empreinte différente) : "
            "relancer python -m src.explainability.shap_explainer"
        )
    variables = [v["nom"] for v in metadonnees["variables"]]
    if reference["variables"] != variables or reference["coefficients"] != metadonnees["coefficients"]["par_variable"]:
        raise ModeleIncompatible(f"{NOM_REFERENCE} ne décrit pas les variables ou coefficients de {NOM_METADONNEES}.")
    return reference


def _phrase(libelle: str, unite: str, valeur: float, moyenne: float, contribution: float) -> str:
    position = "au-dessus de" if valeur > moyenne else "en dessous de" if valeur < moyenne else "égal à"
    debut = f"{libelle} : {_avec_unite(valeur, unite)}, {position} la moyenne ({_avec_unite(moyenne, unite)})"
    if contribution == 0:
        return f"{debut} ; sans effet sur le score par rapport à l'étudiant moyen."
    verbe = "augmente" if contribution > 0 else "diminue"
    points = _nombre_fr(abs(contribution))
    return f"{debut} ; {verbe} le score de {points} point{'s' if abs(contribution) >= 2 else ''} par rapport à l'étudiant moyen."


def expliquer_un_etudiant(saisie: dict[str, Any], dossier_modeles: Path | None = None) -> dict[str, Any]:
    """Explication SHAP d'une prédiction individuelle, sérialisable en JSON.

    Même validation que ``predire_un_etudiant`` (``SaisieInvalide`` si la saisie est refusée).
    Renvoie la valeur de base, le score prédit (borné à [0 ; 100] comme celui de
    ``predire_un_etudiant``) et le score brut du modèle, et pour chaque variable sa valeur,
    sa contribution SHAP et son sens, triées par contribution absolue décroissante.
    Lève ``ErreurAdditivite`` si valeur de base + contributions ≠ score brut.
    """
    modele, metadonnees = _modele_en_cache(dossier_modeles)
    reference = charger_reference(dossier_modeles, metadonnees)
    valeurs = valider_saisie(saisie, metadonnees)
    variables = reference["variables"]

    ligne_brute = pd.DataFrame([valeurs], columns=variables)
    ligne = _transformer(modele, ligne_brute).iloc[0]
    prediction_brute = float(modele.predict(ligne_brute)[0])

    coefficients = np.array([reference["coefficients"][v] for v in variables])
    moyennes = np.array([reference["moyennes_reference"][v] for v in variables])
    contributions = valeurs_shap_lineaires(ligne.to_numpy()[None, :], coefficients, moyennes)[0]
    valeur_de_base = float(reference["valeur_de_base"])
    somme = valeur_de_base + float(contributions.sum())
    if not math.isfinite(somme) or abs(somme - prediction_brute) > TOLERANCE:
        raise ErreurAdditivite(
            f"Valeur de base + contributions = {somme!r}, mais le modèle prédit {prediction_brute!r}."
        )

    score = _borner(prediction_brute)
    borne = prediction_brute < SCORE_MINIMUM or prediction_brute > SCORE_MAXIMUM
    details = []
    for j in sorted(range(len(variables)), key=lambda k: (-abs(contributions[k]), k)):
        v, c = variables[j], float(contributions[j])
        lib = reference["libelles"].get(v) or _libelle(v)
        details.append({
            "variable": v,
            "libelle": lib["libelle"],
            "unite": lib["unite"],
            "valeur_saisie": float(valeurs[v]),
            "moyenne_reference": float(moyennes[j]),
            "contribution": c,
            "sens": "augmente" if c > 0 else "diminue" if c < 0 else "neutre",
            "explication": _phrase(lib["libelle"], lib["unite"], float(valeurs[v]), float(moyennes[j]), c),
        })

    return {
        "valeur_de_base": valeur_de_base,
        "score_predit": score,
        "score_brut": prediction_brute,
        "somme_contributions": float(contributions.sum()),
        "score_borne": borne,
        "bornage": (
            {
                "applique": True,
                "message": (
                    f"Le modèle donne {_nombre_fr(prediction_brute)}, hors de l'échelle "
                    f"[{_nombre_fr(SCORE_MINIMUM)} ; {_nombre_fr(SCORE_MAXIMUM)}] : score ramené à {_nombre_fr(score)}. "
                    "Les contributions expliquent le score brut."
                ),
            }
            if borne
            else {"applique": False, "message": None}
        ),
        "unite": "points de score de productivité",
        "contributions": details,
        "avertissement": AVERTISSEMENT,
    }


# --- Point d'entrée ----------------------------------------------------------------------------


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Explicabilité SHAP du modèle final EduSmart.")
    parser.add_argument("--random-state", type=int, default=RANDOM_STATE)
    args = parser.parse_args(arguments)
    resultat = executer(random_state=args.random_state)
    ref = resultat.reference
    print(f"Référence : {ref['donnees_de_reference']['lignes']} lignes d'entraînement ; "
          f"valeur de base = {ref['valeur_de_base']:.4f}")
    print("Écarts maximaux SHAP / formule :", {k: f"{v:.2e}" for k, v in ref["verification"]["ecarts_maximaux"].items()})
    print(f"Importance globale (moyenne des |SHAP| sur {resultat.importance['lignes']} lignes de validation) :")
    for v in resultat.importance["variables"]:
        print(f"  {v['rang']}. {v['variable']:<24} {v['importance_moyenne_abs']:8.4f} pts ({v['part_pourcent']:5.1f} %)")
    print(f"Écrit : models/{NOM_REFERENCE}, models/{NOM_IMPORTANCE}")


if __name__ == "__main__":
    main()
