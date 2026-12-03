"""Hachage des mots de passe (argon2) et jetons d'accès JWT.

Aucun mot de passe en clair n'est stocké, journalisé ni renvoyé : seul le hash argon2
est écrit en base. Les jetons sont signés par HMAC avec ``JWT_SECRET_KEY``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import Settings, settings

_hachage = PasswordHash((Argon2Hasher(),))

# Hash d'un mot de passe jetable : vérifié quand l'email est inconnu, pour que la durée
# d'une connexion ne révèle pas si le compte existe.
_HASH_FACTICE = _hachage.hash("mot-de-passe-factice-pour-egaliser-les-durees")

TYPE_JETON_ACCES = "access"


class JetonInvalide(Exception):
    """Jeton absent, mal signé, expiré ou mal formé. Le détail n'est jamais renvoyé au client."""


def hacher_mot_de_passe(mot_de_passe: str) -> str:
    return _hachage.hash(mot_de_passe)


def verifier_mot_de_passe(mot_de_passe: str, hash_enregistre: str | None) -> bool:
    """Compare un mot de passe à son hash. Sans hash (compte inconnu), compare à un hash factice."""
    if hash_enregistre is None:
        _hachage.verify(mot_de_passe, _HASH_FACTICE)
        return False
    try:
        return _hachage.verify(mot_de_passe, hash_enregistre)
    except Exception:  # hash illisible : refus, sans détail
        return False


def creer_jeton_acces(
    identifiant_utilisateur: int,
    configuration: Settings | None = None,
    duree: timedelta | None = None,
    maintenant: datetime | None = None,
) -> tuple[str, int]:
    """Jeton signé pour l'utilisateur ; renvoie (jeton, durée de validité en secondes).

    Le jeton ne contient que l'identifiant : le rôle et l'état du compte sont relus en
    base à chaque requête, un changement de rôle ou une désactivation s'applique donc aussitôt.
    """
    conf = configuration or settings
    duree = duree if duree is not None else timedelta(minutes=conf.jwt_expire_minutes)
    emis = maintenant or datetime.now(timezone.utc)
    charge: dict[str, Any] = {
        "sub": str(identifiant_utilisateur),
        "type": TYPE_JETON_ACCES,
        "iat": emis,
        "exp": emis + duree,
    }
    jeton = jwt.encode(charge, conf.jwt_secret_key, algorithm=conf.jwt_algorithm)
    return jeton, int(duree.total_seconds())


def lire_jeton_acces(jeton: str, configuration: Settings | None = None) -> int:
    """Identifiant de l'utilisateur d'un jeton valide. Lève ``JetonInvalide`` sinon."""
    conf = configuration or settings
    try:
        charge = jwt.decode(
            jeton,
            conf.jwt_secret_key,
            algorithms=[conf.jwt_algorithm],
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise JetonInvalide(exc.__class__.__name__) from exc
    if charge.get("type") != TYPE_JETON_ACCES:
        raise JetonInvalide("type de jeton inattendu")
    try:
        return int(charge["sub"])
    except (TypeError, ValueError) as exc:
        raise JetonInvalide("sujet invalide") from exc
