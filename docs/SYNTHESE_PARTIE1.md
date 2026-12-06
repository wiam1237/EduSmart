# Synthèse de la partie 1 (S1 à S5) : données, modèle, explicabilité, recommandations et API

Résumé d'une page pour le rapport et la soutenance. Le détail des semaines 1 et 2 est
dans [SYNTHESE_S1_S2.md](SYNTHESE_S1_S2.md), la reprise du projet dans
[PASSATION.md](PASSATION.md), les routes dans [API.md](API.md).

## Objectif

Prédire un score de productivité étudiante (0 à 100) à partir d'habitudes déclarées,
l'expliquer et proposer des conseils personnalisés, le tout servi par une API sécurisée
que le frontend (partie 2) consomme.

## Ce qui a été fait, semaine par semaine

| Semaine | Réalisation | Résultat clé |
| --- | --- | --- |
| S1 | Données Kaggle (16 000 lignes), contrôle qualité, pipeline reproductible, analyse exploratoire, 7 indicateurs | Aucune valeur manquante ni doublon ; séparation 80/20 (12 800 / 3 200) ; cible = formule linéaire exacte de 6 variables |
| S2 | 4 modèles imposés, sélection des variables (6 méthodes), optimisation, modèle final, SHAP | Régression linéaire, RMSE de validation 0,003 point, R² ≈ 1 ; heures d'étude = 34 % de l'importance SHAP |
| S3 | Base PostgreSQL (migrations Alembic), comptes, JWT, deux rôles, administration | Mots de passe argon2, jamais renvoyés ; dernier administrateur protégé |
| S4 | API métier : modèle chargé au démarrage, prédiction expliquée et enregistrée, historique, tableau de bord | Routes de prédiction, d'historique et de tableau de bord ; indicateurs Kaggle et statistiques personnelles séparés ; image Docker sans shap ni xgboost |
| S5 | Moteur de recommandations, simulation « et si… », tests de bout en bout, passation | Au plus 3 conseils par règle, gains exacts, plages saines ; parcours complet testé |
| S5 (fin) | Exigences backend restantes du cahier des charges | Mot de passe oublié et réinitialisation forcée ; import d'un train.csv validé et tracé ; profils à faible productivité ; statistiques de la plateforme |

## Choix principaux et justification

- **Régression linéaire** plutôt que XGBoost : règle fixée avant les résultats (plus faible
  RMSE en validation croisée, puis le plus simple). Elle est 200 fois plus précise que
  XGBoost sur ce jeu, et ses coefficients se lisent en points par unité.
- **SHAP exact** : pour ce modèle, contribution = coefficient × (valeur − moyenne). L'API
  l'applique sans la bibliothèque `shap` ; l'additivité est vérifiée à chaque prédiction.
- **Recommandations par règles** : chaque conseil cite sa règle et son facteur. Son gain
  est calculé exactement par le modèle (coefficient × écart), et sa cible reste dans une
  plage saine : sommeil 7 à 9 h (jamais plus), étude plafonnée à 6 h, total des heures
  ≤ 24 h. Les seuils sont des constantes justifiées dans le code.
- **Séparation des sources** : le jeu Kaggle sert à entraîner et à décrire ; les saisies des
  utilisateurs sont stockées à part, et chaque réponse du tableau de bord dit sa source.
- **Sécurité** : jetons JWT, rôles vérifiés côté serveur, aucune valeur refusée renvoyée
  dans les erreurs, clé d'exemple refusée hors développement. Lien de réinitialisation
  à usage unique, valable 30 minutes, stocké haché ; une réinitialisation ferme les
  sessions ouvertes.
- **Données de référence intouchables** : un train.csv importé par l'administrateur est
  vérifié (colonnes, types, bornes), puis stocké à part dans `data/imports/<n°>/`.
  `data/raw/` ne change jamais, et chaque import est tracé. Le modèle n'est réentraîné
  qu'à la main, après relecture des métriques.
- **Deux types de statistiques** : celles de la plateforme (comptes, prédictions,
  profils faibles) sont calculées en base et marquées `plateforme`. Elles ne sont jamais
  mélangées aux indicateurs du jeu Kaggle.

## Exemple de bout en bout

Étudiant exemple : 4 h d'étude, concentration 70, sommeil 7,5 h, téléphone 3 h, stress 4,
présence 85 %.

- **Score** : 58,51 (niveau moyen).
- **Effet le plus défavorable** : les heures d'étude, à −5,50 points par rapport à
  l'étudiant moyen.
- **Recommandations** (gains estimés par le modèle) :
  1. étude 4 → 5 h : +4,32 ;
  2. concentration 70 → 80 : +3,24 ;
  3. téléphone 3 → 2 h : +1,62.
- **Score simulé si tout est appliqué** : 67,68 (niveau élevé).

## Qualité et vérification

- 306 tests automatisés (`cd backend && python -m pytest`). Ils couvrent :
  - le pipeline, les modèles et SHAP ;
  - les recommandations (plages saines vérifiées sur 2 000 saisies aléatoires) ;
  - l'API, dont la réinitialisation du mot de passe, l'import de données et les
    statistiques de la plateforme ;
  - les migrations, sur SQLite et sur PostgreSQL ;
  - un parcours complet, de l'inscription à la suppression du compte.
- Parcours vérifié à la main sur le vrai PostgreSQL et dans le conteneur Docker.
- Reproductibilité : six commandes redonnent données, modèle et SHAP à l'identique
  (`random_state` = 42, versions épinglées).

## Limites à présenter

- **Jeu synthétique** : le R² ≈ 1 ne se transposerait pas à de vraies données.
- **Pas de causalité** : scores, contributions et gains décrivent le modèle, pas l'effet
  réel d'un changement d'habitude. Ils sont présentés comme des estimations.
- **Modèle linéaire, sans optimum** : dormir plus augmente toujours le score. Les règles de
  recommandation et les avertissements de la simulation corrigent ce biais côté conseils.
- **Indicateurs** : calculés sur les 12 800 lignes d'entraînement Kaggle, pas sur les
  utilisateurs de la plateforme.

## Relais

La partie 2 (S6 à S10) reprend sur cette base :
- frontend : connexion et profil, formulaire, score, SHAP, historique, tableau de bord,
  recommandations et curseurs de simulation ;
- assistant intelligent ancré sur les résultats stockés ;
- tests et déploiement.

Toutes les routes nécessaires existent déjà (voir [PASSATION.md](PASSATION.md)).
