"""Création du premier compte administrateur.

Depuis backend/, après ``python -m alembic upgrade head`` :

    python -m app.scripts.creer_admin

Email, nom et mot de passe sont lus dans les variables d'environnement
``EDUSMART_ADMIN_EMAIL``, ``EDUSMART_ADMIN_NOM`` et ``EDUSMART_ADMIN_MOT_DE_PASSE`` ;
ceux qui manquent sont demandés dans le terminal (le mot de passe sans écho, deux fois).
Aucun mot de passe n'est écrit dans le code, le dépôt ni les journaux.

Si l'email appartient déjà à un compte étudiant, le script refuse, sauf avec
``--promouvoir`` : le compte devient administrateur (et actif), sans changer son mot de passe.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from collections.abc import Callable

from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker

from app.core.roles import UserRole
from app.schemas.utilisateur import InscriptionEntree
from app.services import comptes

VAR_EMAIL = "EDUSMART_ADMIN_EMAIL"
VAR_NOM = "EDUSMART_ADMIN_NOM"
VAR_MOT_DE_PASSE = "EDUSMART_ADMIN_MOT_DE_PASSE"
NOM_PAR_DEFAUT = "Administrateur"


class CreationAnnulee(Exception):
    """Saisie refusée ou incohérente : message affiché, code de sortie 1."""


def _demander_mot_de_passe(lire_secret: Callable[[str], str]) -> str:
    premier = lire_secret("Mot de passe de l'administrateur : ")
    if premier != lire_secret("Confirmer le mot de passe : "):
        raise CreationAnnulee("Les deux mots de passe ne correspondent pas.")
    return premier


def lire_identifiants(
    environ: dict[str, str] | None = None,
    lire: Callable[[str], str] | None = None,
    lire_secret: Callable[[str], str] | None = None,
) -> InscriptionEntree:
    """Email, nom et mot de passe depuis l'environnement, sinon depuis le terminal ; validés comme une inscription."""
    environ = dict(os.environ) if environ is None else environ
    lire = lire or input
    lire_secret = lire_secret or getpass.getpass
    email = environ.get(VAR_EMAIL) or lire("Email de l'administrateur : ")
    nom = environ.get(VAR_NOM) or lire(f"Nom complet [{NOM_PAR_DEFAUT}] : ") or NOM_PAR_DEFAUT
    mot_de_passe = environ.get(VAR_MOT_DE_PASSE) or _demander_mot_de_passe(lire_secret)
    try:
        return InscriptionEntree(email=email, mot_de_passe=mot_de_passe, nom_complet=nom)
    except ValidationError as exc:
        messages = "; ".join(f"{e['loc'][-1]} : {e['msg'].removeprefix('Value error, ')}" for e in exc.errors())
        raise CreationAnnulee(f"Saisie invalide ({messages}).") from None


def creer_ou_promouvoir(db: Session, identifiants: InscriptionEntree, promouvoir: bool = False) -> str:
    """Crée l'administrateur, ou promeut un compte existant avec ``promouvoir``. Renvoie un message."""
    existant = comptes.trouver_par_email(db, identifiants.email)
    if existant is None:
        compte = comptes.creer_utilisateur(
            db, identifiants.email, identifiants.mot_de_passe, identifiants.nom_complet, role=UserRole.ADMIN
        )
        return f"Administrateur créé : {compte.email} (id {compte.id})."
    if existant.role == UserRole.ADMIN and existant.actif:
        return f"{existant.email} est déjà administrateur : rien à faire."
    if not promouvoir:
        raise CreationAnnulee(
            f"Un compte {existant.role.value} existe déjà avec {existant.email}. "
            "Relancer avec --promouvoir pour en faire un administrateur."
        )
    comptes.modifier_par_admin(db, existant, actif=True, role=UserRole.ADMIN)
    return f"{existant.email} est maintenant administrateur (mot de passe inchangé)."


def main(arguments: list[str] | None = None, fabrique_session: sessionmaker | None = None) -> int:
    parser = argparse.ArgumentParser(description="Crée le premier compte administrateur d'EduSmart.")
    parser.add_argument("--promouvoir", action="store_true", help="Promouvoir un compte existant avec cet email.")
    args = parser.parse_args(arguments)
    if fabrique_session is None:
        from app.database.session import SessionLocal

        fabrique_session = SessionLocal
    try:
        identifiants = lire_identifiants()
        with fabrique_session() as db:
            print(creer_ou_promouvoir(db, identifiants, promouvoir=args.promouvoir))
    except (CreationAnnulee, comptes.EmailDejaUtilise) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCréation annulée.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
