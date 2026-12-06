"""Réinitialisation du mot de passe : par l'utilisateur (mot de passe oublié) ou forcée par un administrateur.

- Jeton aléatoire de 256 bits (``secrets.token_urlsafe(32)``), transmis dans un lien ; seule
  son empreinte SHA-256 est stockée. Usage unique, durée courte (``PASSWORD_RESET_EXPIRE_MINUTES``).
- Pas de service d'email : en ``ENVIRONMENT=development``, le lien est écrit dans les
  journaux ; ailleurs, seule la création est journalisée, jamais le jeton.
- La demande répond la même chose que l'email existe ou non (pas d'énumération des comptes).
- Une réinitialisation (confirmée ou forcée) date ``mot_de_passe_modifie_le`` : les jetons de
  connexion émis avant sont refusés, ce qui ferme les sessions ouvertes.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.exceptions import AppError
from app.core.security import hacher_mot_de_passe
from app.models.jeton_reinitialisation import (
    ORIGINE_ADMINISTRATEUR,
    ORIGINE_UTILISATEUR,
    JetonReinitialisation,
)
from app.models.utilisateur import Utilisateur
from app.services.comptes import trouver_par_email

logger = logging.getLogger("pfa.reinitialisation")

CHEMIN_FRONTEND = "/reinitialiser-mot-de-passe"
MESSAGE_DEMANDE = (
    "Si un compte actif correspond à cet email, un lien de réinitialisation vient d'être envoyé. "
    "Il est valable {minutes} minutes et ne sert qu'une fois."
)
MESSAGE_JETON_INVALIDE = "Lien de réinitialisation invalide, expiré ou déjà utilisé. Faire une nouvelle demande."
MESSAGE_CONFIRME = "Mot de passe modifié. Vous pouvez vous connecter avec le nouveau mot de passe."


class JetonReinitialisationInvalide(AppError):
    def __init__(self) -> None:
        super().__init__(MESSAGE_JETON_INVALIDE, status_code=400)


def empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _en_utc(date: datetime) -> datetime:
    """SQLite relit les dates sans fuseau : elles ont été écrites en UTC."""
    return date if date.tzinfo is not None else date.replace(tzinfo=timezone.utc)


def lien(jeton: str, configuration: Settings | None = None) -> str:
    conf = configuration or settings
    return f"{conf.frontend_url.rstrip('/')}{CHEMIN_FRONTEND}?jeton={quote(jeton)}"


def _invalider_jetons(db: Session, utilisateur_id: int, instant: datetime) -> None:
    """Marque comme utilisés les jetons encore valables du compte (un seul lien actif à la fois)."""
    db.execute(
        update(JetonReinitialisation)
        .where(JetonReinitialisation.utilisateur_id == utilisateur_id, JetonReinitialisation.utilise_le.is_(None))
        .values(utilise_le=instant)
    )


def _creer_jeton(db: Session, utilisateur: Utilisateur, origine: str, duree: timedelta) -> tuple[str, datetime]:
    instant = _maintenant()
    _invalider_jetons(db, utilisateur.id, instant)
    jeton = secrets.token_urlsafe(32)
    expire_le = instant + duree
    db.add(JetonReinitialisation(
        utilisateur_id=utilisateur.id, jeton_hash=empreinte(jeton), origine=origine, cree_le=instant, expire_le=expire_le,
    ))
    return jeton, expire_le


def _transmettre(utilisateur: Utilisateur, jeton: str, expire_le: datetime, origine: str) -> None:
    """Aucun email : le lien n'est écrit dans les journaux qu'en développement."""
    if settings.est_developpement:
        logger.warning(
            "[développement, aucun email envoyé] Lien de réinitialisation (%s) pour le compte id=%d, "
            "valable jusqu'à %s : %s",
            origine, utilisateur.id, expire_le.isoformat(timespec="seconds"), lien(jeton),
        )
    else:
        logger.info(
            "Jeton de réinitialisation (%s) créé pour le compte id=%d ; aucun service d'email configuré.",
            origine, utilisateur.id,
        )


def demander(db: Session, email: str) -> str:
    """Crée un jeton si un compte actif correspond ; renvoie toujours le même message."""
    utilisateur = trouver_par_email(db, email)
    if utilisateur is not None and utilisateur.actif:
        jeton, expire_le = _creer_jeton(
            db, utilisateur, ORIGINE_UTILISATEUR, timedelta(minutes=settings.password_reset_expire_minutes)
        )
        db.commit()
        _transmettre(utilisateur, jeton, expire_le, ORIGINE_UTILISATEUR)
    else:
        # Rien n'est créé ; l'email n'est pas journalisé (donnée personnelle).
        logger.info("Demande de réinitialisation sans compte actif correspondant.")
    return MESSAGE_DEMANDE.format(minutes=settings.password_reset_expire_minutes)


def confirmer(db: Session, jeton: str, nouveau_mot_de_passe: str) -> None:
    """Applique le nouveau mot de passe si le jeton est valable ; lève ``JetonReinitialisationInvalide`` sinon."""
    instant = _maintenant()
    enregistre = db.scalar(select(JetonReinitialisation).where(JetonReinitialisation.jeton_hash == empreinte(jeton)))
    if enregistre is None or enregistre.utilise_le is not None or _en_utc(enregistre.expire_le) <= instant:
        raise JetonReinitialisationInvalide()
    utilisateur = enregistre.utilisateur
    utilisateur.mot_de_passe_hash = hacher_mot_de_passe(nouveau_mot_de_passe)
    utilisateur.mot_de_passe_modifie_le = instant
    _invalider_jetons(db, utilisateur.id, instant)  # celui-ci compris
    db.commit()
    logger.info("Mot de passe réinitialisé pour le compte id=%d.", utilisateur.id)


def forcer(db: Session, administrateur: Utilisateur, utilisateur: Utilisateur) -> datetime:
    """Réinitialisation forcée : l'ancien mot de passe et les sessions ouvertes ne valent plus rien.

    Le compte reçoit un mot de passe aléatoire inconnu de tous, puis un lien de réinitialisation.
    Renvoie la fin de validité du lien. Refusé sur son propre compte (utiliser le profil).
    """
    if utilisateur.id == administrateur.id:
        raise AppError(
            "Un administrateur ne force pas la réinitialisation de son propre compte : "
            "utiliser POST /api/users/me/password.",
            status_code=400,
        )
    instant = _maintenant()
    utilisateur.mot_de_passe_hash = hacher_mot_de_passe(secrets.token_urlsafe(32))
    utilisateur.mot_de_passe_modifie_le = instant
    jeton, expire_le = _creer_jeton(
        db, utilisateur, ORIGINE_ADMINISTRATEUR, timedelta(minutes=settings.password_reset_admin_expire_minutes)
    )
    db.commit()
    logger.info("Réinitialisation forcée du compte id=%d par l'administrateur id=%d.", utilisateur.id, administrateur.id)
    _transmettre(utilisateur, jeton, expire_le, ORIGINE_ADMINISTRATEUR)
    return expire_le
