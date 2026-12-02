"""Pipeline de préparation des données, dans l'ordre de ``PIPELINE_STEPS``.

Point d'entrée : ``python -m src.data_processing.pipeline`` depuis la racine du dépôt.

Le pipeline lit ``data/raw/train.csv``, ``data/raw/test.csv`` et
``data/raw/sample_submission.csv`` sans jamais les modifier. Il écrit uniquement
dans ``data/processed/`` (jeux préparés et rapport) et dans ``models/``
(préprocesseur ajusté). Ces deux dossiers sont ignorés par Git.

Décisions issues du notebook 01 (sections 1 et 2)
-------------------------------------------------
- ``id`` et ``student_id`` sont retirés des variables explicatives : ce sont des
  identifiants (``student_id`` = ``id`` + 1). ``id`` de ``test`` est conservé à part
  pour ``sample_submission``.
- ``final_grade`` est retirée des variables explicatives : sa corrélation avec la
  cible est nulle (r = 0,000) et une note finale n'est pas connue au moment où la
  plateforme prédit la productivité. La garder obligerait le formulaire de
  prédiction à demander une information indisponible.
- Les autres variables sont gardées, même sans association avec la cible :
  la sélection des variables appartient à ``src/machine_learning/`` (semaine 2).
- Les lignes dont la somme des heures dépasse 24 h ne sont pas supprimées :
  c'est une limite du jeu synthétique, signalée dans le rapport.
- Valeurs aberrantes au sens de l'IQR : aucune suppression. Seules les valeurs
  *impossibles* (hors des bornes de ``BORNES_VALIDES``) sont écartées : remplacées
  par une valeur manquante puis imputées pour une variable explicative, ligne
  retirée si c'est la cible qui est impossible.
- Manquants et doublons sont absents du jeu actuel, mais traités quand même :
  l'administrateur pourra remplacer le jeu.

Prévention des fuites de données
--------------------------------
Les étapes ligne à ligne (cible manquante, doublons, valeurs impossibles) n'utilisent
aucune statistique du jeu : elles sont appliquées avant la séparation. Imputation,
encodage et normalisation apprennent des statistiques (médiane, modalités, moyenne,
écart-type) : le ``ColumnTransformer`` qui les porte est ajusté **uniquement** sur la
partie entraînement, puis appliqué tel quel à la validation et à ``test``.
Le rapport suit l'ordre de ``PIPELINE_STEPS`` ; l'exécution réelle ajuste les
transformations après la séparation.

Normalisation
-------------
Activable par ``normaliser`` (option ``--sans-normalisation`` en ligne de commande).
- Les arbres (Decision Tree, Random Forest, XGBoost) n'en ont pas besoin : une
  transformation monotone ne change pas leurs découpages. La désactiver garde les
  unités d'origine, plus lisibles dans les explications.
- Pour la régression linéaire, elle rend les coefficients comparables entre
  variables. Les prédictions d'une ``LinearRegression`` non régularisée restent les
  mêmes avec ou sans normalisation ; elle devient indispensable pour une
  régression régularisée (Ridge, Lasso) ou entraînée par descente de gradient.
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.data_processing.contract import (
    EXPECTED_RAW_FILES,
    PIPELINE_STEPS,
    processed_directory,
    raw_directory,
)
from src.paths import project_root

# --- Colonnes ------------------------------------------------------------------

CIBLE = "productivity_score"
COLONNE_ID = "id"

COLONNES_RETIREES = {
    "id": "Identifiant technique, conservé à part pour sample_submission.",
    "student_id": "Identifiant redondant : toujours égal à id + 1.",
    "final_grade": (
        "Corrélation nulle avec la cible (r = 0,000) et note inconnue au moment de "
        "prédire : risque de fuite de données sur le plan du sens."
    ),
}

COLONNES_CATEGORIELLES = ("gender",)
COLONNES_NUMERIQUES = (
    "age",
    "study_hours_per_day",
    "sleep_hours",
    "phone_usage_hours",
    "social_media_hours",
    "youtube_hours",
    "gaming_hours",
    "breaks_per_day",
    "coffee_intake_mg",
    "exercise_minutes",
    "assignments_completed",
    "attendance_percentage",
    "stress_level",
    "focus_score",
)
COLONNES_EXPLICATIVES = COLONNES_NUMERIQUES + COLONNES_CATEGORIELLES

# Bornes physiques ou de définition (notebook 01, section 1.6). Bornes incluses.
BORNES_VALIDES: dict[str, tuple[float, float]] = {
    "age": (15, 60),
    "study_hours_per_day": (0, 24),
    "sleep_hours": (0, 24),
    "phone_usage_hours": (0, 24),
    "social_media_hours": (0, 24),
    "youtube_hours": (0, 24),
    "gaming_hours": (0, 24),
    "breaks_per_day": (0, math.inf),
    "coffee_intake_mg": (0, math.inf),
    "exercise_minutes": (0, 1440),
    "assignments_completed": (0, math.inf),
    "attendance_percentage": (0, 100),
    "stress_level": (1, 10),
    "focus_score": (0, 100),
    CIBLE: (0, 100),
}

# --- Paramètres par défaut -----------------------------------------------------

TAILLE_VALIDATION = 0.2
RANDOM_STATE = 42
NOM_PREPROCESSEUR = "preprocesseur.joblib"
NOM_RAPPORT = "rapport_preparation.json"

DESCRIPTIONS_ETAPES = {
    "import_train_test_sample_submission": "Lecture des trois fichiers de data/raw.",
    "exploration_validation": (
        "Contrôle des colonnes attendues, conversion numérique (une valeur non numérique "
        "devient manquante) et alignement de test sur l'ordre des id de sample_submission."
    ),
    "missing_values": (
        "Lignes de train sans cible écartées. Valeurs manquantes des variables explicatives "
        "imputées (médiane pour les numériques, modalité la plus fréquente pour gender), "
        "apprises sur l'entraînement seul. Les comptes incluent les valeurs impossibles "
        "remplacées par une valeur manquante."
    ),
    "duplicates": (
        "Lignes de train identiques hors identifiants écartées (la première est gardée). "
        "Les lignes de test ne sont jamais retirées : chaque id doit recevoir une prédiction."
    ),
    "outliers": (
        "Valeurs impossibles d'une variable explicative remplacées par une valeur manquante "
        "(puis imputées) ; ligne de train écartée si la cible est impossible. "
        "Valeurs aberrantes au sens de l'IQR comptées sans suppression."
    ),
    "categorical_encoding": (
        "gender encodé en one-hot. Une modalité inconnue de l'entraînement donne une ligne "
        "de zéros au lieu d'une erreur."
    ),
    "numeric_normalization": (
        "Standardisation (moyenne 0, écart-type 1) apprise sur l'entraînement, si elle est activée."
    ),
    "train_evaluation_split": "Séparation aléatoire entraînement / validation de train.csv.",
    "store_processed": "Écriture des jeux préparés, du rapport et du préprocesseur ajusté.",
}


@dataclass(frozen=True)
class JeuxPrepares:
    """Résultat de la préparation, avant écriture sur disque."""

    X_entrainement: pd.DataFrame
    y_entrainement: pd.Series
    X_validation: pd.DataFrame
    y_validation: pd.Series
    X_test: pd.DataFrame
    ids_test: pd.Series
    preprocesseur: ColumnTransformer
    rapport: dict[str, Any]
    # Mêmes lignes que X_entrainement et X_validation, avant imputation, encodage et
    # normalisation (valeurs impossibles déjà remplacées par une valeur manquante).
    # Le modèle final (src/machine_learning/model_store.py) s'ajuste sur ces lignes brutes.
    X_entrainement_brut: pd.DataFrame | None = None
    X_validation_brut: pd.DataFrame | None = None


# --- Construction du préprocesseur ----------------------------------------------


def construire_preprocesseur(
    normaliser: bool = True,
    numeriques: tuple[str, ...] | list[str] = COLONNES_NUMERIQUES,
    categorielles: tuple[str, ...] | list[str] = COLONNES_CATEGORIELLES,
) -> ColumnTransformer:
    """ColumnTransformer non ajusté : imputation, one-hot de gender, normalisation optionnelle.

    Par défaut, il traite les 15 variables explicatives de la semaine 1. Le modèle final
    lui passe les seules variables retenues par la sélection : une branche sans colonne
    (par exemple aucune variable catégorielle retenue) est omise.
    """
    inconnues = sorted(set(numeriques) - set(COLONNES_NUMERIQUES)) + sorted(
        set(categorielles) - set(COLONNES_CATEGORIELLES)
    )
    if inconnues:
        raise ValueError(f"Variables inconnues du pipeline : {', '.join(inconnues)}")
    if not numeriques and not categorielles:
        raise ValueError("Aucune variable explicative à transformer.")
    numerique = Pipeline([
        ("imputation", SimpleImputer(strategy="median")),
        ("normalisation", StandardScaler() if normaliser else "passthrough"),
    ])
    categorielle = Pipeline([
        ("imputation", SimpleImputer(strategy="most_frequent")),
        ("encodage", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
    ])
    branches = []
    if numeriques:
        branches.append(("numerique", numerique, list(numeriques)))
    if categorielles:
        branches.append(("categorielle", categorielle, list(categorielles)))
    preprocesseur = ColumnTransformer(
        branches,
        remainder="drop",
        verbose_feature_names_out=False,
    )
    return preprocesseur.set_output(transform="pandas")


# --- Étapes ligne à ligne (sans statistique apprise) ----------------------------


def _verifier_colonnes(df: pd.DataFrame, attendues: tuple[str, ...], nom: str) -> None:
    absentes = [c for c in attendues if c not in df.columns]
    if absentes:
        raise ValueError(f"Colonnes absentes de {nom} : {', '.join(absentes)}")


def _convertir_types(df: pd.DataFrame, numeriques: tuple[str, ...]) -> tuple[pd.DataFrame, int]:
    """Convertit les colonnes numériques ; renvoie le jeu et le nombre de lignes touchées."""
    df = df.copy()
    lignes_touchees = pd.Series(False, index=df.index)
    for c in numeriques:
        converti = pd.to_numeric(df[c], errors="coerce")
        lignes_touchees |= converti.isna() & df[c].notna()
        df[c] = converti
    for c in COLONNES_CATEGORIELLES:
        # Type objet : SimpleImputer et OneHotEncoder le traitent sans ambiguïté.
        df[c] = df[c].astype(object).where(df[c].notna(), np.nan)
    return df, int(lignes_touchees.sum())


def _aligner_sur_sample_submission(
    test: pd.DataFrame, sample_submission: pd.DataFrame
) -> tuple[pd.DataFrame, int]:
    """Range test dans l'ordre des id de sample_submission ; renvoie le jeu et le nombre de lignes déplacées.

    Lève une erreur si les deux fichiers ne contiennent pas exactement les mêmes id,
    ou si un id est répété : la soumission ne pourrait pas être construite.
    """
    if COLONNE_ID not in sample_submission.columns:
        raise ValueError("sample_submission ne contient pas de colonne id.")
    ids_test, ids_soumission = test[COLONNE_ID], sample_submission[COLONNE_ID]
    if ids_test.duplicated().any() or ids_soumission.duplicated().any():
        raise ValueError("id répétés dans test ou sample_submission : alignement impossible.")
    if set(ids_test) != set(ids_soumission):
        raise ValueError("test et sample_submission ne contiennent pas les mêmes id.")
    aligne = test.set_index(COLONNE_ID, drop=False).loc[ids_soumission.to_numpy()].reset_index(drop=True)
    deplacees = int((ids_test.to_numpy() != aligne[COLONNE_ID].to_numpy()).sum())
    return aligne, deplacees


def _masque_impossible(df: pd.DataFrame, colonnes: tuple[str, ...]) -> pd.DataFrame:
    """True là où une valeur renseignée sort de ses bornes valides."""
    return pd.DataFrame(
        {c: df[c].notna() & ~df[c].between(*BORNES_VALIDES[c]) for c in colonnes},
        index=df.index,
    )


def _compter_iqr(df: pd.DataFrame, colonnes: tuple[str, ...]) -> dict[str, int]:
    """Valeurs hors [Q1 - 1,5 IQR ; Q3 + 1,5 IQR], pour information seulement."""
    comptes = {}
    for c in colonnes:
        q1, q3 = df[c].quantile([0.25, 0.75])
        ecart = q3 - q1
        comptes[c] = int((~df[c].between(q1 - 1.5 * ecart, q3 + 1.5 * ecart) & df[c].notna()).sum())
    return comptes


def _lignes_avec_manquants(X: pd.DataFrame) -> int:
    return int(X.isna().any(axis=1).sum())


# --- Préparation (sans entrée-sortie) --------------------------------------------


def preparer(
    train: pd.DataFrame,
    test: pd.DataFrame,
    sample_submission: pd.DataFrame | None = None,
    normaliser: bool = True,
    taille_validation: float = TAILLE_VALIDATION,
    random_state: int = RANDOM_STATE,
) -> JeuxPrepares:
    """Prépare les jeux sans lire ni écrire de fichier. Les DataFrames reçus ne sont pas modifiés.

    Renvoie les jeux d'entraînement, de validation et de test transformés,
    les id de test, le préprocesseur ajusté sur l'entraînement seul et le rapport.
    """
    if not 0 < taille_validation < 1:
        raise ValueError("taille_validation doit être strictement comprise entre 0 et 1.")

    etapes: dict[str, dict[str, Any]] = {
        nom: {"description": DESCRIPTIONS_ETAPES[nom], "lignes_modifiees": {}, "lignes_ecartees": {}, "details": {}}
        for nom in PIPELINE_STEPS
    }

    # 1. Import
    etapes["import_train_test_sample_submission"]["details"] = {
        "lignes_lues": {
            "train": len(train),
            "test": len(test),
            "sample_submission": None if sample_submission is None else len(sample_submission),
        }
    }
    etapes["import_train_test_sample_submission"]["lignes_modifiees"] = {"train": 0, "test": 0}
    etapes["import_train_test_sample_submission"]["lignes_ecartees"] = {"train": 0, "test": 0}

    # 2. Validation du schéma et des types
    _verifier_colonnes(train, COLONNES_EXPLICATIVES + (CIBLE,), "train")
    _verifier_colonnes(test, COLONNES_EXPLICATIVES + (COLONNE_ID,), "test")
    train, convertis_train = _convertir_types(train, COLONNES_NUMERIQUES + (CIBLE,))
    test, convertis_test = _convertir_types(test, COLONNES_NUMERIQUES)
    details_validation: dict[str, Any] = {
        "colonnes_explicatives": list(COLONNES_EXPLICATIVES),
        "colonnes_retirees": COLONNES_RETIREES,
        "colonnes_inattendues": {
            "train": sorted(set(train.columns) - set(COLONNES_EXPLICATIVES) - {CIBLE} - set(COLONNES_RETIREES)),
            "test": sorted(set(test.columns) - set(COLONNES_EXPLICATIVES) - set(COLONNES_RETIREES)),
        },
    }
    if sample_submission is not None:
        test, reordonnees = _aligner_sur_sample_submission(test, sample_submission)
        details_validation["sample_submission_memes_id_que_test"] = True
        details_validation["lignes_test_reordonnees_selon_sample_submission"] = reordonnees
    etapes["exploration_validation"].update(
        lignes_modifiees={"train": convertis_train, "test": convertis_test},
        lignes_ecartees={"train": 0, "test": 0},
        details=details_validation,
    )

    # 3. Valeurs manquantes : la cible ne s'impute pas, la ligne est écartée.
    sans_cible = train[CIBLE].isna()
    train = train.loc[~sans_cible]
    etapes["missing_values"]["lignes_ecartees"] = {"train": int(sans_cible.sum()), "test": 0}
    etapes["missing_values"]["details"]["valeurs_manquantes_par_colonne_avant_imputation"] = {
        "train": {c: int(n) for c, n in train[list(COLONNES_EXPLICATIVES)].isna().sum().items() if n},
        "test": {c: int(n) for c, n in test[list(COLONNES_EXPLICATIVES)].isna().sum().items() if n},
    }

    # 4. Doublons
    colonnes_contenu = [c for c in train.columns if c not in ("id", "student_id")]
    doublons = train.duplicated(subset=colonnes_contenu, keep="first")
    train = train.loc[~doublons]
    etapes["duplicates"]["lignes_ecartees"] = {"train": int(doublons.sum()), "test": 0}
    etapes["duplicates"]["lignes_modifiees"] = {"train": 0, "test": 0}
    etapes["duplicates"]["details"] = {
        "doublons_test_detectes_et_gardes": int(
            test.duplicated(subset=[c for c in test.columns if c not in ("id", "student_id")]).sum()
        ),
        "id_dupliques_train": int(train[COLONNE_ID].duplicated().sum()) if COLONNE_ID in train else None,
        "id_dupliques_test": int(test[COLONNE_ID].duplicated().sum()),
    }

    # 5. Valeurs impossibles et aberrantes
    cible_impossible = _masque_impossible(train, (CIBLE,))[CIBLE]
    train = train.loc[~cible_impossible]
    imp_train = _masque_impossible(train, COLONNES_NUMERIQUES)
    imp_test = _masque_impossible(test, COLONNES_NUMERIQUES)
    train = train.mask(imp_train.reindex(columns=train.columns, fill_value=False))
    test = test.mask(imp_test.reindex(columns=test.columns, fill_value=False))
    heures = train["study_hours_per_day"] + train["sleep_hours"] + train["phone_usage_hours"]
    etapes["outliers"].update(
        lignes_ecartees={"train": int(cible_impossible.sum()), "test": 0},
        lignes_modifiees={"train": int(imp_train.any(axis=1).sum()), "test": int(imp_test.any(axis=1).sum())},
        details={
            "valeurs_impossibles_par_colonne": {
                "train": {c: int(n) for c, n in imp_train.sum().items() if n},
                "test": {c: int(n) for c, n in imp_test.sum().items() if n},
            },
            "valeurs_aberrantes_iqr_gardees_train": {
                c: n for c, n in _compter_iqr(train, COLONNES_NUMERIQUES + (CIBLE,)).items() if n
            },
            "limite_non_traitee": {
                "regle": "study_hours_per_day + sleep_hours + phone_usage_hours > 24",
                "lignes_train": int((heures > 24).sum()),
                "decision": "Gardées : incohérence du jeu synthétique, signalée et non corrigée.",
            },
        },
    )

    # 8. Séparation (avant tout ajustement, pour éviter les fuites)
    X = train[list(COLONNES_EXPLICATIVES)]
    y = train[CIBLE]
    X_ent, X_val, y_ent, y_val = train_test_split(
        X, y, test_size=taille_validation, random_state=random_state, shuffle=True
    )
    X_test_brut = test[list(COLONNES_EXPLICATIVES)]
    ids_test = test[COLONNE_ID].reset_index(drop=True)
    etapes["train_evaluation_split"].update(
        lignes_modifiees={"entrainement": 0, "validation": 0},
        lignes_ecartees={"entrainement": 0, "validation": 0},
        details={
            "lignes": {"entrainement": len(X_ent), "validation": len(X_val), "test": len(X_test_brut)},
            "taille_validation": taille_validation,
            "random_state": random_state,
            "moyenne_cible": {
                "entrainement": round(float(y_ent.mean()), 3),
                "validation": round(float(y_val.mean()), 3),
            },
        },
    )

    # 3, 6 et 7 ajustés sur l'entraînement seul, puis appliqués aux autres jeux.
    preprocesseur = construire_preprocesseur(normaliser).fit(X_ent)
    sorties = {
        "entrainement": preprocesseur.transform(X_ent),
        "validation": preprocesseur.transform(X_val),
        "test": preprocesseur.transform(X_test_brut),
    }
    bruts = {"entrainement": X_ent, "validation": X_val, "test": X_test_brut}

    etapes["missing_values"]["lignes_modifiees"] = {k: _lignes_avec_manquants(v) for k, v in bruts.items()}
    imputeur_num = preprocesseur.named_transformers_["numerique"].named_steps["imputation"]
    imputeur_cat = preprocesseur.named_transformers_["categorielle"].named_steps["imputation"]
    etapes["missing_values"]["details"]["valeurs_d_imputation_apprises"] = {
        **{c: round(float(v), 4) for c, v in zip(COLONNES_NUMERIQUES, imputeur_num.statistics_)},
        **{c: str(v) for c, v in zip(COLONNES_CATEGORIELLES, imputeur_cat.statistics_)},
    }

    encodeur = preprocesseur.named_transformers_["categorielle"].named_steps["encodage"]
    modalites = [str(m) for m in encodeur.categories_[0]]
    etapes["categorical_encoding"].update(
        lignes_modifiees={k: len(v) for k, v in bruts.items()},
        lignes_ecartees={k: 0 for k in bruts},
        details={
            "modalites_apprises": {COLONNES_CATEGORIELLES[0]: modalites},
            "colonnes_creees": [c for c in sorties["entrainement"].columns if c not in COLONNES_NUMERIQUES],
            "lignes_modalite_inconnue": {
                k: int((v[COLONNES_CATEGORIELLES[0]].notna() & ~v[COLONNES_CATEGORIELLES[0]].isin(modalites)).sum())
                for k, v in bruts.items()
            },
        },
    )

    etapes["numeric_normalization"].update(
        lignes_modifiees={k: (len(v) if normaliser else 0) for k, v in bruts.items()},
        lignes_ecartees={k: 0 for k in bruts},
        details={
            "active": normaliser,
            "colonnes": list(COLONNES_NUMERIQUES) if normaliser else [],
            "justification": (
                "Utile pour comparer les coefficients d'un modèle linéaire et indispensable pour un "
                "modèle régularisé ; sans effet sur les découpages des arbres."
            ),
        },
    )

    rapport = {
        "parametres": {
            "normaliser": normaliser,
            "taille_validation": taille_validation,
            "random_state": random_state,
            "version_scikit_learn": sklearn.__version__,
        },
        "ordre_des_etapes": list(PIPELINE_STEPS),
        "etapes": etapes,
        "colonnes_sortie": list(sorties["entrainement"].columns),
        "dimensions": {
            "X_entrainement": list(sorties["entrainement"].shape),
            "X_validation": list(sorties["validation"].shape),
            "X_test": list(sorties["test"].shape),
        },
        "limites": [
            "Jeu synthétique : la cible est une formule déterministe de six variables (notebook 01, section 2.9).",
            "Sommes d'heures quotidiennes supérieures à 24 h non corrigées (voir l'étape outliers).",
            "Le jeu n'est pas un suivi longitudinal des utilisateurs de la plateforme.",
        ],
    }

    return JeuxPrepares(
        X_entrainement=sorties["entrainement"].reset_index(drop=True),
        y_entrainement=y_ent.reset_index(drop=True),
        X_validation=sorties["validation"].reset_index(drop=True),
        y_validation=y_val.reset_index(drop=True),
        X_test=sorties["test"].reset_index(drop=True),
        ids_test=ids_test,
        preprocesseur=preprocesseur,
        rapport=rapport,
        X_entrainement_brut=X_ent.reset_index(drop=True),
        X_validation_brut=X_val.reset_index(drop=True),
    )


# --- Exécution complète (lecture et écriture) ------------------------------------


def executer_pipeline(
    dossier_brut: Path | None = None,
    dossier_prepare: Path | None = None,
    dossier_modeles: Path | None = None,
    normaliser: bool = True,
    taille_validation: float = TAILLE_VALIDATION,
    random_state: int = RANDOM_STATE,
) -> dict[str, Any]:
    """Lit data/raw, prépare les jeux, écrit data/processed et models, renvoie le rapport.

    Aucun fichier de ``dossier_brut`` n'est modifié.
    """
    dossier_brut = dossier_brut or raw_directory()
    dossier_prepare = dossier_prepare or processed_directory()
    dossier_modeles = dossier_modeles or project_root() / "models"

    absents = [nom for nom in EXPECTED_RAW_FILES if not (dossier_brut / nom).is_file()]
    if absents:
        raise FileNotFoundError(f"Fichiers absents de {dossier_brut} : {', '.join(absents)}")

    jeux = preparer(
        pd.read_csv(dossier_brut / "train.csv"),
        pd.read_csv(dossier_brut / "test.csv"),
        pd.read_csv(dossier_brut / "sample_submission.csv"),
        normaliser=normaliser,
        taille_validation=taille_validation,
        random_state=random_state,
    )

    # 9. Stockage
    dossier_prepare.mkdir(parents=True, exist_ok=True)
    dossier_modeles.mkdir(parents=True, exist_ok=True)
    fichiers = {
        "X_train.csv": jeux.X_entrainement,
        "y_train.csv": jeux.y_entrainement.to_frame(CIBLE),
        "X_validation.csv": jeux.X_validation,
        "y_validation.csv": jeux.y_validation.to_frame(CIBLE),
        "X_test.csv": jeux.X_test,
        "test_ids.csv": jeux.ids_test.to_frame(COLONNE_ID),
    }
    for nom, df in fichiers.items():
        df.to_csv(dossier_prepare / nom, index=False)
    chemin_preprocesseur = dossier_modeles / NOM_PREPROCESSEUR
    joblib.dump(jeux.preprocesseur, chemin_preprocesseur)

    racine = project_root()

    def _relatif(chemin: Path) -> str:
        try:
            return chemin.resolve().relative_to(racine).as_posix()
        except ValueError:
            return chemin.as_posix()

    rapport = jeux.rapport
    rapport["etapes"]["store_processed"].update(
        lignes_modifiees={},
        lignes_ecartees={},
        details={
            "fichiers": {_relatif(dossier_prepare / nom): len(df) for nom, df in fichiers.items()},
            "preprocesseur": _relatif(chemin_preprocesseur),
            "rapport": _relatif(dossier_prepare / NOM_RAPPORT),
        },
    )
    (dossier_prepare / NOM_RAPPORT).write_text(
        json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return rapport


def _resume(rapport: dict[str, Any]) -> str:
    lignes = []
    for nom in rapport["ordre_des_etapes"]:
        etape = rapport["etapes"][nom]
        lignes.append(
            f"{nom:<38} modifiées {etape['lignes_modifiees']}  écartées {etape['lignes_ecartees']}"
        )
    lignes.append(f"Dimensions : {rapport['dimensions']}")
    return "\n".join(lignes)


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Prépare les données EduSmart (data/raw -> data/processed).")
    parser.add_argument(
        "--sans-normalisation", action="store_true",
        help="Ne pas standardiser les variables numériques (modèles à base d'arbres).",
    )
    parser.add_argument("--taille-validation", type=float, default=TAILLE_VALIDATION)
    parser.add_argument("--random-state", type=int, default=RANDOM_STATE)
    args = parser.parse_args(arguments)
    rapport = executer_pipeline(
        normaliser=not args.sans_normalisation,
        taille_validation=args.taille_validation,
        random_state=args.random_state,
    )
    print(_resume(rapport))


if __name__ == "__main__":
    main()
