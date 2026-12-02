"""Indicateurs du tableau de bord, calculés à partir d'un DataFrame.

Chaque fonction est pure : elle ne modifie pas le DataFrame reçu et ne lit aucun
fichier. Les résultats sont des types simples (int, float, str, None, list, dict)
sérialisables en JSON, pour être servis tels quels par l'API.

Les seuils sont des constantes nommées, partagées avec l'API et le frontend.
Ils ont été fixés à partir de la distribution observée dans ``train.csv``
(notebook 01, sections 2.1 et 3) et restent fixes : un nouveau jeu de données
est classé avec les mêmes bornes, ce qui rend les répartitions comparables.

Les facteurs associés sont des corrélations : ils décrivent une association
statistique dans les données, pas un lien de cause à effet.
"""

from __future__ import annotations

import math
from typing import Any, Literal

import pandas as pd

from src.exploratory_analysis import DASHBOARD_INDICATORS

# --- Colonnes du jeu Kaggle -------------------------------------------------

COLONNE_PRODUCTIVITE = "productivity_score"
COLONNE_HEURES_ETUDE = "study_hours_per_day"
COLONNE_HEURES_SOMMEIL = "sleep_hours"
COLONNE_CONCENTRATION = "focus_score"
# Identifiants techniques : jamais traités comme des facteurs.
COLONNES_IDENTIFIANTS = ("id", "student_id")

# --- Niveaux -----------------------------------------------------------------

NIVEAU_FAIBLE = "faible"
NIVEAU_MOYEN = "moyen"
NIVEAU_ELEVE = "eleve"
NIVEAUX = (NIVEAU_FAIBLE, NIVEAU_MOYEN, NIVEAU_ELEVE)

# Règle commune : valeur < seuil bas -> faible ; seuil bas <= valeur < seuil haut -> moyen ;
# valeur >= seuil haut -> élevé.

# Productivité (échelle 0-100). Distribution en cloche, symétrique autour de 50
# (moyenne 50,15 ; Q1 = 38,66 ; Q3 = 61,84). Les seuils 40 et 60 arrondissent Q1 et Q3
# à des valeurs lisibles et symétriques autour de 50. Dans train.csv : 27,8 % « faible »,
# 43,7 % « moyen », 28,6 % « élevé ».
SEUIL_PRODUCTIVITE_FAIBLE = 40.0
SEUIL_PRODUCTIVITE_ELEVEE = 60.0

# Concentration (focus_score, valeurs entières observées de 30 à 99, distribution
# presque uniforme ; Q1 = 47, Q3 = 82). Les seuils 50 et 80 arrondissent Q1 et Q3.
# Dans train.csv : 28,7 % « faible », 43,0 % « moyen », 28,4 % « élevé ».
SEUIL_CONCENTRATION_FAIBLE = 50.0
SEUIL_CONCENTRATION_ELEVEE = 80.0

# Facteurs associés : |r| >= 0,10 est le seuil conventionnel d'une corrélation faible
# (Cohen). Dans train.csv, les variables se séparent nettement : six variables
# ont |r| >= 0,17 et toutes les autres |r| <= 0,02.
SEUIL_CORRELATION_MINIMALE = 0.10

DECIMALES_MOYENNE = 2
DECIMALES_POURCENTAGE = 2
DECIMALES_CORRELATION = 3

MethodeCorrelation = Literal["pearson", "spearman"]


# --- Outils internes ---------------------------------------------------------


def _colonne(df: pd.DataFrame, colonne: str) -> pd.Series:
    """Renvoie la colonne demandée, ou lève une erreur explicite si elle est absente."""
    if colonne not in df.columns:
        raise KeyError(f"Colonne absente du jeu de données : {colonne!r}")
    return df[colonne]


def _arrondi(valeur: float, decimales: int) -> float | None:
    """Arrondit en float Python ; renvoie None pour une valeur non définie (NaN)."""
    valeur = float(valeur)
    return None if math.isnan(valeur) else round(valeur, decimales)


def _moyenne(df: pd.DataFrame, colonne: str) -> float | None:
    """Moyenne des valeurs renseignées ; None s'il n'y en a aucune."""
    return _arrondi(_colonne(df, colonne).mean(), DECIMALES_MOYENNE)


def _repartition_par_seuils(
    df: pd.DataFrame, colonne: str, seuil_bas: float, seuil_haut: float
) -> dict[str, Any]:
    """Classe chaque valeur en faible / moyen / élevé et compte les effectifs.

    Les pourcentages portent sur les valeurs renseignées. Les valeurs manquantes
    sont comptées à part, jamais rangées dans un niveau.
    """
    if seuil_bas >= seuil_haut:
        raise ValueError("Le seuil bas doit être strictement inférieur au seuil haut.")

    serie = _colonne(df, colonne)
    renseignees = serie.dropna()
    effectifs = {
        NIVEAU_FAIBLE: int((renseignees < seuil_bas).sum()),
        NIVEAU_MOYEN: int(((renseignees >= seuil_bas) & (renseignees < seuil_haut)).sum()),
        NIVEAU_ELEVE: int((renseignees >= seuil_haut).sum()),
    }
    total = len(renseignees)
    return {
        "variable": colonne,
        "seuils": {"faible_si_inferieur_a": seuil_bas, "eleve_a_partir_de": seuil_haut},
        "niveaux": [
            {
                "niveau": niveau,
                "effectif": effectifs[niveau],
                "pourcentage": (
                    round(effectifs[niveau] / total * 100, DECIMALES_POURCENTAGE) if total else None
                ),
            }
            for niveau in NIVEAUX
        ],
        "valeurs_renseignees": total,
        "valeurs_manquantes": int(serie.isna().sum()),
    }


# --- Indicateurs ---------------------------------------------------------------


def nombre_etudiants_analyses(df: pd.DataFrame) -> int:
    """Nombre de lignes réellement chargées (une ligne = un étudiant)."""
    return int(len(df))


def score_moyen_productivite(df: pd.DataFrame, colonne: str = COLONNE_PRODUCTIVITE) -> float | None:
    """Moyenne du score de productivité ; None si aucune valeur n'est renseignée."""
    return _moyenne(df, colonne)


def repartition_niveaux_productivite(
    df: pd.DataFrame,
    colonne: str = COLONNE_PRODUCTIVITE,
    seuil_bas: float = SEUIL_PRODUCTIVITE_FAIBLE,
    seuil_haut: float = SEUIL_PRODUCTIVITE_ELEVEE,
) -> dict[str, Any]:
    """Effectifs et pourcentages des niveaux de productivité faible / moyen / élevé."""
    return _repartition_par_seuils(df, colonne, seuil_bas, seuil_haut)


def moyenne_heures_etude(df: pd.DataFrame, colonne: str = COLONNE_HEURES_ETUDE) -> float | None:
    """Moyenne des heures d'étude par jour ; None si aucune valeur n'est renseignée."""
    return _moyenne(df, colonne)


def moyenne_heures_sommeil(df: pd.DataFrame, colonne: str = COLONNE_HEURES_SOMMEIL) -> float | None:
    """Moyenne des heures de sommeil ; None si aucune valeur n'est renseignée."""
    return _moyenne(df, colonne)


def repartition_niveaux_concentration(
    df: pd.DataFrame,
    colonne: str = COLONNE_CONCENTRATION,
    seuil_bas: float = SEUIL_CONCENTRATION_FAIBLE,
    seuil_haut: float = SEUIL_CONCENTRATION_ELEVEE,
) -> dict[str, Any]:
    """Effectifs et pourcentages des niveaux de concentration faible / moyen / élevé."""
    return _repartition_par_seuils(df, colonne, seuil_bas, seuil_haut)


def facteurs_les_plus_associes(
    df: pd.DataFrame,
    cible: str = COLONNE_PRODUCTIVITE,
    methode: MethodeCorrelation = "pearson",
    seuil: float = SEUIL_CORRELATION_MINIMALE,
    nombre_max: int | None = None,
) -> list[dict[str, Any]]:
    """Variables numériques les plus corrélées à la cible, de la plus forte à la plus faible.

    La liste est calculée sur les colonnes présentes : rien n'est écrit à la main.
    Sont exclus la cible, les identifiants, les colonnes non numériques et les
    colonnes dont la corrélation n'est pas définie (colonne constante, par exemple).
    Seules les variables avec |corrélation| >= ``seuil`` sont gardées.

    ``sens`` vaut « positif » si la cible tend à augmenter avec la variable,
    « negatif » sinon. Il s'agit d'une association, pas d'un effet causal.
    """
    if methode not in ("pearson", "spearman"):
        raise ValueError(f"Méthode de corrélation inconnue : {methode!r}")
    if nombre_max is not None and nombre_max < 1:
        raise ValueError("nombre_max doit être au moins 1.")

    valeurs_cible = _colonne(df, cible)
    exclues = {cible, *COLONNES_IDENTIFIANTS}
    candidates = [c for c in df.select_dtypes(include="number").columns if c not in exclues]
    correlations = df[candidates].corrwith(valeurs_cible, method=methode).dropna()
    correlations = correlations[correlations.abs() >= seuil]
    ordre = correlations.abs().sort_values(ascending=False).index

    facteurs = [
        {
            "variable": str(variable),
            "correlation": round(float(correlations[variable]), DECIMALES_CORRELATION),
            "sens": "positif" if correlations[variable] > 0 else "negatif",
            "methode": methode,
        }
        for variable in ordre
    ]
    return facteurs if nombre_max is None else facteurs[:nombre_max]


def calculer_indicateurs(df: pd.DataFrame) -> dict[str, Any]:
    """Calcule tous les indicateurs du tableau de bord.

    Les clés sont exactement celles de ``DASHBOARD_INDICATORS``.
    """
    indicateurs: dict[str, Any] = {
        "nombre_etudiants_analyses": nombre_etudiants_analyses(df),
        "score_moyen_productivite": score_moyen_productivite(df),
        "repartition_niveaux_productivite": repartition_niveaux_productivite(df),
        "moyenne_heures_etude": moyenne_heures_etude(df),
        "moyenne_heures_sommeil": moyenne_heures_sommeil(df),
        "repartition_niveaux_concentration": repartition_niveaux_concentration(df),
        "facteurs_les_plus_associes": facteurs_les_plus_associes(df),
    }
    return {cle: indicateurs[cle] for cle in DASHBOARD_INDICATORS}
