"""Mise à jour des données par l'administrateur : import d'un train.csv, validation, recalcul.

Déroulement :

1. **Import** (``importer``) : le fichier envoyé est validé (``valider_csv``) : encodage,
   colonnes exactes, types, bornes de ``BORNES_VALIDES`` (``src/data_processing/pipeline.py``),
   catégories, identifiants uniques, cible renseignée, nombre de lignes minimal. Le rapport
   liste chaque anomalie par colonne avec des numéros de ligne d'exemple (ligne du fichier,
   en-tête = ligne 1) et jamais les valeurs elles-mêmes.
   Accepté : le fichier est stocké tel quel dans ``data/imports/<n°>/train.csv`` avec une
   copie de ``data/raw/test.csv`` et ``sample_submission.csv`` (nécessaires au pipeline).
   ``data/raw`` n'est que lu, jamais modifié. Refusé : rien n'est stocké.
   Dans les deux cas, l'import est tracé en base (``imports_donnees`` : qui, quand, résultat).
2. **Recalcul** (``recalculer``) : le pipeline de préparation est relancé sur ce dossier
   (sortie dans ``data/imports/<n°>/processed``), puis les indicateurs du tableau de bord
   sont recalculés et servis depuis cet import (marqueur ``actif.json``). Retour à
   ``data/processed`` : ``desactiver``.
3. **Réentraînement du modèle** : jamais automatique. Commande manuelle documentée dans
   docs/PASSATION.md (variable ``EDUSMART_DOSSIER_BRUT``).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import math
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import AppError
from app.models.import_donnees import STATUT_REFUSE, STATUT_VALIDE, ImportDonnees
from app.models.utilisateur import Utilisateur
from app.services import indicateurs
from app.services.prediction import rendre_src_importable, trouver_racine_projet

logger = logging.getLogger("pfa.jeux_donnees")

NOM_TRAIN = "train.csv"
FICHIERS_COPIES = ("test.csv", "sample_submission.csv")
NOM_RAPPORT_VALIDATION = "rapport_validation.json"
SOUS_DOSSIER_PREPARE = "processed"
# En dessous, la séparation 80/20 et les indicateurs n'ont plus de sens.
LIGNES_MINIMUM = 100
# Numéros de ligne cités par anomalie.
EXEMPLES_MAX = 5
TAILLE_PAGE_MAX = 100
COLONNES_IDENTIFIANTS = ("id", "student_id")
NOTE_FINALE = "final_grade"
BORNES_NOTE_FINALE = (0.0, 100.0)
MODALITES_GENRE = ("Female", "Male", "Other")

_verrou_recalcul = threading.Lock()


class ImportIntrouvable(AppError):
    def __init__(self) -> None:
        super().__init__("Import introuvable.", status_code=404)


class FichierTropVolumineux(AppError):
    def __init__(self) -> None:
        super().__init__(f"Fichier trop volumineux (maximum {settings.dataset_max_size_mb} Mo).", status_code=413)


class RecalculImpossible(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=409)


# --- Validation ------------------------------------------------------------------------------


def _contrat() -> dict[str, Any]:
    """Colonnes et bornes attendues, lues dans le pipeline (une seule source de vérité)."""
    rendre_src_importable(trouver_racine_projet())
    from src.data_processing.pipeline import BORNES_VALIDES, CIBLE, COLONNES_EXPLICATIVES, COLONNES_NUMERIQUES

    attendues = [*COLONNES_IDENTIFIANTS, *COLONNES_EXPLICATIVES, NOTE_FINALE, CIBLE]
    bornes = dict(BORNES_VALIDES)
    bornes[NOTE_FINALE] = BORNES_NOTE_FINALE
    return {
        "attendues": attendues,
        "numeriques": [*COLONNES_IDENTIFIANTS, *COLONNES_NUMERIQUES, NOTE_FINALE, CIBLE],
        "explicatives": list(COLONNES_EXPLICATIVES),
        "cible": CIBLE,
        "bornes": bornes,
    }


def _anomalie(code: str, message: str, colonne: str | None = None, masque: Any = None) -> dict[str, Any]:
    """Une anomalie du rapport ; ``masque`` (série booléenne) donne le nombre et les lignes d'exemple."""
    nombre, lignes = 1, []
    if masque is not None:
        index = masque[masque].index
        nombre = int(len(index))
        lignes = [int(i) + 2 for i in index[:EXEMPLES_MAX]]  # + en-tête, numérotation à partir de 1
    return {"code": code, "colonne": colonne, "message": message, "nombre": nombre, "lignes_exemples": lignes}


def _rapport(erreurs: list, avertissements: list, lignes: int | None = None, colonnes: int | None = None,
             attendues: list[str] | None = None) -> dict[str, Any]:
    return {
        "valide": not erreurs,
        "lignes": lignes,
        "colonnes": colonnes,
        "erreurs": erreurs,
        "avertissements": avertissements,
        "colonnes_attendues": attendues or [],
    }


def valider_csv(contenu: bytes) -> dict[str, Any]:
    """Rapport de validation d'un train.csv (aucune exception : tout problème devient une erreur)."""
    import numpy as np
    import pandas as pd

    contrat = _contrat()
    attendues = contrat["attendues"]
    erreurs: list[dict[str, Any]] = []
    avertissements: list[dict[str, Any]] = []

    if not contenu.strip():
        return _rapport([_anomalie("fichier_vide", "Le fichier est vide.")], [], attendues=attendues)
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        return _rapport([_anomalie("encodage", "Le fichier doit être encodé en UTF-8.")], [], attendues=attendues)

    # En-tête lu à part : pandas renommerait en silence une colonne répétée (« age.1 »).
    entete = next(csv.reader(io.StringIO(texte)), [])
    noms = [nom.strip() for nom in entete]
    repetees = sorted({nom for nom in noms if noms.count(nom) > 1})
    manquantes = [nom for nom in attendues if nom not in noms]
    inattendues = [nom for nom in noms if nom not in attendues]
    if repetees:
        erreurs.append(_anomalie("colonnes_repetees", f"Colonnes présentes plusieurs fois : {', '.join(repetees)}."))
    if manquantes:
        erreurs.append(_anomalie("colonnes_manquantes", f"Colonnes manquantes : {', '.join(manquantes)}."))
    if inattendues:
        erreurs.append(_anomalie(
            "colonnes_inattendues",
            f"Colonnes inattendues : {', '.join(sorted(set(inattendues)))[:500]}. Le fichier doit avoir "
            "exactement les colonnes du train.csv Kaggle (l'ordre est libre).",
        ))
    if erreurs:
        return _rapport(erreurs, [], colonnes=len(noms), attendues=attendues)

    try:
        brut = pd.read_csv(io.StringIO(texte), dtype=str, keep_default_na=False, skipinitialspace=True)
    except (pd.errors.ParserError, ValueError):
        return _rapport([_anomalie("format", "CSV illisible : nombre de champs incohérent ou guillemets non fermés.")],
                        [], attendues=attendues)
    brut.columns = [c.strip() for c in brut.columns]
    brut = brut.apply(lambda colonne: colonne.str.strip())
    lignes = int(len(brut))
    if lignes < LIGNES_MINIMUM:
        erreurs.append(_anomalie(
            "lignes_insuffisantes", f"{lignes} ligne(s) de données : au moins {LIGNES_MINIMUM} sont nécessaires."))

    vides = brut == ""
    for colonne in contrat["numeriques"]:
        valeurs = pd.to_numeric(brut[colonne].where(~vides[colonne]), errors="coerce")
        non_numeriques = valeurs.isna() & ~vides[colonne]
        if non_numeriques.any():
            erreurs.append(_anomalie("type", "Valeur non numérique.", colonne, non_numeriques))
        non_finies = valeurs.notna() & ~np.isfinite(valeurs.astype(float))
        if non_finies.any():
            erreurs.append(_anomalie("non_fini", "Valeur infinie.", colonne, non_finies))
        finies = valeurs.where(~non_finies)
        if colonne in COLONNES_IDENTIFIANTS:
            if vides[colonne].any():
                erreurs.append(_anomalie("manquant", "Identifiant manquant.", colonne, vides[colonne]))
            non_entiers = finies.notna() & ((finies % 1 != 0) | (finies < 0))
            if non_entiers.any():
                erreurs.append(_anomalie("non_entier", "Identifiant attendu entier positif ou nul.", colonne,
                                         non_entiers))
            continue
        minimum, maximum = contrat["bornes"][colonne]
        hors_bornes = finies.notna() & ~finies.between(minimum, maximum)
        if hors_bornes.any():
            borne_haute = "+∞" if math.isinf(maximum) else f"{maximum:g}"
            erreurs.append(_anomalie("hors_bornes", f"Valeur hors de [{minimum:g} ; {borne_haute}].", colonne,
                                     hors_bornes))
        if vides[colonne].any():
            if colonne == contrat["cible"]:
                erreurs.append(_anomalie("manquant", "Cible manquante : chaque ligne doit avoir son score.",
                                         colonne, vides[colonne]))
            elif colonne in contrat["explicatives"]:
                avertissements.append(_anomalie(
                    "valeurs_manquantes", "Valeur manquante : imputée par la médiane lors de la préparation.",
                    colonne, vides[colonne]))

    genre = brut["gender"]
    inconnues = ~vides["gender"] & ~genre.isin(MODALITES_GENRE)
    if inconnues.any():
        erreurs.append(_anomalie(
            "categorie", f"Modalité inconnue : valeurs admises {', '.join(MODALITES_GENRE)}.", "gender", inconnues))
    if vides["gender"].any():
        avertissements.append(_anomalie(
            "valeurs_manquantes", "Valeur manquante : imputée par la modalité la plus fréquente.", "gender",
            vides["gender"]))

    ids_doublons = ~vides["id"] & brut["id"].duplicated(keep=False)
    if ids_doublons.any():
        erreurs.append(_anomalie("doublon", "Identifiant répété.", "id", ids_doublons))
    lignes_doublons = brut.drop(columns=list(COLONNES_IDENTIFIANTS)).duplicated()
    if lignes_doublons.any():
        avertissements.append(_anomalie(
            "lignes_identiques", "Ligne identique à une précédente (hors identifiants) : conservée.", None,
            lignes_doublons))

    return _rapport(erreurs, avertissements, lignes, len(noms), attendues)


# --- Import --------------------------------------------------------------------------------


def dossier_imports() -> Path:
    """Dossier des imports ; refuse une configuration qui pointerait dans data/raw."""
    dossier = settings.dossier_imports.resolve()
    brut = (trouver_racine_projet() / "data" / "raw").resolve()
    if dossier == brut or brut in dossier.parents:
        raise AppError("DATA_IMPORTS_DIR ne doit pas désigner data/raw (jamais modifié).", status_code=503)
    return dossier


def _relatif(chemin: Path) -> str:
    racine = trouver_racine_projet().resolve()
    try:
        return chemin.resolve().relative_to(racine).as_posix()
    except ValueError:
        return chemin.resolve().as_posix()


def lire_televersement(flux: Any) -> bytes:
    """Lit le fichier envoyé sans dépasser la taille maximale (+1 octet pour détecter le dépassement)."""
    maximum = settings.dataset_max_size_mb * 1024 * 1024
    contenu = flux.read(maximum + 1)
    if len(contenu) > maximum:
        raise FichierTropVolumineux()
    return contenu


def _nom_affichable(nom: str | None) -> str:
    """Nom d'origine, pour la trace seulement (jamais utilisé comme chemin)."""
    nom = Path((nom or NOM_TRAIN).replace("\\", "/")).name or NOM_TRAIN
    return "".join(c for c in nom if c.isprintable())[:255]


def importer(db: Session, administrateur: Utilisateur, nom_fichier: str | None, contenu: bytes) -> ImportDonnees:
    """Valide, trace et, si le fichier est valide, le stocke dans un nouveau dossier numéroté."""
    empreinte = hashlib.sha256(contenu).hexdigest()
    rapport = valider_csv(contenu)
    racine = trouver_racine_projet()
    if rapport["valide"]:
        brut = racine / "data" / "raw"
        if (brut / NOM_TRAIN).is_file() and hashlib.sha256((brut / NOM_TRAIN).read_bytes()).hexdigest() == empreinte:
            rapport["avertissements"].append(_anomalie(
                "fichier_identique", "Fichier identique à data/raw/train.csv : les indicateurs seront les mêmes."))
        precedent = db.scalar(select(ImportDonnees.id).where(
            ImportDonnees.sha256 == empreinte, ImportDonnees.statut == STATUT_VALIDE).order_by(ImportDonnees.id))
        if precedent is not None:
            rapport["avertissements"].append(_anomalie(
                "fichier_identique", f"Fichier identique à l'import n°{precedent}."))
        absents = [nom for nom in FICHIERS_COPIES if not (brut / nom).is_file()]
        if absents:
            rapport["avertissements"].append(_anomalie(
                "fichiers_kaggle_absents",
                f"{', '.join(absents)} absent(s) de data/raw : le recalcul du pipeline sera impossible."))

    trace = ImportDonnees(
        administrateur_id=administrateur.id,
        administrateur_email=administrateur.email,
        nom_fichier=_nom_affichable(nom_fichier),
        taille_octets=len(contenu),
        sha256=empreinte,
        lignes=rapport["lignes"],
        statut=STATUT_VALIDE if rapport["valide"] else STATUT_REFUSE,
        rapport=rapport,
    )
    db.add(trace)
    db.flush()  # numéro de l'import = nom du dossier

    if trace.statut == STATUT_VALIDE:
        dossier = dossier_imports() / f"{trace.id:04d}"
        try:
            dossier.mkdir(parents=True, exist_ok=False)
            (dossier / NOM_TRAIN).write_bytes(contenu)
            for nom in FICHIERS_COPIES:
                source = racine / "data" / "raw" / nom
                if source.is_file():
                    shutil.copyfile(source, dossier / nom)  # lecture seule de data/raw
            (dossier / NOM_RAPPORT_VALIDATION).write_text(
                json.dumps({"import_id": trace.id, "sha256": empreinte, "rapport": rapport},
                           ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            db.rollback()
            shutil.rmtree(dossier, ignore_errors=True)
            logger.exception("Stockage de l'import impossible dans %s", dossier)
            raise AppError("Stockage du fichier impossible (voir les journaux du serveur).", status_code=500)
        trace.dossier = _relatif(dossier)
    db.commit()
    db.refresh(trace)
    logger.info("Import n°%d de %s par l'administrateur %d : %s (%s lignes, %d erreur(s)).", trace.id,
                trace.nom_fichier, administrateur.id, trace.statut, trace.lignes, len(rapport["erreurs"]))
    return trace


def tracer_refus_taille(db: Session, administrateur: Utilisateur, nom_fichier: str | None) -> None:
    """Trace un envoi refusé avant lecture complète (fichier trop volumineux)."""
    maximum = settings.dataset_max_size_mb * 1024 * 1024
    erreur = _anomalie("taille", f"Fichier trop volumineux (maximum {settings.dataset_max_size_mb} Mo).")
    db.add(ImportDonnees(
        administrateur_id=administrateur.id, administrateur_email=administrateur.email,
        nom_fichier=_nom_affichable(nom_fichier), taille_octets=maximum + 1, sha256="", lignes=None,
        statut=STATUT_REFUSE, rapport=_rapport([erreur], []),
    ))
    db.commit()
    logger.info("Import refusé (trop volumineux) pour l'administrateur %d.", administrateur.id)


# --- Consultation --------------------------------------------------------------------------


def obtenir(db: Session, import_id: int) -> ImportDonnees:
    trace = db.get(ImportDonnees, import_id)
    if trace is None:
        raise ImportIntrouvable()
    return trace


def lister(db: Session, page: int, taille: int) -> tuple[list[ImportDonnees], int, int]:
    total = db.scalar(select(func.count()).select_from(ImportDonnees)) or 0
    elements = list(db.scalars(
        select(ImportDonnees).order_by(ImportDonnees.id.desc()).offset((page - 1) * taille).limit(taille)))
    return elements, total, max(1, math.ceil(total / taille))


def import_actif_id() -> int | None:
    actif = indicateurs.lire_import_actif()
    return actif["import_id"] if actif else None


# --- Recalcul ------------------------------------------------------------------------------


def recalculer(db: Session, administrateur: Utilisateur, trace: ImportDonnees) -> ImportDonnees:
    """Relance le pipeline sur l'import, recalcule les indicateurs et les sert depuis cet import."""
    if trace.statut != STATUT_VALIDE or not trace.dossier:
        raise RecalculImpossible("Seul un import validé peut être recalculé.")
    racine = trouver_racine_projet()
    dossier = racine / trace.dossier
    absents = [nom for nom in (NOM_TRAIN, *FICHIERS_COPIES) if not (dossier / nom).is_file()]
    if absents:
        raise RecalculImpossible(f"Fichiers absents du dossier {trace.dossier} : {', '.join(absents)}.")
    if not _verrou_recalcul.acquire(blocking=False):
        raise RecalculImpossible("Un recalcul est déjà en cours : réessayer dans quelques instants.")
    try:
        rendre_src_importable(racine)
        from src.data_processing.pipeline import executer_pipeline

        debut = time.perf_counter()
        prepare = dossier / SOUS_DOSSIER_PREPARE
        try:
            rapport = executer_pipeline(dossier_brut=dossier, dossier_prepare=prepare, dossier_modeles=prepare)
            resultat = indicateurs.activer_import(trace.id, trace.dossier, racine)
        except (ValueError, FileNotFoundError, KeyError, AppError) as exc:
            message = exc.message if isinstance(exc, AppError) else str(exc)
            trace.recalcul = {"statut": "echec", "message": message[:1000], "par": administrateur.email,
                              "le": datetime.now(timezone.utc).isoformat()}
            db.commit()
            logger.error("Recalcul de l'import n°%d impossible : %s", trace.id, message)
            raise RecalculImpossible(f"Recalcul impossible : {message}") from exc
        trace.recalcule_le = datetime.now(timezone.utc)
        trace.recalcul = {
            "statut": "reussi",
            "par": administrateur.email,
            "duree_secondes": round(time.perf_counter() - debut, 2),
            "dossier_prepare": _relatif(prepare),
            "dimensions": rapport["dimensions"],
            "indicateurs": {
                "nombre_etudiants_analyses": resultat["indicateurs"].get("nombre_etudiants_analyses"),
                "score_moyen_productivite": resultat["indicateurs"].get("score_moyen_productivite"),
            },
        }
        db.commit()
        db.refresh(trace)
        logger.info("Import n°%d recalculé par l'administrateur %d : indicateurs actifs.", trace.id,
                    administrateur.id)
        return trace
    finally:
        _verrou_recalcul.release()


def desactiver() -> None:
    """Indicateurs recalculés depuis data/processed (le jeu de référence)."""
    indicateurs.desactiver_import()
    logger.info("Indicateurs revenus au jeu de référence data/processed.")
