# Cahier des charges — matrice de traçabilité

Ce document relie chaque exigence au module qui la prend en charge.
L'initialisation a préparé les emplacements et les contrats. Les semaines 1
et 2 ont réalisé la préparation des données, l'analyse exploratoire, les
indicateurs et la modélisation (comparaison, sélection, optimisation, modèle
final) ainsi que l'explicabilité SHAP côté modèle (importance globale et
explication individuelle). La semaine 3 a réalisé les tables (migrations
Alembic), les comptes, l'authentification JWT, les deux rôles et
l'administration des comptes. La semaine 4 a réalisé l'API métier : chargement
du modèle au démarrage, prédiction expliquée et enregistrée, historique,
tableau de bord (indicateurs Kaggle, SHAP global, statistiques personnelles) ;
routes décrites dans `docs/API.md`. La semaine 5 a réalisé les recommandations
personnalisées (moteur de règles, enregistrement avec la prédiction, simulation
« et si… ») et la note de passation (`docs/PASSATION.md`). La partie 6 a complété
les exigences backend restantes : réinitialisation du mot de passe (3.1), mise à
jour des données par l'administrateur (3.2), profils à faible productivité (1.3)
et statistiques globales de la plateforme (3.1). L'assistant répond à partir des
résultats stockés (`POST /api/assistant/questions`) et les écrans React les affichent.

Statuts utilisés :

- **Prêt** : élément réalisé et utilisable ; la colonne Composants donne le fichier qui le réalise.
- **Préparé** : emplacement, contrat ou règle fixé, implémentation à venir.
- **Hors étape** : explicitement reporté, sans simulation de résultat.

Les prédictions sont des estimations. Le jeu Kaggle
(`train.csv`, `test.csv`, `sample_submission.csv`) sert à l'entraînement
et à l'évaluation. Les saisies des utilisateurs et leur historique
sont stockés à part, dans la table PostgreSQL `predictions`. Le jeu Kaggle n'est pas présenté
comme un suivi longitudinal.

## Plateforme

| Exigence | Module | Composants | Validation prévue | Statut |
| --- | --- | --- | --- | --- |
| Collecter et gérer les données étudiants | Data | `src/data_processing/pipeline.py`, `backend/app/services/jeux_donnees.py` | Les trois CSV sont lus depuis `data/raw` ; les jeux préparés sont écrits dans `data/processed` ; un train.csv importé par l'administrateur est validé et stocké dans `data/imports/<n°>/` | Prêt (`POST /api/admin/dataset`, `backend/tests/test_jeux_donnees.py`) |
| Analyser habitudes et comportements | Data Science | `notebooks/01_analyse_exploratoire.ipynb`, `src/exploratory_analysis/indicators.py` | Les analyses listées plus bas s'appuient sur les colonnes réellement présentes | Prêt |
| Prédire un score de productivité | Machine Learning | `src/machine_learning/model_store.py`, `models/` | Une prédiction individuelle consomme le modèle sauvegardé et un formulaire | Prêt (`POST /api/predictions`, formulaire `frontend/src/pages/PredictionPages.jsx`) |
| Identifier les facteurs d'influence | Data Science, explicabilité | `src/exploratory_analysis/indicators.py`, `src/explainability/shap_explainer.py` | Les facteurs affichés proviennent du calcul, pas d'une liste figée | Prêt pour les facteurs associés (corrélations) et l'importance SHAP du modèle |
| Expliquer avec SHAP | Explicabilité | `src/explainability/shap_explainer.py`, `notebooks/03_explicabilite.ipynb`, `models/` | Importance globale et contribution d'une prédiction individuelle | Prêt (`GET /api/dashboard/shap-global`, barres dans `frontend/src/components/Barres.jsx`) |
| Recommandations personnalisées | Recommandations | `src/recommendations/engine.py`, `backend/app/services/prediction.py`, `POST /api/predictions`, `GET /api/predictions/{id}/recommendations`, `POST /api/recommendations/simulation` | Chaque conseil est lié à une règle et aux facteurs de l'étudiant (`regle`, `variable`, contribution SHAP, gain = coefficient × écart) ; cibles dans des plages saines (`backend/tests/test_recommendations_engine.py`, `test_recommandations_api.py`, `test_parcours_complet.py`) | Prêt (cartes et curseurs dans `frontend/src/pages/PredictionPages.jsx`) |
| Tableaux de bord interactifs | Data Science, frontend | `src/exploratory_analysis/indicators.py`, `backend/app/services/indicateurs.py`, `backend/app/api/routes/dashboard.py`, `frontend/src/pages/TableauPage.jsx` | Chaque indicateur affiché a une source calculée ; indicateurs Kaggle et statistiques personnelles dans des réponses séparées, chacune avec sa `source` (`backend/tests/test_dashboard.py`) | Prêt |
| Assistant ancré sur les résultats réels | Assistant | `backend/app/services/assistant/`, `POST /api/assistant/questions`, `frontend/src/pages/AssistantPage.jsx` | Aucune statistique n'est produite si elle n'est pas stockée (`backend/tests/test_assistant.py`) | Prêt |
| Administration des utilisateurs, des données et du suivi | Administration | `backend/app/api/routes/admin.py`, `require_admin` (`backend/app/api/deps.py`), `frontend/src/pages/AdminPage.jsx` | Un compte administrateur gère les comptes et le jeu ; un étudiant ne le peut pas (403) | Prêt |
| Deux rôles seulement | Authentification | `backend/app/core/roles.py`, colonne `role` de `utilisateurs` | L'énumération contient uniquement `administrateur` et `etudiant` ; un autre rôle est refusé (422) | Prêt |
| Comptes et authentification | Authentification | `backend/app/api/routes/auth.py`, `backend/app/core/security.py`, `backend/app/services/comptes.py` | Inscription étudiant, connexion JWT, mot de passe haché argon2, jamais renvoyé (`backend/tests/test_auth.py`, `test_profil.py`) | Prêt |
| Réinitialisation du mot de passe (3.1) | Authentification | `backend/app/services/reinitialisation.py`, `backend/app/models/jeton_reinitialisation.py` (migration `0003`), `POST /api/auth/password-reset/request` et `/confirm`, `POST /api/admin/users/{id}/password-reset`, pages `/mot-de-passe-oublie` et `/reinitialiser-mot-de-passe` | Jeton aléatoire stocké haché (SHA-256), 30 min, usage unique ; réponse identique que l'email existe ou non ; sans service d'email, lien journalisé en développement seulement ; sessions ouvertes fermées après réinitialisation ; réinitialisation forcée par l'administrateur (`backend/tests/test_reinitialisation.py`) | Prêt |

## Module Data

Point d'entrée : `python -m src.data_processing.pipeline`. Chaque étape est
décrite, avec ses comptes de lignes, dans `data/processed/rapport_preparation.json`.
Tests : `backend/tests/test_pipeline.py`.

| Exigence | Composants | Validation prévue | Statut |
| --- | --- | --- | --- |
| Import de `train.csv`, `test.csv`, `sample_submission.csv` | `src/data_processing/contract.py`, `src/data_processing/pipeline.py`, `data/raw/` | `inspect_raw_files()` reflète la présence réelle des trois fichiers ; le pipeline les lit sans les modifier | Prêt |
| Exploration et validation | `notebooks/01_analyse_exploratoire.ipynb` (section 1), `src/data_processing/pipeline.py` (étape `exploration_validation`) | Le notebook s'arrête sur un état explicite si un fichier manque ; le pipeline contrôle les colonnes attendues | Prêt |
| Valeurs manquantes, doublons, valeurs aberrantes | `src/data_processing/pipeline.py` (étapes `missing_values`, `duplicates`, `outliers`) | Un rapport compte les lignes modifiées ou écartées | Prêt |
| Encodage des variables catégorielles | `src/data_processing/pipeline.py` (`construire_preprocesseur`) | Les colonnes catégorielles du fichier réel sont encodées, les autres inchangées dans leur rôle | Prêt |
| Normalisation numérique lorsque nécessaire | `src/data_processing/pipeline.py` (option `--sans-normalisation`) | La normalisation est justifiée par le modèle qui la requiert | Prêt |
| Séparation entraînement / évaluation | `src/data_processing/pipeline.py` (80/20, `random_state` = 42) | Le jeu d'évaluation n'est pas réutilisé pour ajuster le modèle | Prêt |
| Stockage des données préparées | `src/data_processing/pipeline.py`, `data/processed/`, `models/preprocesseur.joblib` | Les fichiers produits sont ignorés par Git | Prêt |
| Mise à jour par l'administrateur (3.2) | `backend/app/services/jeux_donnees.py`, `POST /api/admin/dataset`, `POST /api/admin/dataset/{id}/recalcul`, table `imports_donnees` (migration `0004`) | Structure vérifiée (colonnes, types, bornes de `BORNES_VALIDES`) avec rapport d'erreurs par colonne et numéro de ligne ; fichier validé stocké dans `data/imports/<n°>/`, jamais dans `data/raw` ; pipeline et indicateurs recalculables ; imports tracés (qui, quand, résultat) ; un étudiant reçoit 403 (`backend/tests/test_jeux_donnees.py`) | Prêt côté API ; réentraînement du modèle : commande manuelle (`EDUSMART_DOSSIER_BRUT`, voir `docs/PASSATION.md`) |

## Module Data Science

Les analyses sont dans `notebooks/01_analyse_exploratoire.ipynb` (section 2).
Les indicateurs sont calculés par `src/exploratory_analysis/indicators.py`
(`calculer_indicateurs`), testés par `backend/tests/test_indicators.py` et
présentés dans la section 3 du notebook.

| Exigence | Composants | Validation prévue | Statut |
| --- | --- | --- | --- |
| Distribution des scores de productivité | `notebooks/01_analyse_exploratoire.ipynb`, section 2.1 | Graphique calculé sur le fichier présent | Prêt |
| Habitudes d'étude | idem, section 2.2 | Idem | Prêt |
| Influence du sommeil | idem, section 2.3 | Idem | Prêt |
| Utilisation des appareils numériques | idem, section 2.4 | Idem | Prêt |
| Relations concentration, stress et productivité | idem, section 2.5 | Idem | Prêt |
| Facteurs associés à la productivité | idem, section 2.8 | La liste affichée correspond au calcul | Prêt |
| Nombre d'étudiants analysés | `indicators.py`, `nombre_etudiants_analyses` | Compte des lignes réellement chargées | Prêt |
| Score moyen de productivité | `indicators.py`, `score_moyen_productivite` | Moyenne du jeu chargé | Prêt |
| Répartition des niveaux de productivité | `indicators.py`, `repartition_niveaux_productivite` | Effectifs par niveau présent dans les données | Prêt |
| Moyenne des heures d'étude | `indicators.py`, `moyenne_heures_etude` | Moyenne de la colonne identifiée dans le fichier | Prêt |
| Moyenne des heures de sommeil | `indicators.py`, `moyenne_heures_sommeil` | Idem | Prêt |
| Répartition des niveaux de concentration | `indicators.py`, `repartition_niveaux_concentration` | Effectifs par niveau | Prêt |
| Facteurs les plus associés | `indicators.py`, `facteurs_les_plus_associes` | Cohérent avec l'analyse ou avec SHAP, selon la phase | Prêt (corrélations) |

Les facteurs associés sont des corrélations : une association statistique,
pas un lien de cause à effet.

## Module Machine Learning

Les résultats sont commentés dans `notebooks/02_modelisation.ipynb`.

| Exigence | Composants | Validation prévue | Statut |
| --- | --- | --- | --- |
| Linear Regression | `src/machine_learning/training.py` (`CANDIDATE_MODELS` dans `registry.py`), résultat dans `models/comparaison_modeles.json` | Le modèle est entraîné et comparé aux trois autres | Prêt |
| Decision Tree Regressor | idem | idem | Prêt |
| Random Forest Regressor | idem | idem | Prêt |
| XGBoost Regressor | idem, dépendance `xgboost` | idem | Prêt |
| Sélection des variables pertinentes | `src/machine_learning/selection.py`, résultat dans `models/selection_variables.json` | Les variables retenues sont justifiées et enregistrées avec le modèle | Prêt |
| Séparation entraînement / validation | `src/data_processing/pipeline.py`, validation croisée dans `training.py` et `tuning.py` | Jeu de validation distinct du jeu d'ajustement | Prêt |
| Optimisation des hyperparamètres | `src/machine_learning/tuning.py`, résultat dans `models/optimisation_hyperparametres.json` | Grille ou recherche documentée, sans fuite du jeu d'évaluation | Prêt |
| MAE, MSE, RMSE, R² | `src/evaluation/metrics.py` (`EVALUATION_METRICS`) | Les quatre métriques sont produites pour chaque candidat | Prêt |
| Sauvegarde et chargement du meilleur modèle | `src/machine_learning/model_store.py`, `models/modele_final.joblib`, `models/modele_final.json` | Le fichier rechargé redonne la même prédiction sur un exemple connu (`backend/tests/test_model_store.py`) | Prêt |
| Prédiction individuelle par formulaire | `predire_un_etudiant` dans `model_store.py`, `POST /api/predictions`, `GET /api/predictions/schema`, `frontend/src/pages/PredictionPages.jsx` | Le formulaire reprend les variables attendues par le modèle sauvegardé ; une saisie refusée donne un message par champ (422) | Prêt |

Tests : `test_training.py`, `test_selection.py`, `test_tuning.py`,
`test_metrics.py` et `test_model_store.py` dans `backend/tests/`.

Modèle retenu : régression linéaire sur six variables (`study_hours_per_day`,
`focus_score`, `sleep_hours`, `phone_usage_hours`, `stress_level`,
`attendance_percentage`). Le jeu est synthétique : la cible est une formule
linéaire exacte de ces variables, d'où un R² de validation proche de 1.
Ce résultat ne se transposerait pas tel quel à des données réelles.

## Explicabilité, recommandations et assistant

| Exigence | Composants | Validation prévue | Statut |
| --- | --- | --- | --- |
| Variables les plus influentes globalement | `src/explainability/`, `GET /api/dashboard/shap-global`, `frontend/src/components/Barres.jsx` | Le graphique SHAP correspond au modèle sauvegardé | Prêt |
| Facteurs d'une prédiction individuelle | `src/explainability/`, `POST /api/predictions`, `frontend/src/pages/PredictionPages.jsx` | Les contributions concernent la saisie de cet étudiant | Prêt |
| Explications compréhensibles | `backend/app/services/assistant/reponse.py` | Le texte reprend les contributions calculées | Prêt |
| Recommandations par règles et facteurs du modèle | `src/recommendations/engine.py` (`REGLES`) | Chaque conseil cite la règle et le facteur qui l'ont déclenché | Prêt (au plus 3, triées par gain estimé) |
| Conseils adaptés à l'étudiant | `src/recommendations/engine.py` | Deux saisies différentes peuvent produire des conseils différents | Prêt (aucun conseil hors plage saine ; message positif si rien n'est à améliorer) |
| Questions sur la productivité | `CAPABILITIES`, `backend/app/services/assistant/dialogue.py` | La réponse s'appuie sur un extrait de données disponibles | Prêt |
| Expliquer une prédiction | `CAPABILITIES`, `backend/tests/test_assistant.py` | Le texte correspond à l'explication SHAP stockée | Prêt |
| Interpréter les indicateurs | `CAPABILITIES` | Les chiffres cités sont ceux du tableau de bord | Prêt |
| Exploiter SHAP | `CAPABILITIES` | Aucune importance n'est ajoutée hors résultat SHAP | Prêt |
| Conseils personnalisés via l'assistant | `CAPABILITIES` | Les conseils viennent du moteur de règles | Prêt |
| Accès limité aux données réelles | `GROUNDING_RULES`, `LanguageModelProvider` | Le fournisseur reçoit un contexte construit par la plateforme | Prêt |
| Ne pas inventer de scores ni de statistiques | `GROUNDING_RULES`, `backend/tests/test_assistant.py` | Si la donnée manque, la réponse le dit | Prêt |
| API LLM ou modèle open source | `backend/app/services/assistant/provider.py` (`LanguageModelProvider`, `FormateurAncre` par défaut) | Un fournisseur peut être branché sans modifier les règles d'ancrage | Prêt |

## Historique et administration

| Exigence | Composants | Validation prévue | Statut |
| --- | --- | --- | --- |
| Conserver les prédictions successives | `backend/app/models/prediction.py`, table `predictions` (migration `0001`) | Chaque prédiction reste consultable après redémarrage | Prêt (saisie, score brut et affiché, explication SHAP et version du modèle enregistrés ; `GET /api/predictions/{id}` ; supprimée en cascade avec le compte) |
| Historique par étudiant | `backend/app/api/routes/predictions.py`, `/api/dashboard/me` | Un étudiant ne voit que ses prédictions : celle d'un autre compte répond 404 (`backend/tests/test_historique.py`) | Prêt (paginé, le plus récent d'abord ; suppression) |
| Suivi des prédictions par l'administrateur | `GET /api/admin/predictions` | Toutes les prédictions, filtrables par compte ; 403 pour un étudiant | Prêt |
| Indicateurs globaux pour l'administrateur (3.1) | `backend/app/services/plateforme.py`, `GET /api/admin/statistiques` | Comptes par rôle et actifs, nombre de prédictions, score moyen, répartition des niveaux (dernière prédiction de chaque utilisateur), activité sur 7 et 30 jours et par jour ; `source.type = "plateforme"`, séparé des indicateurs Kaggle (`backend/tests/test_plateforme.py`) | Prêt côté API |
| Profils à faible productivité (1.3) | `backend/app/services/plateforme.py`, `GET /api/admin/profils-faibles` | Dernière prédiction de chaque utilisateur de niveau faible (score < 40), avec ses principales contributions SHAP négatives ; paginé (`backend/tests/test_plateforme.py`) | Prêt côté API |
| Gestion des comptes | `backend/app/api/routes/admin.py`, `backend/app/api/routes/utilisateurs.py`, `app.scripts.creer_admin` | Création, consultation, désactivation, changement de rôle et suppression sans rôle supplémentaire ; le dernier administrateur actif est protégé | Prêt |
| Gestion et mise à jour des données | `backend/app/services/jeux_donnees.py`, `/api/admin/dataset`, table `imports_donnees` | Le remplacement du jeu est tracé et réservé à l'administrateur ; `data/raw` n'est jamais modifié | Prêt côté API |

## Socle technique de cette étape

| Exigence | Composants | Validation | Statut |
| --- | --- | --- | --- |
| API FastAPI | `backend/app/main.py` | `GET /api/health` répond | Prêt |
| Modèle chargé une seule fois | `backend/app/services/prediction.py` (lifespan de `main.py`) | Version de scikit-learn, empreintes du modèle et de la référence SHAP contrôlées au démarrage ; `models/` vide : message clair, routes concernées en 503, `"modele": "down"` dans `/api/health` | Prêt |
| Validation Pydantic | `backend/app/schemas/` | Le schéma de santé décrit la réponse | Prêt |
| PostgreSQL et SQLAlchemy | `backend/app/database/`, `backend/app/models/`, service Compose | Le champ `database` vaut `up` lorsque PostgreSQL est démarré, `down` sinon | Prêt |
| Migrations | `backend/alembic/`, `backend/alembic.ini` | Les migrations 0001 et 0002 redonnent exactement les modèles (`alembic check`) et s'annulent sans perdre les prédictions existantes ; base PostgreSQL à jour (`backend/tests/test_migrations.py`) | Prêt |
| Authentification et rôles | `backend/app/core/security.py`, `backend/app/api/deps.py` | Jeton expiré, falsifié ou d'un compte supprimé : 401 ; compte désactivé : 403 ; étudiant sur une route admin : 403 | Prêt |
| Configuration et secrets | `backend/app/core/config.py`, `.env.example`, `.gitignore` | `.env` n'est pas versionné ; hors développement, l'API refuse de démarrer avec la clé JWT d'exemple | Prêt |
| Journalisation | `backend/app/core/logging.py` | Les erreurs inattendues sont journalisées sans renvoyer la pile au client | Prêt |
| Exceptions | `backend/app/core/exceptions.py` | Une route inconnue reste une erreur 404 ; une erreur 422 ne renvoie jamais la valeur reçue (mot de passe) | Prêt |
| React, Vite, JavaScript | `frontend/` | La page d'accueil affiche l'état réel de l'API | Prêt |
| Docker Compose multi-architecture | `docker-compose.yml`, Dockerfiles | PostgreSQL, backend et frontend sont définis sans plateforme forcée ; `src/`, `models/` et `data/processed/` montés en lecture seule dans l'API, image sans shap ni xgboost | Prêt |
| Tests | `backend/tests/` | `python -m pytest` depuis `backend/` | Prêt |
| Chemins portables | `pathlib`, `.gitattributes` | Aucun chemin absolu macOS ou Windows dans le code | Prêt |

## Limites à respecter dans les phases suivantes

- Ne pas présenter une prédiction comme un résultat certain.
- Ne pas mélanger une ligne du jeu Kaggle avec le compte d'un étudiant.
- Ne pas présenter les indicateurs du jeu Kaggle comme des statistiques des utilisateurs.
- Ne pas recommander une valeur hors plage saine, même si le modèle linéaire y gagnerait (sommeil au-delà de 9 h, par exemple).
- Ne pas calculer un indicateur de tableau de bord à partir de valeurs inventées.
- Ne pas faire répondre l'assistant lorsqu'aucun résultat stocké ne permet de répondre.
- Ne pas ajouter de rôle technicien.
- Ne jamais renvoyer ni journaliser un mot de passe ou son hash.
