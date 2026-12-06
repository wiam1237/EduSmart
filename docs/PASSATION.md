# Note de passation — partie 1 (S1 à S5) vers partie 2 (S6 à S10)

Cette note sert à reprendre EduSmart sans avoir suivi la partie 1. Elle dit ce
qui est livré, comment tout relancer depuis un clone neuf et ce que le frontend
doit savoir pour se brancher sur l'API. Le détail de chaque route, avec des
exemples JSON réels, est dans [API.md](API.md).

## 1. Ce qui est livré

| Bloc | Contenu | Où |
| --- | --- | --- |
| Données | Pipeline de préparation du jeu Kaggle (contrôles, valeurs manquantes, doublons, valeurs aberrantes, encodage, normalisation, séparation 80/20) | `src/data_processing/pipeline.py`, `data/README.md` |
| Analyse | Analyse exploratoire et indicateurs du tableau de bord | `notebooks/01_analyse_exploratoire.ipynb`, `src/exploratory_analysis/indicators.py` |
| Modèle | Comparaison des 4 modèles imposés, sélection des variables, optimisation, modèle final (régression linéaire, 6 variables) | `src/machine_learning/`, `notebooks/02_modelisation.ipynb`, `models/modele_final.*` |
| SHAP | Importance globale et explication de chaque prédiction | `src/explainability/shap_explainer.py`, `notebooks/03_explicabilite.ipynb`, `models/shap_*.json` |
| Recommandations | Moteur de règles avec plages saines, au plus 3 conseils, gain estimé par le modèle, score simulé | `src/recommendations/engine.py` |
| API | Comptes et rôles (JWT), réinitialisation du mot de passe, prédiction expliquée et enregistrée, recommandations, simulation « et si… », historique, tableau de bord, administration (comptes, import de données, profils faibles, statistiques de la plateforme) | `backend/app/`, migrations `backend/alembic/` (0001 à 0004) |
| Tests | 306 tests, dont un parcours complet de l'étudiant | `backend/tests/` |

Le frontend actuel ne fait qu'afficher l'état de l'API (`frontend/src/pages/HomePage.jsx`).

## 2. Ce qui reste à faire (partie 2, S6 à S10)

1. **Connexion et profil** : inscription, connexion, déconnexion, profil (nom, mot de
   passe, suppression du compte), « mot de passe oublié » (formulaire email, puis page
   `/reinitialiser-mot-de-passe?jeton=…` qui appelle `POST /api/auth/password-reset/confirm`) ;
   écrans administrateur selon le rôle (`GET /api/auth/me` donne `role`) : comptes
   (dont la réinitialisation forcée), import d'un train.csv avec affichage du rapport
   d'erreurs, profils à faible productivité, statistiques de la plateforme.
2. **Formulaire et résultat** : formulaire construit depuis `GET /api/predictions/schema`,
   affichage du score, du niveau et de l'avertissement, contributions SHAP (barres ou
   cascade) et historique (`/api/predictions/me`, détail, suppression).
3. **Tableau de bord et recommandations** : indicateurs Kaggle et SHAP global d'un côté,
   statistiques personnelles et courbe d'évolution de l'autre ; cartes de
   recommandations et curseurs « et si… » (`POST /api/recommendations/simulation`).
4. **Assistant intelligent** : emplacement prêt (`backend/app/services/assistant/`,
   règles d'ancrage dans `GROUNDING_RULES`) ; il doit répondre à partir des résultats
   stockés (prédiction, SHAP, recommandations, indicateurs) et dire quand une donnée manque.
5. **Tests et déploiement** : tests du frontend, recette du parcours complet, image et
   configuration de production (clé JWT réelle, `ENVIRONMENT` différent de `development`).

## 3. Tout relancer depuis un clone neuf

Prérequis : Python 3.12, Node.js 22, Git, Docker Desktop démarré (voir le README).
Toutes les commandes partent de la racine du dépôt, sauf indication contraire.

1. Configuration :

   ```bash
   cp .env.example .env            # Windows : Copy-Item .env.example .env
   ```

   Changer `POSTGRES_PASSWORD` et reporter la même valeur dans `DATABASE_URL`.

2. Environnement Python :

   ```bash
   python3.12 -m venv .venv        # Windows : py -3.12 -m venv .venv
   source .venv/bin/activate       # Windows : .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   python -m pip install -r backend/requirements.txt
   ```

3. Jeu Kaggle : télécharger `train.csv`, `test.csv` et `sample_submission.csv` depuis la
   compétition *Student Productivity Prediction Challenge* (rejoindre la compétition
   d'abord), puis les placer dans `data/raw/` sans les modifier.

4. Données, modèle et SHAP (dans cet ordre, quelques minutes au total) :

   ```bash
   python -m src.data_processing.pipeline
   python -m src.machine_learning.training
   python -m src.machine_learning.selection
   python -m src.machine_learning.tuning
   python -m src.machine_learning.model_store
   python -m src.explainability.shap_explainer
   python -m src.recommendations.engine          # démonstration, n'écrit rien
   ```

5. PostgreSQL :

   ```bash
   docker compose up postgres -d
   ```

   **Port** : PostgreSQL est publié sur **5436** (5432 à 5435 sont souvent pris par
   d'autres projets). Si 5436 est pris aussi, changer `POSTGRES_PORT` dans `.env` et le
   port de `DATABASE_URL`, puis relancer la commande. Toujours vérifier que
   `DATABASE_URL` vise bien le conteneur `pfa-postgres` avant une migration.

6. Tables (migrations Alembic) :

   ```bash
   cd backend
   python -m alembic upgrade head   # doit afficher 0004 avec : python -m alembic current
   ```

7. Premier administrateur (toujours depuis `backend/`) :

   ```bash
   python -m app.scripts.creer_admin
   ```

   Email, nom et mot de passe sont demandés dans le terminal. Ne jamais écrire ce mot
   de passe dans un fichier du dépôt.

8. API (toujours depuis `backend/`) :

   ```bash
   python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
   ```

   Vérifier http://127.0.0.1:8001/api/health : `"database": "up"` et `"modele": "up"`.
   Si `modele` vaut `"down"`, l'étape 4 n'a pas été faite : le journal de l'API dit
   quelle commande lancer.

9. Documentation interactive : http://127.0.0.1:8001/docs. S'inscrire
   (`POST /api/auth/register`), cliquer sur **Authorize** (email dans `username`), puis
   essayer les routes. Le parcours conseillé est dans le README (« Tester le parcours
   dans /docs »).

10. Frontend (autre terminal) :

    ```bash
    cd frontend
    npm ci
    npm run dev                      # http://127.0.0.1:5173
    ```

11. Tests (depuis `backend/`) : `python -m pytest` (306 tests, environ 5 minutes).

Variante tout Docker : `docker compose up --build` après l'étape 4. L'image de l'API
n'embarque pas le modèle : `src/`, `models/` et `data/processed/` sont montés en lecture
seule, il faut donc les avoir générés avant. `data/raw/` est monté en lecture seule et
`data/imports/` en écriture (imports de l'administrateur).

### Réentraîner le modèle sur un train.csv importé (manuel)

L'API valide, stocke (`data/imports/<n°>/`) et recalcule le pipeline et les indicateurs
d'un import, mais ne remplace **jamais** le modèle. Pour réentraîner sur l'import n°4
(fichier validé, visible dans `GET /api/admin/dataset`), depuis la racine du dépôt :

1. Sauvegarder `models/` et `data/processed/` (ils vont être réécrits).
2. Désigner le dossier de l'import comme dossier brut pour toute la session, puis
   relancer la chaîne de l'étape 4 :

   ```bash
   # Windows (PowerShell) : $env:EDUSMART_DOSSIER_BRUT = "data/imports/0004"
   export EDUSMART_DOSSIER_BRUT=data/imports/0004
   python -m src.data_processing.pipeline
   python -m src.machine_learning.training
   python -m src.machine_learning.selection
   python -m src.machine_learning.tuning
   python -m src.machine_learning.model_store
   python -m src.explainability.shap_explainer
   unset EDUSMART_DOSSIER_BRUT        # PowerShell : Remove-Item Env:EDUSMART_DOSSIER_BRUT
   ```

   `data/raw/` n'est pas modifié. Relire les métriques de `models/modele_final.json`
   avant de garder le nouveau modèle.
3. Redémarrer l'API. Une nouvelle empreinte de modèle est chargée : les prédictions
   déjà enregistrées gardent leur score, mais leurs recommandations répondent 409 si
   elles n'avaient pas été calculées.
4. Revenir aux indicateurs de `data/processed` si besoin : `DELETE /api/admin/dataset/actif`.

## 4. Le formulaire de prédiction

`GET /api/predictions/schema` fournit les champs dans l'ordre, avec libellés, unités et
bornes : construire le formulaire à partir de cette réponse plutôt que d'écrire les
valeurs en dur (elles viennent du modèle sauvegardé).

| Champ (`nom`) | Libellé | Unité | Bornes acceptées | Vu à l'entraînement | Pré-remplissage (médiane) |
| --- | --- | --- | --- | --- | --- |
| `study_hours_per_day` | Heures d'étude par jour | h | 0 à 24 | 0,5 à 10 | 5,29 |
| `focus_score` | Score de concentration | /100 | 0 à 100 | 30 à 99 | 65 |
| `sleep_hours` | Heures de sommeil | h | 0 à 24 | 3 à 10 | 6,54 |
| `phone_usage_hours` | Temps d'utilisation du téléphone | h | 0 à 24 | 0,5 à 12 | 6,21 |
| `stress_level` | Niveau de stress | /10 | 1 à 10 | 1 à 10 | 5 |
| `attendance_percentage` | Taux de présence | % | 0 à 100 | 40 à 99,99 | 69,77 |

- Les six champs sont obligatoires ; nombres entiers ou décimaux, bornes incluses.
- Une valeur acceptée mais hors de la plage vue à l'entraînement est une extrapolation :
  le frontend peut le signaler sans bloquer.
- Une saisie refusée donne **422** avec un élément par champ :
  `{"detail": [{"loc": ["body", "focus_score"], "msg": "150 hors des bornes [0 ; 100]", ...}]}`.
  `loc[1]` est le nom du champ, pour placer le message sous le bon champ.

## 5. Échelles et lecture des résultats

- **Score de productivité** : entre 0 et 100, arrondi au centième. Si le modèle sort de
  l'échelle, `score_borne` vaut `true` et le score est ramené à 0 ou 100.
- **Niveaux** (seuils de `indicators.py`) : `faible` sous 40, `moyen` de 40 à moins de 60,
  `eleve` à partir de 60. Concentration dans les indicateurs : seuils 50 et 80.
- **Contributions SHAP** (`explication.contributions`, déjà triées) : en points de score,
  par rapport à l'étudiant moyen du jeu d'entraînement. Positive : la valeur saisie fait
  monter le score ; négative : elle le fait baisser. `valeur_de_base` + somme des
  contributions = `score_brut`.
- **Recommandations** : au plus 3, triées par `gain_estime` (points, coefficient du modèle
  × écart). Chacune donne la règle déclenchée (`regle`), la valeur actuelle et la cible
  dans une plage saine (sommeil jamais au-delà de 9 h, étude plafonnée à 6 h, étude +
  sommeil + téléphone ≤ 24 h), une priorité, un titre, un conseil et la mention
  « estimation statistique, pas une garantie ». Liste vide et message « Bravo… » si
  tout est déjà dans les plages saines. `score_simule` = score si tout est appliqué.
- **Simulation** : renvoie le score simulé, l'écart et des `avertissements` quand une
  valeur sort des plages saines (par exemple plus de 9 h de sommeil, que le modèle
  linéaire récompense mais qui n'est pas un objectif).

## 6. Authentification côté frontend

1. **Connexion** : `POST /api/auth/login` en **formulaire** (`application/x-www-form-urlencoded`),
   champs `username` (l'email) et `password` :

   ```js
   const corps = new URLSearchParams({ username: email, password: motDePasse });
   const reponse = await fetch("/api/auth/login", { method: "POST", body: corps });
   const { access_token, expires_in } = await reponse.json();
   ```

2. **Appels protégés** : en-tête `Authorization: Bearer <access_token>`.
3. **Durée** : `expires_in` secondes, une heure par défaut (`JWT_EXPIRE_MINUTES`). Pas de
   jeton de rafraîchissement : à l'expiration, l'API répond 401 et le frontend renvoie
   vers la connexion.
4. **Erreurs** : 401 = jeton absent, invalide, expiré, compte supprimé ou mot de passe
   réinitialisé depuis la connexion ; 403 = compte
   désactivé ou route administrateur pour un étudiant ; 404 sur la prédiction d'un autre
   compte ; 422 = champs refusés ; 503 = modèle ou données absents côté serveur.
5. **Rôles** : `etudiant` et `administrateur` seulement. L'inscription crée toujours un
   étudiant ; un administrateur est créé par `python -m app.scripts.creer_admin`.

**CORS et proxy, déjà configurés** : le serveur Vite proxifie `/api` vers
`http://127.0.0.1:8001` (`frontend/vite.config.js`, `PROXY_TARGET` dans Docker). Le
frontend appelle donc `/api/...` sans hôte (`VITE_API_BASE_URL` vide). L'API autorise
aussi `http://localhost:5173` et `http://127.0.0.1:5173` (`CORS_ORIGINS` dans `.env`)
pour un appel direct.

## 7. Limites connues

- **Jeu synthétique** : la cible Kaggle est une formule linéaire exacte de six variables ;
  d'où un R² de validation presque égal à 1. Ce résultat ne se transposerait pas à de
  vraies données d'étudiants.
- **Modèle linéaire** : il récompense toujours « plus » ou « moins » sans limite (dormir
  12 h augmente le score). Les plages saines des recommandations corrigent cela côté
  conseils ; la simulation le signale par des avertissements.
- **Indicateurs du tableau de bord** : calculés sur les 12 800 lignes d'entraînement du
  jeu Kaggle préparé, pas sur les utilisateurs de la plateforme. Les afficher à part des
  statistiques personnelles (champ `source.type` de chaque réponse).
- **Estimations non causales** : score, contributions SHAP et gains décrivent le modèle, pas
  l'effet réel d'un changement d'habitude. Toujours afficher les avertissements fournis.
- **Pas de service d'email** : le lien de réinitialisation n'est écrit que dans les
  journaux, et seulement avec `ENVIRONMENT=development`. En production, brancher un
  envoi d'email dans `_transmettre` (`backend/app/services/reinitialisation.py`).
- **Recalcul synchrone** : `POST /api/admin/dataset/{id}/recalcul` prend quelques secondes
  (pipeline complet) ; un seul recalcul à la fois (409 sinon).
- **Incohérence connue du jeu** : 1 859 lignes d'entraînement dépassent 24 h
  (étude + sommeil + téléphone) ; elles sont gardées, la saisie ne contrôle pas ce total.

## 8. Checklist de relais

- [x] **Code sur `main` avec tests au vert** : 306 tests passés
  (`cd backend && python -m pytest`), `python -m alembic check` sans écart. Le commit et
  le push sur `main` sont faits par la Personne 1 avant la remise (aucune commande git
  n'a été lancée pendant le développement assisté).
- [x] **Notebook d'analyse et pipeline** : `notebooks/01_analyse_exploratoire.ipynb`,
  `src/data_processing/pipeline.py` (`python -m src.data_processing.pipeline`), décisions
  documentées dans `data/README.md` ; tests `backend/tests/test_pipeline.py` et
  `test_indicators.py`.
- [x] **Meilleur modèle dans `models/` avec ses métriques** : `models/modele_final.joblib` et
  `models/modele_final.json` (validation : MAE 0,0025, MSE 0,0000082, RMSE 0,0029,
  R² 0,99999997), comparaison dans `models/comparaison_modeles.json` et
  `models/optimisation_hyperparametres.json`, notebook `notebooks/02_modelisation.ipynb` ;
  tests `test_model_store.py`, `test_training.py`, `test_selection.py`, `test_tuning.py`.
  Les fichiers de `models/` ne sont pas versionnés : les régénérer avec l'étape 4.
- [x] **Endpoints de prédiction, d'explication SHAP, de recommandations et d'historique** :
  `POST /api/predictions` (score + SHAP + recommandations), `GET /api/predictions/schema`,
  `GET /api/dashboard/shap-global`, `GET /api/predictions/{id}/recommendations`,
  `POST /api/recommendations/simulation`, `GET /api/predictions/me`,
  `GET` et `DELETE /api/predictions/{id}` ; documentés dans `docs/API.md` ; tests
  `test_predictions.py`, `test_recommandations_api.py`, `test_historique.py`,
  `test_dashboard.py` et le parcours complet `test_parcours_complet.py`.
- [x] **Note de passation** : ce document (`docs/PASSATION.md`), avec `docs/API.md`, le
  README (section Backend) et `docs/SYNTHESE_PARTIE1.md`.
- [x] **Réinitialisation du mot de passe (3.1)** : `POST /api/auth/password-reset/request`
  et `/confirm`, `POST /api/admin/users/{id}/password-reset` ; jeton haché, 30 min, usage
  unique, lien journalisé en développement seulement ; migration `0003` ; tests
  `test_reinitialisation.py`.
- [x] **Mise à jour des données (3.2)** : `POST /api/admin/dataset` (validation et rapport
  d'erreurs), `GET /api/admin/dataset[/{id}]`, `POST /api/admin/dataset/{id}/recalcul`,
  `DELETE /api/admin/dataset/actif` ; stockage dans `data/imports/<n°>/`, trace en base
  (migration `0004`) ; réentraînement manuel documenté ci-dessus (section 3) ; tests
  `test_jeux_donnees.py`.
- [x] **Profils à faible productivité (1.3)** : `GET /api/admin/profils-faibles` (dernière
  prédiction de niveau faible et facteurs SHAP négatifs) ; tests `test_plateforme.py`.
- [x] **Statistiques globales de la plateforme (3.1)** : `GET /api/admin/statistiques`
  (comptes, prédictions, niveaux, activité), séparées des indicateurs Kaggle ; tests
  `test_plateforme.py`.
- [ ] **Écrans correspondants** (partie 2) : mot de passe oublié, administration des
  données, profils faibles et statistiques.
