"""Contrat des fichiers sources et des étapes de préparation.

Le téléchargement du jeu Kaggle n'est pas automatisé.
Les fichiers doivent être déposés manuellement dans data/raw.
"""

import os
from pathlib import Path

from src.paths import project_root

# Réentraînement manuel sur un train.csv importé par l'administrateur :
#   EDUSMART_DOSSIER_BRUT=data/imports/0001 python -m src.data_processing.pipeline
# (chemin absolu ou relatif à la racine du dépôt). Sans la variable : data/raw.
VARIABLE_DOSSIER_BRUT = "EDUSMART_DOSSIER_BRUT"

EXPECTED_RAW_FILES = ("train.csv", "test.csv", "sample_submission.csv")

PIPELINE_STEPS = (
    "import_train_test_sample_submission",
    "exploration_validation",
    "missing_values",
    "duplicates",
    "outliers",
    "categorical_encoding",
    "numeric_normalization",
    "train_evaluation_split",
    "store_processed",
)


def raw_directory() -> Path:
    """Dossier des CSV Kaggle déposés à la main (lecture seule).

    ``EDUSMART_DOSSIER_BRUT`` le remplace (dossier d'un import validé, data/imports/<n°>).
    """
    choisi = os.environ.get(VARIABLE_DOSSIER_BRUT, "").strip()
    if choisi:
        chemin = Path(choisi)
        return chemin if chemin.is_absolute() else project_root() / chemin
    return project_root() / "data" / "raw"


def processed_directory() -> Path:
    """Dossier des jeux préparés écrits par le pipeline."""
    return project_root() / "data" / "processed"


def inspect_raw_files() -> dict[str, bool]:
    """Indique, pour chaque fichier attendu, s'il est réellement présent."""
    directory = raw_directory()
    return {name: (directory / name).is_file() for name in EXPECTED_RAW_FILES}
