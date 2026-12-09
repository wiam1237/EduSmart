# Plateforme intelligente de productivité étudiante

Plateforme web pour l'analyse, la prédiction et l'amélioration de la
productivité des étudiants, avec un assistant conversationnel branché
sur les résultats réels.

Cette version fournit les données, le modèle, l'API et les écrans : connexion,
prédiction expliquée, historique, tableau de bord, recommandations, assistant
ancré sur les résultats enregistrés et administration. Le jeu de données n'est
pas versionné.

**Reprendre le projet** : [docs/PASSATION.md](docs/PASSATION.md). Référence
des routes pour le frontend : [docs/API.md](docs/API.md).

Le dépôt se clone tel quel. Le dossier local peut s'appeler autrement
que le nom du dépôt : tous les chemins partent de la racine du projet.

## Arborescence

```text
backend/          API FastAPI, configuration, PostgreSQL, tests
frontend/         Application React (Vite)
data/raw          CSV déposés à la main (train, test, sample_submission)
data/processed    Jeux préparés, non versionnés
notebooks/        Analyse exploratoire
src/              Traitement, analyses, modèles, SHAP, recommandations
models/           Préprocesseur, rapports et modèle final, non versionnés
docs/             Traçabilité du cahier des charges
```

Deux rôles sont prévus : administrateur et étudiant.

La correspondance exigence par exigence est dans
[docs/CAHIER_DES_CHARGES_MAPPING.md](docs/CAHIER_DES_CHARGES_MAPPING.md).

## Choix techniques

- Python 3.12 est la version de référence (image Docker). Le code reste
  compatible avec Python 3.13 pour un poste qui ne dispose pas encore de 3.12.
- Les chemins Python passent par `pathlib`.
- Les fins de ligne du dépôt sont LF (`.gitattributes`), y compris sur Windows.
- Les dépendances Data Science sont à la racine. L'image de l'API ne les
  installe pas tant que la prédiction n'est pas branchée.
- PostgreSQL est le stockage des comptes et du futur historique.
  Les CSV Kaggle restent des fichiers : ils ne décrivent pas le suivi
  réel des utilisateurs.
- Les prédictions devront être affichées comme des estimations.
- L'assistant aura un fournisseur interchangeable (API ou modèle open source)
  et ne sera appelé qu'avec un contexte issu des données stockées.
- Docker Desktop suffit sur Apple Silicon et sur Windows : les images
  `python:3.12-slim`, `node:22-alpine` et `postgres:16-alpine` existent
  en ARM64 et en AMD64. Aucune plateforme n'est forcée.
- Docker n'est pas obligatoire pour l'API et React. Il est le moyen le plus
  simple d'obtenir le même PostgreSQL sur les deux systèmes.

## Prérequis

Communs aux deux postes :

- Git
- Python 3.12
- Node.js 22 LTS (Node.js 20 ou plus récent convient)
- Docker Desktop, pour PostgreSQL ou pour toute la pile

### macOS (Apple Silicon)

```bash
brew install python@3.12 node@22 libomp
brew install --cask docker
```

`libomp` est nécessaire pour charger XGBoost sur macOS. L'API, elle, n'en a pas besoin.

Python.org et Node.js.org conviennent aussi. Ouvrir Docker Desktop une fois
avant `docker compose`.

### Windows 10 ou 11

1. Installer [Python 3.12](https://www.python.org/downloads/windows/) en cochant **Add python.exe to PATH**.
2. Installer [Node.js 22 LTS](https://nodejs.org/).
3. Installer [Git for Windows](https://git-scm.com/download/win).
4. Installer [Docker Desktop](https://www.docker.com/products/docker-desktop/) et le laisser démarré.
5. Si XGBoost ne se charge pas, installer le [redistribuable Microsoft Visual C++](https://learn.microsoft.com/fr-fr/cpp/windows/latest-supported-vc-redist) (2015-2022).

Dans PowerShell, si l'activation de l'environnement virtuel est bloquée :

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## Configuration

À la racine du dépôt.

macOS :

```bash
cp .env.example .env
```

Windows (PowerShell) :

```powershell
Copy-Item .env.example .env
```

Changer `POSTGRES_PASSWORD`, puis reporter le même mot de passe dans
`DATABASE_URL`. Éviter les caractères réservés dans une URL (`@`, `:`, `/`).
Le fichier `.env` reste local.

## Démarrage sur macOS

Terminal 1, PostgreSQL :

```bash
docker compose up postgres -d
```

Terminal 2, Python, à la racine :

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r backend/requirements.txt
cd backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Terminal 3, frontend :

```bash
cd frontend
npm ci
npm run dev
```

## Démarrage sur Windows

PowerShell 1 :

```powershell
docker compose up postgres -d
```

PowerShell 2, à la racine :

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r backend\requirements.txt
cd backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

PowerShell 3 :

```powershell
cd frontend
npm ci
npm run dev
```

## Vérifier

- API : http://127.0.0.1:8001/api/health
- Documentation interactive : http://127.0.0.1:8001/docs
- Interface : http://127.0.0.1:5173

La page affiche l'état renvoyé par l'API. `database` vaut `up` lorsque
PostgreSQL accepte la connexion, et `down` lorsqu'il est arrêté. Ce second
cas n'empêche pas l'API de répondre.

Le proxy de développement appelle `127.0.0.1` et non `localhost`.
Sur macOS, `localhost` peut viser une autre adresse IPv6 déjà occupée.

Tests :

```bash
cd backend
python -m pytest
```

Sous Windows, la même commande fonctionne dans l'environnement virtuel activé.

## Tout lancer avec Docker

Docker Desktop doit être démarré. À la racine :

```bash
docker compose up --build
```

La commande est la même sur macOS et Windows.
L'API est publiée sur le port 8001 et l'interface sur le port 5173.
Dans Compose, l'API parle à PostgreSQL par le nom `postgres`, même si
`.env` contient `127.0.0.1` pour un lancement hors Docker.

L'image de l'API n'embarque ni le code ML ni le modèle : `src/`, `models/` et
`data/processed/` sont montés en lecture seule. Générer le modèle et le jeu
préparé avant le premier démarrage (voir « Tout reproduire »), sinon les
routes de prédiction et d'indicateurs répondent 503 avec la commande à lancer.
Pour démarrer seulement l'API et sa base : `docker compose up -d backend`,
puis vérifier http://127.0.0.1:8001/api/health (`"modele": "up"`).

Arrêt :

```bash
docker compose down
```

Les données PostgreSQL restent dans le volume `postgres_data`.
Pour supprimer aussi ce volume : `docker compose down -v`.

## Production

Le fichier `docker-compose.yml` sert au développement (rechargement du code).
Pour une image figée :

```bash
# Dans .env : ENVIRONMENT=production et une JWT_SECRET_KEY générée
# (python -c "import secrets; print(secrets.token_urlsafe(48))").
# L'API refuse la clé d'exemple dès que ENVIRONMENT n'est pas development.
docker compose -f docker-compose.prod.yml up --build
```

L'interface est alors sur http://127.0.0.1:8080. Nginx sert le build React et
transmet `/api` à l'API. `models/` et `data/processed/` doivent déjà exister
(voir [docs/PASSATION.md](docs/PASSATION.md)).

## Si un port est déjà pris

PostgreSQL est publié sur le port 5436 et l'API sur le port 8001, car 5432
à 5435 et 8000 sont souvent déjà utilisés par d'autres projets. À l'intérieur
de Docker, PostgreSQL écoute toujours sur 5432 et l'API sur 8000.

Avant de lancer une migration, vérifier que `DATABASE_URL` vise bien le
PostgreSQL d'EduSmart (conteneur `pfa-postgres`) et pas celui d'un autre projet.

Si 5436 ou 8001 sont eux aussi occupés, changer `POSTGRES_PORT` ou
`BACKEND_PORT` dans `.env`, et le port de `DATABASE_URL` pour un lancement
hors Docker. Le proxy Vite local doit alors viser le même port que l'API.

## Backend

L'API (FastAPI) gère les comptes, l'authentification JWT et les deux rôles
(`administrateur`, `etudiant`), les prédictions expliquées par SHAP, leur
historique et le tableau de bord. Les tables sont créées par les migrations
Alembic de `backend/alembic/`. Toutes les commandes se lancent dans
l'environnement virtuel activé. Le détail de chaque route, avec exemples de
requête et de réponse, est dans [docs/API.md](docs/API.md).

0. Le modèle (`models/`) et le jeu préparé (`data/processed/`) doivent exister.
   Sinon, les générer depuis la racine (voir « Tout reproduire »). L'API les
   charge une seule fois au démarrage ; s'ils manquent, elle démarre quand même,
   le signale dans ses journaux et dans `/api/health` (`"modele": "down"`), et
   les routes concernées répondent 503 avec la commande à lancer.

1. Démarrer PostgreSQL (à la racine) :

   ```bash
   docker compose up postgres -d
   ```

2. Créer ou mettre à jour les tables (depuis `backend/`) :

   ```bash
   cd backend
   python -m alembic upgrade head
   ```

   L'URL de la base vient de `DATABASE_URL` (fichier `.env`) ; elle n'est pas
   écrite dans `alembic.ini`.

3. Créer le premier administrateur (depuis `backend/`) :

   ```bash
   python -m app.scripts.creer_admin
   ```

   L'email, le nom et le mot de passe sont demandés dans le terminal (le mot de
   passe sans écho, deux fois). Ils peuvent aussi venir des variables
   `EDUSMART_ADMIN_EMAIL`, `EDUSMART_ADMIN_NOM` et `EDUSMART_ADMIN_MOT_DE_PASSE`.
   Ne jamais écrire ce mot de passe dans un fichier du dépôt. Pour faire d'un
   compte étudiant existant un administrateur : ajouter `--promouvoir`.

4. Lancer l'API (depuis `backend/`) :

   ```bash
   python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
   ```

5. Ouvrir http://127.0.0.1:8001/docs. S'inscrire avec `POST /api/auth/register`,
   puis cliquer sur **Authorize** et saisir l'email (champ `username`) et le mot
   de passe : les routes protégées reçoivent alors le jeton.

**Clé JWT.** `JWT_SECRET_KEY`, `JWT_ALGORITHM` et `JWT_EXPIRE_MINUTES` se règlent
dans `.env` (voir `.env.example`). La clé d'exemple n'est acceptée qu'avec
`ENVIRONMENT=development` : dans tout autre environnement, l'API refuse de
démarrer. Générer une clé :
`python -c "import secrets; print(secrets.token_urlsafe(48))"`.

### Routes disponibles

| Méthode et route | Rôle requis | Rôle |
| --- | --- | --- |
| `GET /api/health` | aucun | État de l'API, de PostgreSQL et du modèle |
| `POST /api/auth/register` | aucun | Créer un compte étudiant |
| `POST /api/auth/login` | aucun | Obtenir un jeton (formulaire OAuth2 : `username` = email) |
| `GET /api/auth/me` | connecté | Compte connecté |
| `POST /api/auth/password-reset/request` | aucun | Mot de passe oublié : lien (journaux en développement), réponse identique que l'email existe ou non |
| `POST /api/auth/password-reset/confirm` | aucun | Choisir le nouveau mot de passe avec le jeton du lien |
| `GET /api/users/me` | connecté | Consulter son profil |
| `PATCH /api/users/me` | connecté | Modifier son nom complet |
| `POST /api/users/me/password` | connecté | Changer son mot de passe (ancien obligatoire) |
| `DELETE /api/users/me` | connecté | Supprimer son compte et ses prédictions |
| `GET /api/predictions/schema` | connecté | Champs du formulaire : libellés, unités, bornes |
| `POST /api/predictions` | connecté | Prédire un score, l'expliquer (SHAP), le recommander et l'enregistrer |
| `GET /api/predictions/me` | connecté | Son historique, paginé, le plus récent d'abord |
| `GET /api/predictions/{id}` | connecté (propriétaire) | Consulter une de ses prédictions |
| `DELETE /api/predictions/{id}` | connecté (propriétaire) | Supprimer une de ses prédictions |
| `GET /api/predictions/{id}/recommendations` | connecté (propriétaire) | Recommandations d'une prédiction |
| `POST /api/recommendations/simulation` | connecté | Simulation « et si… » : nouveau score estimé, sans enregistrement |
| `GET /api/dashboard/indicators` | connecté | Indicateurs du jeu Kaggle (pas des utilisateurs) |
| `GET /api/dashboard/shap-global` | connecté | Importance SHAP globale du modèle |
| `GET /api/dashboard/me` | connecté | Ses statistiques : nombre, dernier score, évolution |
| `GET /api/admin/users` | administrateur | Lister les comptes (pagination, filtre par rôle) |
| `GET /api/admin/users/{id}` | administrateur | Consulter un compte |
| `PATCH /api/admin/users/{id}` | administrateur | Activer / désactiver, changer le rôle |
| `POST /api/admin/users/{id}/password-reset` | administrateur | Forcer la réinitialisation du mot de passe d'un compte |
| `DELETE /api/admin/users/{id}` | administrateur | Supprimer un compte et ses prédictions |
| `GET /api/admin/predictions` | administrateur | Prédictions de tous les comptes (filtre `utilisateur_id`) |
| `POST /api/admin/dataset` | administrateur | Importer un train.csv : validé, tracé, stocké dans `data/imports/<n°>/` |
| `GET /api/admin/dataset` | administrateur | Historique des imports (qui, quand, résultat) |
| `GET /api/admin/dataset/{id}` | administrateur | Un import et son rapport de validation |
| `POST /api/admin/dataset/{id}/recalcul` | administrateur | Relancer le pipeline et les indicateurs sur un import |
| `DELETE /api/admin/dataset/actif` | administrateur | Revenir aux indicateurs de `data/processed` |
| `GET /api/admin/profils-faibles` | administrateur | Utilisateurs de niveau faible et leurs facteurs SHAP négatifs |
| `GET /api/admin/statistiques` | administrateur | Statistiques de la plateforme (comptes, prédictions, niveaux, activité) |

« Connecté » : étudiant ou administrateur avec un compte actif. Sans jeton
valide : 401 ; compte désactivé ou rôle insuffisant : 403. Le dernier
administrateur actif ne peut être ni supprimé, ni désactivé, ni rétrogradé (409).
Une prédiction d'un autre compte répond 404, comme un identifiant inconnu.

### Tester le parcours dans /docs

1. `POST /api/auth/register` : créer un compte étudiant.
2. **Authorize** : email dans `username`, mot de passe dans `password`.
3. `GET /api/predictions/schema` : les six champs et leurs bornes.
4. `POST /api/predictions` avec l'exemple proposé : score 60,93, niveau
   « eleve », six contributions SHAP triées. Changer une valeur hors bornes
   (par exemple `"focus_score": 150`) : 422 avec un message pour ce champ.
5. `GET /api/predictions/me`, puis `GET /api/predictions/{id}` et
   `DELETE /api/predictions/{id}`.
6. `GET /api/dashboard/indicators`, `/shap-global` et `/me` : les deux premiers
   décrivent le jeu Kaggle, le troisième vos seules prédictions.
7. `GET /api/admin/predictions` : 403 pour un étudiant ; avec un compte créé par
   `python -m app.scripts.creer_admin`, toutes les prédictions.
8. Pour nettoyer : `DELETE /api/users/me` supprime le compte et ses prédictions.

Les tests de l'API tournent sur SQLite en mémoire, sans Docker, avec le vrai
modèle de `models/` (ignorés si `models/` ou `data/processed/` n'ont pas été
générés). Le test d'intégration PostgreSQL (`tests/test_migrations.py`) est
ignoré si la base de `DATABASE_URL` ne répond pas. Lancer depuis `backend/` :
`python -m pytest`.

## Notebook

Après installation des dépendances de la racine et dépôt des trois CSV
dans `data/raw` :

macOS

```bash
source .venv/bin/activate
jupyter lab
```

Windows

```powershell
.\.venv\Scripts\Activate.ps1
jupyter lab
```

Ouvrir les notebooks depuis la racine du dépôt ou depuis `notebooks/` :
`01_analyse_exploratoire.ipynb` (analyse), `02_modelisation.ipynb` (comparaison,
sélection, optimisation, modèle final) et `03_explicabilite.ipynb` (SHAP).
Chaque notebook relance les étapes qu'il commente et réécrit leurs fichiers
(01 : `data/processed/` ; 02 : `models/` jusqu'au modèle final ; 03 : fichiers
SHAP). Les exécuter dans l'ordre 01, 02, 03 : le notebook 02 réécrit le
modèle, et la référence SHAP n'est acceptée que pour le modèle sauvegardé.
Chaque notebook signale les fichiers absents et ne fabrique pas de résultat
à leur place.

Choisir le noyau de `.venv`. Si le noyau « Python 3 (ipykernel) » ne trouve pas
`shap` ou `xgboost`, c'est qu'il a démarré le Python global : lancer Jupyter
depuis l'environnement virtuel activé.

## Données et modèle

### Récupérer le jeu Kaggle

1. Ouvrir la compétition Kaggle
   [Student Productivity Prediction Challenge](https://www.kaggle.com/competitions/student-performance-prediction-machine-learning-challenge),
   avec un compte Kaggle.
2. Rejoindre la compétition et accepter ses règles : sans cela, le
   téléchargement est refusé.
3. Télécharger les fichiers (onglet *Data*, *Download All*).
4. Extraire `train.csv`, `test.csv` et `sample_submission.csv`.
5. Les placer dans `data/raw/`, sans les renommer ni les modifier.

Ces fichiers ne sont pas versionnés. Le détail des fichiers produits et des
décisions de préparation est dans [data/README.md](data/README.md).

### Tout reproduire

Depuis la racine du dépôt, environnement virtuel activé, dans cet ordre
(chaque étape lit les fichiers de la précédente) :

```bash
python -m src.data_processing.pipeline        # data/raw -> data/processed + models/preprocesseur.joblib
python -m src.machine_learning.training       # comparaison des 4 modèles -> models/comparaison_modeles.json
python -m src.machine_learning.selection      # sélection des variables -> models/selection_variables.json
python -m src.machine_learning.tuning         # hyperparamètres -> models/optimisation_hyperparametres.json
python -m src.machine_learning.model_store    # modèle final -> models/modele_final.joblib et .json
python -m src.explainability.shap_explainer   # SHAP -> models/shap_reference.json et shap_importance_globale.json
python -m src.recommendations.engine          # démonstration des recommandations (n'écrit rien)
```

Les commandes sont les mêmes sous Windows. Les résultats sont commentés dans
`notebooks/01_analyse_exploratoire.ipynb`, `notebooks/02_modelisation.ipynb` et
`notebooks/03_explicabilite.ipynb` (à exécuter dans cet ordre, après les commandes).
Un résumé des semaines 1 et 2 est dans [docs/SYNTHESE_S1_S2.md](docs/SYNTHESE_S1_S2.md),
et celui de toute la partie 1 (S1 à S5) dans [docs/SYNTHESE_PARTIE1.md](docs/SYNTHESE_PARTIE1.md).

### Résultat principal

Le modèle retenu est une **régression linéaire** sur six variables :
`study_hours_per_day`, `focus_score`, `sleep_hours`, `phone_usage_hours`,
`stress_level` et `attendance_percentage`. Elle obtient la plus faible RMSE
en validation croisée devant XGBoost, la forêt aléatoire et l'arbre de
décision ; sur le jeu de validation, RMSE ≈ 0,003 point et R² ≈ 1.

Selon SHAP (moyenne des |contributions| sur la validation), les heures d'étude
pèsent le plus (34 %), devant la concentration (19 %), le sommeil (16 %), le
téléphone (15 %), le stress (9 %) et la présence (8 %). Ces contributions
décrivent le modèle, pas un effet causal.

Ce score presque parfait vient du jeu **synthétique** : la cible y est une
formule linéaire exacte de ces six variables, l'erreur restante n'étant que
l'arrondi au centième. Il ne faut pas l'attendre sur des données réelles,
et les prédictions restent présentées comme des estimations.

## Ce qui n'est pas encore développé

- Écrans administrateur ou étudiant, dont le formulaire de prédiction et le
  tableau de bord (toutes les routes nécessaires sont prêtes côté API, voir
  [docs/API.md](docs/API.md)).
- Dialogue avec un modèle de langage.

La prochaine phase est le frontend, branché sur ces routes. Pour reprendre le
projet : [docs/PASSATION.md](docs/PASSATION.md) (ce qui est livré, comment tout
relancer depuis un clone neuf, ce qui reste à faire).
