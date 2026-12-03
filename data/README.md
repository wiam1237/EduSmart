# Données

Ce dossier sépare le jeu utilisé pour entraîner et évaluer les modèles
des résultats calculés ensuite.

## `raw/`

Fichiers à déposer manuellement, sans téléchargement automatique. Ils
proviennent de la compétition Kaggle
[Student Productivity Prediction Challenge](https://www.kaggle.com/competitions/student-performance-prediction-machine-learning-challenge) :
rejoindre la compétition et accepter ses règles, puis télécharger les
trois fichiers (onglet *Data*, *Download All*).

- `train.csv` (16 000 lignes, avec la cible `productivity_score`)
- `test.csv` (4 000 lignes, sans la cible)
- `sample_submission.csv` (4 000 lignes, mêmes `id` que `test.csv`)

Ils servent à l'exploration, à l'entraînement et à l'évaluation.
Ils ne constituent pas un suivi longitudinal des utilisateurs de la plateforme.
Le pipeline les lit sans jamais les modifier.

## Relancer le pipeline

Depuis la racine du dépôt, environnement virtuel activé :

```bash
python -m src.data_processing.pipeline
```

Options : `--sans-normalisation` (garde les unités d'origine),
`--taille-validation` (0,2 par défaut), `--random-state` (42 par défaut).
Avec les mêmes options, le pipeline produit les mêmes fichiers.

## `processed/`

Fichiers écrits par le pipeline (`src/data_processing/pipeline.py`) :

| Fichier | Lignes | Contenu |
| --- | --- | --- |
| `X_train.csv` | 12 800 | Variables explicatives de la partie entraînement (80 % de `train.csv`), imputées, encodées et normalisées |
| `y_train.csv` | 12 800 | Cible `productivity_score` correspondante |
| `X_validation.csv` | 3 200 | Variables explicatives de la partie validation (20 % de `train.csv`) |
| `y_validation.csv` | 3 200 | Cible correspondante |
| `X_test.csv` | 4 000 | Variables explicatives de `test.csv`, transformées de la même façon |
| `test_ids.csv` | 4 000 | `id` de `test.csv`, dans l'ordre de `sample_submission.csv` |
| `rapport_preparation.json` | — | Paramètres, puis pour chaque étape : description, lignes modifiées, lignes écartées et détails |

Le préprocesseur (imputation, encodage, normalisation) est ajusté sur la
partie entraînement seule, puis appliqué tel quel à la validation et à `test`.

## Fichiers produits dans `models/`

| Fichier | Produit par | Contenu |
| --- | --- | --- |
| `preprocesseur.joblib` | `python -m src.data_processing.pipeline` | `ColumnTransformer` ajusté sur l'entraînement |
| `comparaison_modeles.json` | `python -m src.machine_learning.training` | Métriques des quatre modèles de base et classement |
| `selection_variables.json` | `python -m src.machine_learning.selection` | Vote des six méthodes, variables retenues et écartées, comparaison avant / après |
| `optimisation_hyperparametres.json` | `python -m src.machine_learning.tuning` | Grilles testées, meilleurs réglages, modèle choisi |
| `modele_final.joblib` | `python -m src.machine_learning.model_store` | Pipeline final (préprocesseur + régression linéaire) |
| `modele_final.json` | idem | Métadonnées : variables attendues et bornes, coefficients, métriques de validation, versions, exemple de contrôle |
| `shap_reference.json` | `python -m src.explainability.shap_explainer` | Valeur de base, moyennes de référence et coefficients pour expliquer une prédiction sans relire les CSV ; empreinte du modèle expliqué |
| `shap_importance_globale.json` | idem | Importance globale : moyenne des \|SHAP\| de chaque variable sur la validation |

## Décisions de préparation

- **Colonnes retirées des variables explicatives** :
  - `id` : identifiant technique, conservé à part dans `test_ids.csv` ;
  - `student_id` : identifiant redondant, toujours égal à `id` + 1 ;
  - `final_grade` : corrélation nulle avec la cible (r = 0,000), et une note
    finale n'est pas connue au moment de prédire. La garder obligerait le
    formulaire à demander une information indisponible.
- **Aucune ligne supprimée** sur le jeu actuel : ni valeur manquante, ni
  doublon, ni valeur impossible. Les 15 valeurs aberrantes de la cible au
  sens de l'IQR sont gardées. Les règles restent actives pour un jeu remplacé
  par l'administrateur : valeur impossible d'une variable remplacée puis
  imputée, ligne retirée seulement si la cible manque ou est impossible.
  Les lignes de `test` ne sont jamais retirées.
- **Limite connue, non corrigée** : sur 1 859 lignes de `train.csv`,
  `study_hours_per_day + sleep_hours + phone_usage_hours` dépasse 24 h.
  C'est une incohérence du jeu synthétique ; ces lignes sont gardées et
  la limite est signalée dans `rapport_preparation.json`.
- `gender` est encodé en one-hot ; une modalité inconnue donne une ligne de zéros.

Les fichiers de `processed/` et de `models/` ne sont pas versionnés.
Les prédictions saisies par les étudiants seront stockées dans PostgreSQL,
pas dans ces CSV.
