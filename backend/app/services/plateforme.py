"""Suivi de la plateforme par l'administrateur : profils à faible productivité et statistiques globales.

Source : les comptes et les prédictions enregistrés en base, jamais le jeu Kaggle.
Les indicateurs du jeu Kaggle restent dans ``app.services.indicateurs`` (/api/dashboard/indicators).

Le niveau d'un utilisateur est celui de sa **dernière** prédiction (la plus récente, à
égalité la plus grande id) : c'est son état connu le plus à jour. Les seuils sont ceux du
tableau de bord (``seuils_niveaux``).
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.roles import UserRole
from app.models.prediction import Prediction
from app.models.utilisateur import Utilisateur
from app.services.prediction import niveau_du_score, seuils_niveaux

TAILLE_PAGE_MAX = 100
FACTEURS_PAR_DEFAUT = 3
FACTEURS_MAX = 6
# Fenêtres de l'activité récente (jours) et longueur de la série quotidienne.
FENETRES_ACTIVITE = (7, 30)
JOURS_SERIE = 14
NIVEAUX = ("faible", "moyen", "eleve")

SOURCE_PLATEFORME = {
    "type": "plateforme",
    "description": "Comptes et prédictions enregistrés sur la plateforme (base de données).",
}
AVERTISSEMENT_PROFILS = (
    "Liste fondée sur la dernière prédiction de chaque utilisateur. Le score et les facteurs sont "
    "des estimations du modèle à partir des saisies, pas un diagnostic : à utiliser pour proposer "
    "un accompagnement, jamais pour sanctionner."
)
AVERTISSEMENT_STATISTIQUES = (
    "Statistiques des utilisateurs de la plateforme, distinctes des indicateurs du jeu Kaggle "
    "(/api/dashboard/indicators). Les scores sont des estimations du modèle à partir des saisies."
)


def _en_utc(moment: datetime | None) -> datetime | None:
    """SQLite renvoie des dates sans fuseau : elles sont en UTC."""
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _dernieres_predictions():
    """Sous-requête : la dernière prédiction de chaque utilisateur (rang 1 par fenêtre)."""
    rang = func.row_number().over(
        partition_by=Prediction.utilisateur_id, order_by=(Prediction.cree_le.desc(), Prediction.id.desc())
    ).label("rang")
    classees = select(Prediction.id.label("prediction_id"), rang).subquery()
    return select(classees.c.prediction_id).where(classees.c.rang == 1)


# --- Profils à faible productivité ------------------------------------------------------------


def facteurs_negatifs(explication: dict[str, Any], nombre: int = FACTEURS_PAR_DEFAUT) -> list[dict[str, Any]]:
    """Les ``nombre`` contributions SHAP les plus négatives (celles qui font le plus baisser le score)."""
    negatives = [c for c in explication.get("contributions", []) if c.get("contribution", 0) < 0]
    negatives.sort(key=lambda c: c["contribution"])
    return [
        {
            "variable": c["variable"],
            "libelle": c.get("libelle", c["variable"]),
            "unite": c.get("unite", ""),
            "valeur_saisie": c.get("valeur_saisie"),
            "moyenne_reference": c.get("moyenne_reference"),
            "contribution": c["contribution"],
            "explication": c.get("explication", ""),
        }
        for c in negatives[:nombre]
    ]


def profils_faibles(
    db: Session, page: int = 1, taille: int = 20, facteurs: int = FACTEURS_PAR_DEFAUT
) -> dict[str, Any]:
    """Utilisateurs dont la dernière prédiction est de niveau faible, du score le plus bas au plus haut."""
    seuil = seuils_niveaux()["faible_si_inferieur_a"]
    filtre = (Prediction.id.in_(_dernieres_predictions()), Prediction.score < seuil)
    total = db.scalar(select(func.count()).select_from(Prediction).where(*filtre)) or 0
    lignes = db.execute(
        select(Prediction, Utilisateur)
        .join(Utilisateur, Utilisateur.id == Prediction.utilisateur_id)
        .where(*filtre)
        .order_by(Prediction.score.asc(), Prediction.cree_le.desc(), Prediction.id.desc())
        .offset((page - 1) * taille)
        .limit(taille)
    ).all()
    elements = [
        {
            "utilisateur_id": utilisateur.id,
            "utilisateur_email": utilisateur.email,
            "nom_complet": utilisateur.nom_complet,
            "role": utilisateur.role,
            "actif": utilisateur.actif,
            "prediction_id": prediction.id,
            "cree_le": _en_utc(prediction.cree_le),
            "score": prediction.score,
            "niveau": niveau_du_score(prediction.score),
            "facteurs_negatifs": facteurs_negatifs(prediction.explication or {}, facteurs),
            "version_modele": prediction.version_modele,
        }
        for prediction, utilisateur in lignes
    ]
    return {
        "source": SOURCE_PLATEFORME,
        "avertissement": AVERTISSEMENT_PROFILS,
        "seuil_faible": seuil,
        "elements": elements,
        "total": int(total),
        "page": page,
        "taille": taille,
        "pages": max(1, math.ceil(total / taille)),
    }


# --- Statistiques globales ----------------------------------------------------------------------


def _pourcentage(partie: int, tout: int) -> float | None:
    return round(100 * partie / tout, 1) if tout else None


def _comptes(db: Session) -> dict[str, Any]:
    lignes = db.execute(
        select(Utilisateur.role, Utilisateur.actif, func.count()).group_by(Utilisateur.role, Utilisateur.actif)
    ).all()
    par_role = {role.value: {"total": 0, "actifs": 0, "inactifs": 0} for role in UserRole}
    for role, actif, nombre in lignes:
        cle = role.value if isinstance(role, UserRole) else str(role)
        groupe = par_role.setdefault(cle, {"total": 0, "actifs": 0, "inactifs": 0})
        groupe["total"] += nombre
        groupe["actifs" if actif else "inactifs"] += nombre
    return {
        "total": sum(g["total"] for g in par_role.values()),
        "actifs": sum(g["actifs"] for g in par_role.values()),
        "inactifs": sum(g["inactifs"] for g in par_role.values()),
        "par_role": par_role,
    }


def _predictions(db: Session) -> dict[str, Any]:
    nombre, moyenne, plus_bas, plus_haut, utilisateurs = db.execute(
        select(func.count(), func.avg(Prediction.score), func.min(Prediction.score), func.max(Prediction.score),
               func.count(func.distinct(Prediction.utilisateur_id)))
    ).one()
    return {
        "total": int(nombre),
        "score_moyen": round(float(moyenne), 2) if moyenne is not None else None,
        "score_le_plus_bas": plus_bas,
        "score_le_plus_haut": plus_haut,
        "utilisateurs_avec_prediction": int(utilisateurs),
        "moyenne_par_utilisateur": round(nombre / utilisateurs, 2) if utilisateurs else None,
    }


def _niveaux_des_utilisateurs(db: Session) -> dict[str, Any]:
    scores = list(db.scalars(select(Prediction.score).where(Prediction.id.in_(_dernieres_predictions()))))
    comptes = dict.fromkeys(NIVEAUX, 0)
    for score in scores:
        comptes[niveau_du_score(score)["code"]] += 1
    return {
        "base": "dernière prédiction de chaque utilisateur",
        "utilisateurs": len(scores),
        "score_moyen": round(sum(scores) / len(scores), 2) if scores else None,
        "seuils": seuils_niveaux(),
        "repartition": {
            code: {"nombre": comptes[code], "pourcentage": _pourcentage(comptes[code], len(scores))}
            for code in NIVEAUX
        },
    }


def _activite(db: Session, maintenant: datetime) -> dict[str, Any]:
    fenetres = {}
    for jours in FENETRES_ACTIVITE:
        depuis = maintenant - timedelta(days=jours)
        predictions, utilisateurs = db.execute(
            select(func.count(), func.count(func.distinct(Prediction.utilisateur_id))).where(
                Prediction.cree_le >= depuis)
        ).one()
        inscriptions = db.scalar(select(func.count()).select_from(Utilisateur).where(Utilisateur.cree_le >= depuis))
        fenetres[f"{jours}_jours"] = {
            "predictions": int(predictions),
            "utilisateurs_actifs": int(utilisateurs),
            "nouveaux_comptes": int(inscriptions or 0),
        }

    premier_jour = maintenant.date() - timedelta(days=JOURS_SERIE - 1)
    debut = datetime.combine(premier_jour, datetime.min.time(), tzinfo=timezone.utc)
    par_jour: dict[date, int] = {premier_jour + timedelta(days=i): 0 for i in range(JOURS_SERIE)}
    for moment in db.scalars(select(Prediction.cree_le).where(Prediction.cree_le >= debut)):
        jour = _en_utc(moment).date()
        if jour in par_jour:
            par_jour[jour] += 1

    return {
        **fenetres,
        "predictions_par_jour": [{"jour": jour.isoformat(), "predictions": n} for jour, n in par_jour.items()],
        "derniere_prediction_le": _en_utc(db.scalar(select(func.max(Prediction.cree_le)))),
        "derniere_inscription_le": _en_utc(db.scalar(select(func.max(Utilisateur.cree_le)))),
    }


def statistiques(db: Session, maintenant: datetime | None = None) -> dict[str, Any]:
    """Performances globales : comptes, prédictions, niveaux des utilisateurs, activité récente."""
    maintenant = maintenant or datetime.now(timezone.utc)
    return {
        "source": SOURCE_PLATEFORME,
        "avertissement": AVERTISSEMENT_STATISTIQUES,
        "genere_le": maintenant,
        "comptes": _comptes(db),
        "predictions": _predictions(db),
        "niveaux_utilisateurs": _niveaux_des_utilisateurs(db),
        "activite": _activite(db, maintenant),
    }
