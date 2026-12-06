"""Contrats de la mise à jour des données par l'administrateur (import d'un train.csv)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Anomalie(BaseModel):
    code: str = Field(description="fichier_vide, encodage, format, colonnes_manquantes, colonnes_inattendues, "
                      "colonnes_repetees, lignes_insuffisantes, type, non_fini, hors_bornes, manquant, non_entier, "
                      "categorie, doublon, taille ; avertissements : valeurs_manquantes, lignes_identiques, "
                      "fichier_identique, fichiers_kaggle_absents.")
    colonne: str | None
    message: str
    nombre: int = Field(description="Nombre de lignes concernées.")
    lignes_exemples: list[int] = Field(description="Au plus 5 numéros de ligne du fichier (en-tête = ligne 1).")


class RapportValidation(BaseModel):
    """Rapport de validation : jamais les valeurs du fichier, seulement colonnes et numéros de ligne."""

    valide: bool
    lignes: int | None = Field(description="Lignes de données (hors en-tête), si le fichier a pu être lu.")
    colonnes: int | None
    erreurs: list[Anomalie] = Field(description="Une seule suffit à refuser le fichier.")
    avertissements: list[Anomalie] = Field(description="N'empêchent pas l'import.")
    colonnes_attendues: list[str]


class ImportResume(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cree_le: datetime
    administrateur_id: int | None = Field(description="Null si le compte a été supprimé depuis.")
    administrateur_email: str
    nom_fichier: str
    taille_octets: int
    sha256: str
    lignes: int | None
    statut: Literal["valide", "refuse"]
    dossier: str | None = Field(description="Dossier du fichier validé (data/imports/<n°>), relatif au dépôt.")
    recalcule_le: datetime | None
    actif: bool = Field(False, description="Vrai si les indicateurs du tableau de bord viennent de cet import.")


class ImportSortie(ImportResume):
    message: str
    rapport: RapportValidation
    recalcul: dict[str, Any] | None = Field(
        description="Dernier recalcul : statut (reussi/echec), par, durée, dimensions, indicateurs clés.")


class PageImports(BaseModel):
    elements: list[ImportResume]
    total: int
    page: int
    taille: int
    pages: int
    import_actif: int | None = Field(description="Import servant les indicateurs, null = data/processed.")


class SourceIndicateurs(BaseModel):
    import_actif: int | None
    message: str
