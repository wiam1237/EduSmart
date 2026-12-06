"""Modèles SQLAlchemy (tables créées par les migrations Alembic de backend/alembic/).

- ``Utilisateur`` : compte administrateur ou étudiant (table ``utilisateurs``) ;
- ``Prediction`` : historique des prédictions individuelles (table ``predictions``),
  distinct du jeu Kaggle ;
- ``JetonReinitialisation`` : jetons de réinitialisation du mot de passe (table
  ``jetons_reinitialisation``, empreinte SHA-256 seulement) ;
- ``ImportDonnees`` : trace des imports de train.csv par un administrateur (table
  ``imports_donnees``).

Importer ce paquet enregistre toutes les tables dans ``Base.metadata``.
"""

from app.models.import_donnees import ImportDonnees
from app.models.jeton_reinitialisation import JetonReinitialisation
from app.models.prediction import VARIABLES_SAISIES, Prediction
from app.models.utilisateur import Utilisateur

__all__ = ["VARIABLES_SAISIES", "ImportDonnees", "JetonReinitialisation", "Prediction", "Utilisateur"]
