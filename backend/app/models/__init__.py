"""Modèles SQLAlchemy (tables créées par les migrations Alembic de backend/alembic/).

- ``Utilisateur`` : compte administrateur ou étudiant (table ``utilisateurs``) ;
- ``Prediction`` : historique des prédictions individuelles (table ``predictions``),
  distinct du jeu Kaggle.

Importer ce paquet enregistre toutes les tables dans ``Base.metadata``.
"""

from app.models.prediction import VARIABLES_SAISIES, Prediction
from app.models.utilisateur import Utilisateur

__all__ = ["VARIABLES_SAISIES", "Prediction", "Utilisateur"]
