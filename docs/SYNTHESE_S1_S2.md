# Synthèse des semaines 1 et 2 : données, modèle et explicabilité

Résumé destiné au rapport et à la soutenance. Toutes les valeurs proviennent des fichiers
produits par les commandes du README (« Tout reproduire ») et des notebooks 01 à 03.

## 1. Données

- **Source** : compétition Kaggle *Student Productivity Prediction Challenge*. `train.csv`
  (16 000 lignes, 19 colonnes, avec la cible `productivity_score`), `test.csv` (4 000 lignes,
  sans cible) et `sample_submission.csv`. Fichiers déposés à la main dans `data/raw/`, jamais
  modifiés.
- **Qualité** : aucune valeur manquante, aucun doublon, aucune valeur impossible. Les 15 valeurs
  aberrantes de la cible (au sens de l'IQR) sont gardées. Les règles de nettoyage restent actives
  pour un jeu remplacé par l'administrateur.
- **Séparation** : 80 % entraînement (12 800 lignes) / 20 % validation (3 200 lignes),
  `random_state` = 42. Imputation, encodage et normalisation sont appris sur l'entraînement seul.
- **Jeu synthétique** (notebook 01, section 2.9) : les variables sont presque uniformes et
  indépendantes (|r| ≤ 0,02). La cible est une formule exacte, sans bruit :
  `minmax(8 × étude + 0,6 × concentration + 5 × sommeil − 3 × téléphone − 2 × stress + 0,3 × présence) × 100`,
  arrondie au centième.

## 2. Décisions de préparation et de sélection

| Décision | Justification |
| --- | --- |
| `id` et `student_id` retirés | Identifiants (`student_id` = `id` + 1) |
| `final_grade` retirée | r = 0,000 avec la cible, et note inconnue au moment de prédire |
| 1 859 lignes de plus de 24 h (étude + sommeil + téléphone) gardées | Incohérence du jeu synthétique, signalée et non corrigée |
| 6 variables retenues sur 15 | Retenues par les 6 méthodes de sélection sur 6 (corrélation, information mutuelle, Lasso, permutation linéaire et XGBoost, RFECV), calculées sur l'entraînement seul ; les 9 autres n'obtiennent aucun vote |

Variables retenues : `study_hours_per_day`, `focus_score`, `sleep_hours`, `phone_usage_hours`,
`stress_level`, `attendance_percentage`. La sélection est confirmée : aucun modèle ne se dégrade
en validation croisée, et les trois modèles à arbres s'améliorent (XGBoost : RMSE 0,97 → 0,84).

## 3. Modèles comparés

Quatre modèles imposés, validation croisée à 5 plis sur l'entraînement, puis une seule mesure
sur la validation. Valeurs **après optimisation des hyperparamètres**, sur les six variables
retenues (`models/optimisation_hyperparametres.json`) :

| Modèle | Meilleur réglage | RMSE CV (± écart-type) | MAE val. | MSE val. | RMSE val. | R² val. |
| --- | --- | --- | --- | --- | --- | --- |
| Régression linéaire | `LinearRegression`, avec constante | 0,0029 (± 0,00002) | 0,0025 | 0,0000082 | 0,0029 | 0,99999997 |
| XGBoost | 1 500 arbres, profondeur 3, pas 0,2 | 0,645 (± 0,015) | 0,491 | 0,387 | 0,622 | 0,9985 |
| Forêt aléatoire | 300 arbres, profondeur 20 | 2,309 (± 0,031) | 1,773 | 5,054 | 2,248 | 0,9808 |
| Arbre de décision | profondeur 15, 5 lignes par feuille | 4,625 (± 0,048) | 3,739 | 21,43 | 4,629 | 0,9185 |

Scores en points de productivité (échelle 0-100). Avant optimisation, avec toutes les colonnes,
le classement était déjà le même (RMSE CV : 0,0029 ; 0,97 ; 2,87 ; 4,97).

## 4. Modèle choisi et pourquoi

**Régression linéaire** (`LinearRegression`, `fit_intercept=True`) sur les six variables,
sauvegardée avec son préprocesseur dans un seul `Pipeline` (`models/modele_final.joblib`).

- **Règle de choix**, fixée avant de voir les résultats : plus faible RMSE de validation croisée ;
  à moins d'un écart-type près, le modèle le plus simple. Le jeu de validation n'intervient pas.
- **Résultat** : la régression linéaire est meilleure que XGBoost d'un facteur 200 environ en
  RMSE, sans quasi-égalité possible. Elle est aussi la plus simple, la plus rapide et la plus
  lisible : ses coefficients sont en points de score par unité (+4,32 par heure d'étude,
  +2,70 par heure de sommeil, −1,62 par heure de téléphone…).
- **Cohérence** : c'est attendu, puisque la cible est une formule linéaire exacte. L'erreur
  restante (0,003 point) correspond à l'arrondi au centième.
- **Prédiction** : `predire_un_etudiant` valide la saisie (champs, types, bornes) et renvoie un
  score borné à [0 ; 100]. Le rechargement contrôle la version de scikit-learn et l'empreinte
  SHA-256 du fichier.

## 5. Importance SHAP

`shap.LinearExplainer` sur les 12 800 lignes d'entraînement. Pour ce modèle, la contribution
d'une variable vaut exactement `coefficient × (valeur − moyenne)`, ce que le code et les tests
vérifient. La valeur de base (score moyen prédit) vaut 50,34 points.

| Rang | Variable | Moyenne des \|SHAP\| (points) | Part | Effet d'une hausse |
| --- | --- | --- | --- | --- |
| 1 | Heures d'étude par jour | 10,33 | 34,0 % | augmente le score |
| 2 | Score de concentration | 5,65 | 18,6 % | augmente |
| 3 | Heures de sommeil | 4,72 | 15,5 % | augmente |
| 4 | Temps d'utilisation du téléphone | 4,56 | 15,0 % | diminue |
| 5 | Niveau de stress | 2,67 | 8,8 % | diminue |
| 6 | Taux de présence | 2,45 | 8,1 % | augmente |

L'explication individuelle (`expliquer_un_etudiant`) renvoie, pour chaque variable, la valeur
saisie, la contribution en points et une phrase en français, triées par contribution absolue,
et signale quand le score a été borné à [0 ; 100]. Exemple tiré de la validation : pour un étudiant
à 75,98, 9,5 h d'étude apportent +18,2 points, malgré −7,0 points dus à 3,9 h de sommeil.

## 6. Limites du jeu synthétique

- **Performance non transposable** : R² ≈ 1 vient d'une cible calculée sans bruit. Sur des données
  réelles, il faut s'attendre à une erreur bien plus grande. Les prédictions doivent rester
  présentées comme des estimations.
- **Pas de causalité** : la corrélation, les coefficients et SHAP retrouvent la formule qui a servi
  à construire le jeu. Ils ne prouvent pas qu'un vrai étudiant gagnerait 4,3 points en étudiant
  une heure de plus.
- **Ni seuil ni interaction** : selon le modèle, chaque heure d'étude rapporte autant, et le
  sommeil n'a pas d'optimum. C'est peu plausible dans la réalité.
- **Incohérences conservées** : 1 859 journées de plus de 24 h. La somme des heures n'est pas
  contrôlée à la saisie, et au-delà des plages observées (par exemple plus de 10 h de sommeil),
  le modèle extrapole.
- **Pas de suivi longitudinal** : le jeu décrit des étudiants fictifs à un instant donné, pas
  l'évolution des utilisateurs de la plateforme.

## Reproduire

```bash
python -m src.data_processing.pipeline
python -m src.machine_learning.training
python -m src.machine_learning.selection
python -m src.machine_learning.tuning
python -m src.machine_learning.model_store
python -m src.explainability.shap_explainer
```

Puis les notebooks `01_analyse_exploratoire`, `02_modelisation` et `03_explicabilite`.
Tests : `cd backend && python -m pytest`.
