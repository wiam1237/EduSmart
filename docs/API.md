# API EduSmart — référence pour le frontend

Ce document décrit chaque route de l'API : méthode, rôle requis, requête et
réponse. Les exemples sont des réponses réelles de l'API, raccourcies là où
c'est indiqué par `…`. La documentation interactive reste disponible sur
http://127.0.0.1:8001/docs une fois l'API lancée (voir le README, section Backend).

## Conventions

- **Adresse** : toutes les routes commencent par `/api`. En développement, le
  serveur Vite proxifie `/api` vers l'API : le frontend appelle `/api/...`
  sans écrire d'hôte (`VITE_API_BASE_URL` vide).
- **Corps** : JSON (`Content-Type: application/json`), sauf la connexion, qui
  est un formulaire (`application/x-www-form-urlencoded`).
- **Authentification** : `Authorization: Bearer <access_token>`. Le jeton
  s'obtient par `POST /api/auth/login` et dure `expires_in` secondes (une heure
  par défaut). Il n'y a pas de jeton de rafraîchissement : à l'expiration (401),
  renvoyer l'utilisateur vers la connexion.
- **Rôles** : `etudiant` ou `administrateur`. Dans ce document, « connecté »
  signifie : étudiant ou administrateur, avec un compte actif.
- **Dates** : ISO 8601 en UTC, par exemple `"2026-12-03T20:38:37.573869Z"`.
- **Pagination** : paramètres `page` (à partir de 1) et `taille` (1 à 100,
  20 par défaut). Réponse : `{"elements": [...], "total", "page", "taille", "pages"}`.

### Erreurs

| Code | Quand | Corps |
| --- | --- | --- |
| 401 | Jeton absent, invalide, expiré, compte supprimé, ou mot de passe réinitialisé depuis la connexion | `{"detail": "Authentification requise : jeton absent, invalide ou expiré."}` |
| 403 | Compte désactivé, ou étudiant sur une route administrateur | `{"detail": "Ce compte est désactivé. Contacter un administrateur."}` ou `{"detail": "Accès réservé aux administrateurs."}` |
| 404 | Ressource inconnue, ou prédiction d'un autre compte | `{"detail": "Prédiction introuvable."}` |
| 409 | Email déjà utilisé, dernier administrateur protégé, recommandations d'une prédiction faite avec un autre modèle, recalcul d'import impossible | `{"detail": "Un compte existe déjà avec cet email."}` |
| 422 | Données refusées : un élément par champ | voir ci-dessous |
| 503 | Modèle ou jeu préparé absent côté serveur | `{"detail": "Aucun modèle entraîné : le dossier … est vide ou absent. Lancer : …"}` |

Une erreur 422 contient la liste des champs refusés. `loc[1]` est le nom du
champ : il sert à placer le message sous le bon champ du formulaire. La valeur
envoyée n'est jamais renvoyée.

```json
{
  "detail": [
    {"loc": ["body", "focus_score"], "msg": "150 hors des bornes [0 ; 100]", "type": "saisie_invalide"},
    {"loc": ["body", "sleep_hours"], "msg": "valeur numérique attendue, reçu str", "type": "saisie_invalide"}
  ]
}
```

## Résumé des routes

| Méthode et route | Rôle requis |
| --- | --- |
| `GET /api/health` | aucun |
| `POST /api/auth/register` | aucun |
| `POST /api/auth/login` | aucun |
| `GET /api/auth/me` | connecté |
| `POST /api/auth/password-reset/request` | aucun |
| `POST /api/auth/password-reset/confirm` | aucun (jeton du lien) |
| `GET /api/users/me` | connecté |
| `PATCH /api/users/me` | connecté |
| `POST /api/users/me/password` | connecté |
| `DELETE /api/users/me` | connecté |
| `GET /api/predictions/schema` | connecté |
| `POST /api/predictions` | connecté |
| `GET /api/predictions/me` | connecté |
| `GET /api/predictions/{id}` | connecté, propriétaire de la prédiction |
| `DELETE /api/predictions/{id}` | connecté, propriétaire de la prédiction |
| `GET /api/predictions/{id}/recommendations` | connecté, propriétaire de la prédiction |
| `POST /api/recommendations/simulation` | connecté |
| `GET /api/dashboard/indicators` | connecté |
| `GET /api/dashboard/shap-global` | connecté |
| `GET /api/dashboard/me` | connecté |
| `POST /api/assistant/questions` | connecté |
| `GET /api/admin/users` | administrateur |
| `GET /api/admin/users/{id}` | administrateur |
| `PATCH /api/admin/users/{id}` | administrateur |
| `DELETE /api/admin/users/{id}` | administrateur |
| `POST /api/admin/users/{id}/password-reset` | administrateur |
| `GET /api/admin/predictions` | administrateur |
| `POST /api/admin/dataset` | administrateur |
| `GET /api/admin/dataset` | administrateur |
| `GET /api/admin/dataset/{id}` | administrateur |
| `POST /api/admin/dataset/{id}/recalcul` | administrateur |
| `DELETE /api/admin/dataset/actif` | administrateur |
| `GET /api/admin/profils-faibles` | administrateur |
| `GET /api/admin/statistiques` | administrateur |

---

## Santé

### `GET /api/health` — aucun rôle

État de l'API, de PostgreSQL et du modèle. Si `modele` vaut `"down"`, les
routes de prédiction et de tableau de bord répondent 503.

```json
{"status": "ok", "service": "pfa-student-productivity-api", "database": "up", "modele": "up"}
```

## Authentification

### `POST /api/auth/register` — aucun rôle

Crée toujours un compte **étudiant**. Mot de passe : au moins 8 caractères.

Requête :

```json
{"email": "etudiant@exemple.fr", "mot_de_passe": "motdepasse-1", "nom_complet": "Étudiant Exemple"}
```

Réponse 201 :

```json
{
  "id": 2,
  "email": "etudiant@exemple.fr",
  "nom_complet": "Étudiant Exemple",
  "role": "etudiant",
  "actif": true,
  "cree_le": "2026-12-03T20:38:37.234063Z",
  "mis_a_jour_le": "2026-12-03T20:38:37.234081Z"
}
```

Erreurs : 409 si l'email existe déjà, 422 si un champ est refusé.

### `POST /api/auth/login` — aucun rôle

Formulaire OAuth2 : le champ s'appelle `username` mais contient l'email.

```js
const corps = new URLSearchParams({ username: email, password: motDePasse });
const reponse = await fetch("/api/auth/login", { method: "POST", body: corps });
```

Réponse 200 :

```json
{"access_token": "eyJhbGciOiJIUzI1NiIs…", "token_type": "bearer", "expires_in": 3600}
```

Erreurs : 401 `{"detail": "Email ou mot de passe incorrect."}` ; 403 si le compte est désactivé.

### `GET /api/auth/me` — connecté

Compte connecté, même forme que la réponse de `register`. Sert à connaître
le rôle après la connexion, pour afficher ou non les écrans administrateur.

### Mot de passe oublié

Aucun service d'email. Avec `ENVIRONMENT=development`, le lien est écrit dans les
journaux de l'API (niveau WARNING, logger `pfa.reinitialisation`) ; dans tout autre
environnement, il n'est écrit nulle part. Le lien a la forme
`{FRONTEND_URL}/reinitialiser-mot-de-passe?jeton=<jeton>` : la page du frontend lit
`jeton` dans l'adresse et appelle `confirm`.

Le jeton : 256 bits aléatoires, stocké haché (SHA-256), valable 30 minutes
(`PASSWORD_RESET_EXPIRE_MINUTES`), à usage unique. Une nouvelle demande invalide le
lien précédent. Après la confirmation, toutes les sessions ouvertes du compte
reçoivent 401 (le jeton de connexion porte la version du mot de passe, `mdp`).

#### `POST /api/auth/password-reset/request` — aucun rôle

Requête : `{"email": "alice@exemple.fr"}`. Réponse **202**, identique que le compte
existe ou non (aucune information divulguée) :

```json
{"message": "Si un compte actif correspond à cet email, un lien de réinitialisation vient d'être envoyé. Il est valable 30 minutes et ne sert qu'une fois."}
```

#### `POST /api/auth/password-reset/confirm` — aucun rôle

Requête : `{"jeton": "<jeton du lien>", "nouveau_mot_de_passe": "…"}`.
Réponse 200 `{"message": "Mot de passe modifié. Vous pouvez vous connecter avec le nouveau mot de passe."}`.
Erreurs : 400 `{"detail": "Lien de réinitialisation invalide, expiré ou déjà utilisé. Faire une nouvelle demande."}` ;
422 si le nouveau mot de passe est trop court (le jeton n'est alors pas consommé).

## Profil

### `GET /api/users/me` — connecté

Même réponse que `GET /api/auth/me`.

### `PATCH /api/users/me` — connecté

Requête : `{"nom_complet": "Nouveau Nom"}` (aucun autre champ accepté, 422 sinon).
Réponse 200 : le compte mis à jour.

### `POST /api/users/me/password` — connecté

Requête : `{"ancien_mot_de_passe": "…", "nouveau_mot_de_passe": "…"}`.
Réponse 204 sans corps. 400 `{"detail": "L'ancien mot de passe est incorrect."}`.

### `DELETE /api/users/me` — connecté

Supprime le compte et toutes ses prédictions. Réponse 204. 409 si c'est le
dernier administrateur actif.

## Prédictions

### `GET /api/predictions/schema` — connecté

Décrit le formulaire. Les champs sont dans l'ordre attendu par le modèle, et
les bornes viennent du modèle sauvegardé. Le frontend construit le formulaire
à partir de cette réponse au lieu d'écrire les bornes en dur.
`valeur_par_defaut` (médiane de l'entraînement) peut servir à pré-remplir.

```json
{
  "champs": [
    {
      "nom": "study_hours_per_day",
      "libelle": "Heures d'étude par jour",
      "unite": "h",
      "type": "number",
      "minimum": 0.0,
      "maximum": 24.0,
      "minimum_observe": 0.5,
      "maximum_observe": 10.0,
      "valeur_par_defaut": 5.29
    },
    {"nom": "focus_score", "libelle": "Score de concentration", "unite": "/100", "type": "number", "minimum": 0.0, "maximum": 100.0, "minimum_observe": 30.0, "maximum_observe": 99.0, "valeur_par_defaut": 65.0},
    {"nom": "sleep_hours", "libelle": "Heures de sommeil", "unite": "h", "type": "number", "minimum": 0.0, "maximum": 24.0, "minimum_observe": 3.0, "maximum_observe": 10.0, "valeur_par_defaut": 6.54},
    {"nom": "phone_usage_hours", "libelle": "Temps d'utilisation du téléphone", "unite": "h", "type": "number", "minimum": 0.0, "maximum": 24.0, "minimum_observe": 0.5, "maximum_observe": 12.0, "valeur_par_defaut": 6.21},
    {"nom": "stress_level", "libelle": "Niveau de stress", "unite": "/10", "type": "number", "minimum": 1.0, "maximum": 10.0, "minimum_observe": 1.0, "maximum_observe": 10.0, "valeur_par_defaut": 5.0},
    {"nom": "attendance_percentage", "libelle": "Taux de présence", "unite": "%", "type": "number", "minimum": 0.0, "maximum": 100.0, "minimum_observe": 40.0, "maximum_observe": 99.99, "valeur_par_defaut": 69.765}
  ],
  "score": {"minimum": 0.0, "maximum": 100.0, "decimales": 2},
  "niveaux": {"faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0},
  "avertissement": "Ce score est une estimation produite par un modèle entraîné sur un jeu de données Kaggle synthétique. Ce n'est ni une note, ni une évaluation, ni un diagnostic : il sert à repérer les habitudes qui pèsent le plus dans le calcul.",
  "version_modele": "eeeb1939c01b576025f7b9178355bc15283d13009234ac38ec33cdbd6e9512a6"
}
```

Les bornes sont incluses. Entre `minimum` et `minimum_observe` (ou entre
`maximum_observe` et `maximum`), la valeur est acceptée mais sort de ce que le
modèle a vu : le frontend peut le signaler sans bloquer.

### `POST /api/predictions` — connecté

Prédit le score, l'explique et enregistre la prédiction dans l'historique de
l'utilisateur. Les six champs sont obligatoires ; les nombres entiers sont acceptés.

Requête :

```json
{
  "study_hours_per_day": 5.5,
  "focus_score": 70,
  "sleep_hours": 7,
  "phone_usage_hours": 4,
  "stress_level": 5,
  "attendance_percentage": 85
}
```

Réponse 201 :

```json
{
  "id": 1,
  "cree_le": "2026-12-03T20:38:37.573869Z",
  "saisie": {"study_hours_per_day": 5.5, "focus_score": 70.0, "sleep_hours": 7.0, "phone_usage_hours": 4.0, "stress_level": 5.0, "attendance_percentage": 85.0},
  "score": 60.93,
  "score_borne": false,
  "niveau": {"code": "eleve", "libelle": "Élevé", "seuils": {"faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0}},
  "version_modele": "eeeb1939c01b576025f7b9178355bc15283d13009234ac38ec33cdbd6e9512a6",
  "score_brut": 60.93495160367275,
  "explication": {
    "valeur_de_base": 50.336209374999996,
    "somme_contributions": 10.598742228672775,
    "unite": "points de score de productivité",
    "contributions": [
      {
        "variable": "phone_usage_hours",
        "libelle": "Temps d'utilisation du téléphone",
        "unite": "h",
        "valeur_saisie": 4.0,
        "moyenne_reference": 6.2448875,
        "contribution": 3.633643516188213,
        "sens": "augmente",
        "explication": "Temps d'utilisation du téléphone : 4 h, en dessous de la moyenne (6,24 h) ; augmente le score de 3,63 points par rapport à l'étudiant moyen."
      },
      {
        "variable": "attendance_percentage",
        "libelle": "Taux de présence",
        "unite": "%",
        "valeur_saisie": 85.0,
        "moyenne_reference": 69.78253437500001,
        "contribution": 2.4631244670655623,
        "sens": "augmente",
        "explication": "Taux de présence : 85 %, au-dessus de la moyenne (69,78 %) ; augmente le score de 2,46 points par rapport à l'étudiant moyen."
      }
    ],
    "bornage": {"applique": false, "message": null},
    "avertissement": "Ces contributions décrivent le comportement du modèle, qui reproduit la formule du jeu de données synthétique. Elles ne mesurent pas l'effet réel (causal) d'un changement d'habitude chez un étudiant."
  },
  "recommandations": {
    "recommandations": [
      {"regle": "CONCENTRATION_SESSIONS", "variable": "focus_score", "valeur_actuelle": 70.0, "valeur_cible": 80.0, "gain_estime": 3.2372814523720903, "priorite": "haute", "…": "…"},
      {"regle": "TELEPHONE_REDUIT", "variable": "phone_usage_hours", "valeur_actuelle": 4.0, "valeur_cible": 2.0, "gain_estime": 3.2372611243888283, "priorite": "haute", "…": "…"},
      {"regle": "SOMMEIL_PLAGE_SAINE", "variable": "sleep_hours", "valeur_actuelle": 7.0, "valeur_cible": 8.0, "gain_estime": 2.697744256984965, "priorite": "moyenne", "…": "…"}
    ],
    "score_actuel": 60.93,
    "score_simule": 70.11,
    "gain_total_estime": 9.18,
    "…": "…"
  },
  "avertissement": "Ce score est une estimation produite par un modèle entraîné sur un jeu de données Kaggle synthétique. Ce n'est ni une note, ni une évaluation, ni un diagnostic : il sert à repérer les habitudes qui pèsent le plus dans le calcul."
}
```

L'exemple ne montre que 2 des 6 contributions et abrège les recommandations
(`"…"`) ; la réponse réelle contient tout. Le format complet des recommandations
est décrit avec `GET /api/predictions/{id}/recommendations`.

À afficher :

- `score` : le score à montrer, entre 0 et 100, arrondi au centième ;
- `niveau.libelle` : « Faible », « Moyen » ou « Élevé » ;
- `avertissement` : toujours visible près du score, qui reste une estimation ;
- `explication.contributions` : déjà triées, de la plus influente à la moins
  influente. `contribution` est en points de score : positive si elle augmente
  le score par rapport à l'étudiant moyen, négative sinon. `explication` est
  une phrase prête à afficher. `valeur_de_base` plus la somme des
  contributions redonne `score_brut` (graphique en cascade possible) ;
- `explication.bornage` : quand le modèle sort de l'échelle 0-100,
  `score_borne` vaut `true`, `score` est ramené à 0 ou 100, et `bornage.message`
  l'explique ;
- `recommandations` : au plus trois conseils, enregistrés avec la prédiction.
  Ce champ vaut `null` pour une prédiction enregistrée avant l'ajout des
  recommandations : utiliser alors `GET /api/predictions/{id}/recommendations`.

Une saisie refusée renvoie 422, avec un élément par champ en cause
(`loc = ["body", "<champ>"]`). Les messages possibles sont :

- `champ manquant` ;
- `champ inconnu (champs attendus : …)` ;
- `valeur numérique attendue, reçu str` ;
- `valeur finie attendue` ;
- `150 hors des bornes [0 ; 100]`.

Dans ce cas, rien n'est enregistré.

### `GET /api/predictions/me?page=1&taille=20` — connecté

Historique de l'utilisateur connecté, le plus récent d'abord. Chaque élément
reprend la prédiction **sans** l'explication détaillée (voir `GET /{id}`).

```json
{
  "elements": [
    {
      "id": 2,
      "cree_le": "2026-12-03T20:38:37.599568Z",
      "saisie": {"study_hours_per_day": 5.5, "focus_score": 70.0, "sleep_hours": 8.0, "phone_usage_hours": 4.0, "stress_level": 5.0, "attendance_percentage": 85.0},
      "score": 63.63,
      "score_borne": false,
      "niveau": {"code": "eleve", "libelle": "Élevé", "seuils": {"faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0}},
      "version_modele": "eeeb1939c01b576025f7b9178355bc15283d13009234ac38ec33cdbd6e9512a6"
    }
  ],
  "total": 2,
  "page": 1,
  "taille": 1,
  "pages": 2
}
```

### `GET /api/predictions/{id}` — connecté, propriétaire

La prédiction complète, avec la même forme que la réponse de `POST /api/predictions`.
L'API répond 404 si la prédiction n'existe pas ou appartient à un autre compte,
y compris pour un administrateur, qui passe par `/api/admin/predictions`.

### `DELETE /api/predictions/{id}` — connecté, propriétaire

Réponse 204 sans corps, ou 404 dans les mêmes cas que ci-dessus.

## Recommandations

Les recommandations viennent du moteur de règles `src/recommendations/engine.py`.
Un conseil n'est proposé que si le facteur peut encore progresser vers une plage
saine :

| Facteur | Objectif | Pas maximal proposé | Règle |
| --- | --- | --- | --- |
| Étude | jusqu'à 6 h | +1 h | `ETUDE_PROGRESSIVE` |
| Sommeil | 8 h, plage 7 à 9 h (jamais plus de 9 h) | +1 h | `SOMMEIL_PLAGE_SAINE` |
| Téléphone | 2 h | −2 h | `TELEPHONE_REDUIT` |
| Stress | 3/10 | −2 | `STRESS_APAISE` |
| Concentration | 80/100 | +10 | `CONCENTRATION_SESSIONS` |
| Présence | 90 % | +10 points | `PRESENCE_REGULIERE` |

Autres règles :

- étude + sommeil + téléphone ne dépasse jamais 24 h dans l'état recommandé ;
- au plus trois recommandations, triées par gain estimé décroissant ;
- un gain de moins de 0,25 point n'est pas proposé ;
- priorité `haute` à partir de 3 points de gain, `moyenne` à partir de 1, `basse` en dessous ;
- `gain_estime` vaut exactement coefficient du modèle × écart, puisque le modèle est linéaire.

### `GET /api/predictions/{id}/recommendations` — connecté, propriétaire

Recommandations d'une prédiction. Pour une prédiction enregistrée avant l'ajout
des recommandations (`recommandations` à `null`), elles sont recalculées à
partir de la saisie et de l'explication enregistrées, si la prédiction vient
du modèle actuel. Sinon, l'API répond 409. Elle répond 404 si la prédiction est
celle d'un autre compte.

Réponse 200 pour l'étudiant exemple (4 h d'étude, concentration 70,
sommeil 7,5 h, téléphone 3 h, stress 4, présence 85 %) :

```json
{
  "recommandations": [
    {
      "regle": "ETUDE_PROGRESSIVE",
      "variable": "study_hours_per_day",
      "libelle": "Heures d'étude par jour",
      "unite": "h",
      "valeur_actuelle": 4.0,
      "valeur_cible": 5.0,
      "ecart": 1.0,
      "contribution_shap_actuelle": -5.500348184273898,
      "raison": "facteur qui fait baisser votre score par rapport à l'étudiant moyen",
      "gain_estime": 4.316378931929734,
      "priorite": "haute",
      "titre": "Ajouter un peu de temps d'étude",
      "conseil": "Ajoutez environ 1 h d'étude par jour pour atteindre 5 h, par exemple en blocs de 25 à 50 minutes séparés de courtes pauses. Inutile d'aller au-delà de 6 h : la fatigue réduit l'efficacité.",
      "mention": "Gain estimé par le modèle : estimation statistique, pas une garantie."
    },
    {
      "regle": "CONCENTRATION_SESSIONS",
      "variable": "focus_score",
      "libelle": "Score de concentration",
      "unite": "/100",
      "valeur_actuelle": 70.0,
      "valeur_cible": 80.0,
      "ecart": 10.0,
      "contribution_shap_actuelle": 1.7726139252644908,
      "raison": "facteur favorable qui peut encore progresser dans la plage saine",
      "gain_estime": 3.2372814523720903,
      "priorite": "haute",
      "titre": "Travailler la concentration",
      "conseil": "Pour gagner en concentration (objectif 80/100), travaillez par sessions courtes sur un seul objectif à la fois, dans un endroit calme, sans notifications.",
      "mention": "Gain estimé par le modèle : estimation statistique, pas une garantie."
    },
    {
      "regle": "TELEPHONE_REDUIT",
      "variable": "phone_usage_hours",
      "libelle": "Temps d'utilisation du téléphone",
      "unite": "h",
      "valeur_actuelle": 3.0,
      "valeur_cible": 2.0,
      "ecart": -1.0,
      "contribution_shap_actuelle": 5.2522740783826265,
      "raison": "facteur favorable qui peut encore progresser dans la plage saine",
      "gain_estime": 1.6186305621944141,
      "priorite": "moyenne",
      "titre": "Réduire le temps passé sur le téléphone",
      "conseil": "Essayez de réduire le téléphone d'environ 1 h par jour (objectif 2 h) : notifications coupées ou téléphone dans une autre pièce pendant le travail, et des plages sans écran choisies à l'avance.",
      "mention": "Gain estimé par le modèle : estimation statistique, pas une garantie."
    }
  ],
  "score_actuel": 58.51,
  "score_simule": 67.68,
  "gain_total_estime": 9.17,
  "score_brut_actuel": 58.50696617110986,
  "score_brut_simule": 67.6792571176061,
  "heures_recommandees": 14.5,
  "message": "En appliquant ces 3 recommandations, le modèle estime votre score à 67,68 au lieu de 58,51.",
  "avertissement": "Ces recommandations viennent de règles simples et d'un modèle entraîné sur un jeu de données synthétique. Les gains sont des estimations statistiques, pas une garantie, et ne remplacent pas l'avis d'un professionnel de santé ou d'accompagnement."
}
```

À afficher :

- une carte par recommandation : `titre`, `conseil`, la valeur actuelle, la cible
  et le gain, avec la `mention` ;
- `score_simule`, le score estimé si tout est appliqué ;
- `avertissement`.

Quand tout est déjà dans les plages saines, `recommandations` est vide et
`message` commence par « Bravo : chacune de vos habitudes est déjà dans la plage
saine visée… ».

### `POST /api/recommendations/simulation` — connecté

Simulation « et si… », prévue pour des curseurs : nouveau score estimé et écart,
**sans rien enregistrer**. Le point de départ est soit une prédiction de
l'utilisateur (`prediction_id`), soit une saisie complète (`base`), jamais les
deux. `modifications` ne contient que les champs changés.

Requête :

```json
{"prediction_id": 53, "modifications": {"sleep_hours": 8, "phone_usage_hours": 2}}
```

ou :

```json
{"base": {"study_hours_per_day": 4, "focus_score": 70, "sleep_hours": 7.5, "phone_usage_hours": 3, "stress_level": 4, "attendance_percentage": 85}, "modifications": {"sleep_hours": 8}}
```

Réponse 200 :

```json
{
  "prediction_id": 53,
  "score_initial": 58.51,
  "score_simule": 61.47,
  "ecart": 2.96,
  "niveau_initial": {"code": "moyen", "libelle": "Moyen", "seuils": {"faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0}},
  "niveau_simule": {"code": "eleve", "libelle": "Élevé", "seuils": {"faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0}},
  "variations": [
    {"variable": "phone_usage_hours", "libelle": "Temps d'utilisation du téléphone", "unite": "h", "valeur_initiale": 3.0, "valeur_simulee": 2.0, "effet_estime": 1.6186305621944141},
    {"variable": "sleep_hours", "libelle": "Heures de sommeil", "unite": "h", "valeur_initiale": 7.5, "valeur_simulee": 8.0, "effet_estime": 1.3488721284924825}
  ],
  "avertissements": [],
  "mention": "Gain estimé par le modèle : estimation statistique, pas une garantie."
}
```

`avertissements` signale une valeur simulée hors plage saine, sans la refuser,
par exemple : « Au-delà de 9 h de sommeil, le modèle linéaire continue
d'augmenter le score, mais ce n'est pas un objectif recommandé. » Il signale
aussi plus de 6 h d'étude, moins de 7 h de sommeil, ou un total étude +
sommeil + téléphone au-delà de 24 h. Afficher ces messages près des curseurs.

Erreurs :

- 404 si `prediction_id` est la prédiction d'un autre compte ;
- 422 par champ, situé sous `modifications` ou `base` :
  `{"detail": [{"loc": ["body", "modifications", "sleep_hours"], "msg": "30 hors des bornes [0 ; 24]", "type": "saisie_invalide"}]}` ;
- 422 si `prediction_id` et `base` sont tous deux présents ou tous deux absents.

## Tableau de bord

Les deux premières routes décrivent le **jeu Kaggle** (données synthétiques
d'entraînement), la troisième l'**historique personnel**. Chaque réponse porte
un champ `source.type` (`"jeu_kaggle"` ou `"historique_personnel"`) et un
`avertissement`. Les afficher dans des blocs séparés, sans mélanger les chiffres.

Si un administrateur a importé puis recalculé un train.csv (voir *Mise à jour des
données*), `GET /api/dashboard/indicators` renvoie `source.type = "jeu_importe"`,
`source.import_id` et un avertissement adapté, jusqu'au retour au jeu de référence.

### `GET /api/dashboard/indicators` — connecté

Indicateurs calculés une fois au démarrage sur la partie entraînement du jeu
Kaggle préparé (12 800 lignes), en unités d'origine.

```json
{
  "source": {
    "type": "jeu_kaggle",
    "description": "Partie entraînement du jeu Kaggle préparé (data/processed), 80 % de train.csv.",
    "lignes": 12800,
    "unites": "d'origine (normalisation inversée)"
  },
  "avertissement": "Indicateurs du jeu Kaggle synthétique utilisé pour entraîner le modèle. Ils ne décrivent ni les utilisateurs de la plateforme ni leurs prédictions. Les facteurs associés sont des corrélations, pas des causes.",
  "indicateurs": {
    "nombre_etudiants_analyses": 12800,
    "score_moyen_productivite": 50.34,
    "repartition_niveaux_productivite": {
      "variable": "productivity_score",
      "seuils": {"faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0},
      "niveaux": [
        {"niveau": "faible", "effectif": 3496, "pourcentage": 27.31},
        {"niveau": "moyen", "effectif": 5614, "pourcentage": 43.86},
        {"niveau": "eleve", "effectif": 3690, "pourcentage": 28.83}
      ],
      "valeurs_renseignees": 12800,
      "valeurs_manquantes": 0
    },
    "moyenne_heures_etude": 5.27,
    "moyenne_heures_sommeil": 6.54,
    "repartition_niveaux_concentration": {
      "variable": "focus_score",
      "seuils": {"faible_si_inferieur_a": 50.0, "eleve_a_partir_de": 80.0},
      "niveaux": [
        {"niveau": "faible", "effectif": 3680, "pourcentage": 28.75},
        {"niveau": "moyen", "effectif": 5456, "pourcentage": 42.62},
        {"niveau": "eleve", "effectif": 3664, "pourcentage": 28.62}
      ],
      "valeurs_renseignees": 12800,
      "valeurs_manquantes": 0
    },
    "facteurs_les_plus_associes": [
      {"variable": "study_hours_per_day", "correlation": 0.73, "sens": "positif", "methode": "pearson"},
      {"variable": "focus_score", "correlation": 0.416, "sens": "positif", "methode": "pearson"},
      {"variable": "sleep_hours", "correlation": 0.34, "sens": "positif", "methode": "pearson"},
      {"variable": "phone_usage_hours", "correlation": -0.333, "sens": "negatif", "methode": "pearson"},
      {"variable": "stress_level", "correlation": -0.189, "sens": "negatif", "methode": "pearson"},
      {"variable": "attendance_percentage", "correlation": 0.167, "sens": "positif", "methode": "pearson"}
    ]
  }
}
```

### `GET /api/dashboard/shap-global` — connecté

Importance globale de chaque variable dans le modèle : moyenne des |SHAP| sur
le jeu de validation Kaggle, triée par rang. Elle convient à un diagramme en barres.

```json
{
  "source": {"type": "jeu_kaggle", "description": "Jeu de validation Kaggle (3200 lignes), modèle final.", "lignes": 3200},
  "methode": "moyenne des |valeurs SHAP| sur le jeu de validation",
  "unite": "points de score de productivité",
  "valeur_de_base": 50.336209374999996,
  "variables": [
    {
      "rang": 1,
      "variable": "study_hours_per_day",
      "libelle": "Heures d'étude par jour",
      "importance_moyenne_abs": 10.33472904963461,
      "part_pourcent": 33.99898641408952,
      "coefficient": 4.316378931929734,
      "sens": "augmente le score quand la variable augmente"
    },
    {
      "rang": 4,
      "variable": "phone_usage_hours",
      "libelle": "Temps d'utilisation du téléphone",
      "importance_moyenne_abs": 4.564273172570342,
      "part_pourcent": 15.015455251814156,
      "coefficient": -1.6186305621944141,
      "sens": "diminue le score quand la variable augmente"
    }
  ],
  "avertissement": "Ces contributions décrivent le comportement du modèle, qui reproduit la formule du jeu de données synthétique. Elles ne mesurent pas l'effet réel (causal) d'un changement d'habitude chez un étudiant.",
  "version_modele": "eeeb1939c01b576025f7b9178355bc15283d13009234ac38ec33cdbd6e9512a6"
}
```

L'exemple ne montre que 2 des 6 variables ; la réponse réelle les contient toutes.

### `GET /api/dashboard/me` — connecté

Statistiques des seules prédictions de l'utilisateur connecté. `evolution`
contient jusqu'aux 50 dernières prédictions, de la plus ancienne à la plus
récente, pour une courbe. Sans aucune prédiction, `nombre_predictions` vaut 0,
`evolution` est vide et les autres valeurs sont `null`.

```json
{
  "source": {"type": "historique_personnel", "description": "Vos prédictions enregistrées."},
  "avertissement": "Statistiques calculées sur vos seules prédictions enregistrées. Chaque score est une estimation du modèle à partir de vos saisies, pas une mesure.",
  "nombre_predictions": 2,
  "dernier_score": 63.63,
  "dernier_niveau": {"code": "eleve", "libelle": "Élevé", "seuils": {"faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0}},
  "derniere_prediction_le": "2026-12-03T20:38:37.599568Z",
  "variation_depuis_precedente": 2.7,
  "score_moyen": 62.28,
  "meilleur_score": 63.63,
  "score_le_plus_bas": 60.93,
  "evolution": [
    {"id": 1, "cree_le": "2026-12-03T20:38:37.573869Z", "score": 60.93},
    {"id": 2, "cree_le": "2026-12-03T20:38:37.599568Z", "score": 63.63}
  ]
}
```

`variation_depuis_precedente` est le dernier score moins l'avant-dernier.
Elle vaut `null` s'il y a moins de deux prédictions.

## Assistant

### `POST /api/assistant/questions` — connecté

Répond à une question à partir des résultats déjà calculés : prédiction et
contributions SHAP, recommandations enregistrées, statistiques personnelles,
indicateurs du jeu d'entraînement ou importance SHAP globale. Si la donnée
nécessaire manque, `donnees_manquantes` n'est pas vide et `reponse` le dit,
sans chiffre de remplacement. Le fournisseur de langage n'est pas appelé dans
ce cas.

`prediction_id` est facultatif. S'il est fourni, la prédiction doit appartenir
au compte connecté (404 sinon). Sinon, les questions sur un score utilisent la
prédiction la plus récente.

Requête : `{"question": "Pourquoi ce score ?", "prediction_id": null}`.

Réponse 200 :

```json
{
  "capacite": "explication_prediction_individuelle",
  "reponse": "Prédiction n°1 … score estimé 17,83 sur 100 …",
  "sources": [{"type": "prediction", "description": "Prédiction n°1 enregistrée sur votre compte."}],
  "donnees_manquantes": [],
  "avertissement": "Cette réponse reprend uniquement des résultats déjà calculés. Une prédiction reste une estimation, pas une mesure."
}
```

Une question vide ou composée d'espaces donne 422. Sans jeton : 401.

## Administration

Toutes ces routes répondent 403 à un étudiant. Le dernier administrateur
actif ne peut être ni supprimé, ni désactivé, ni rétrogradé (409).

### `GET /api/admin/users?page=1&taille=20&role=etudiant` — administrateur

Comptes triés par identifiant. Le filtre `role` est facultatif (`etudiant` ou
`administrateur`). Réponse paginée dont les éléments ont la forme de la
réponse de `register`.

### `GET /api/admin/users/{id}` — administrateur

Un compte. 404 `{"detail": "Utilisateur introuvable."}`.

### `PATCH /api/admin/users/{id}` — administrateur

Requête (champs facultatifs) : `{"actif": false}`, `{"role": "administrateur"}`
ou les deux. Réponse 200 : le compte modifié.

### `POST /api/admin/users/{id}/password-reset` — administrateur

Force la réinitialisation du mot de passe d'un compte (compte compromis, oubli
signalé à l'administrateur). Sans corps. Effets immédiats : l'ancien mot de passe
ne fonctionne plus et toutes les sessions du compte reçoivent 401. Un lien de
réinitialisation valable 24 h (`PASSWORD_RESET_ADMIN_EXPIRE_MINUTES`) est créé ; il
n'est **pas** renvoyé dans la réponse : en développement, il est écrit dans les
journaux, à transmettre à l'utilisateur.

```json
{"message": "Mot de passe réinitialisé : l'ancien ne fonctionne plus et les sessions du compte sont fermées. Transmettre le lien de réinitialisation à l'utilisateur.", "expire_le": "2026-12-07T20:09:11Z"}
```

Erreurs : 404 compte inconnu ; 400 sur son propre compte (utiliser
`POST /api/users/me/password`).

### `DELETE /api/admin/users/{id}` — administrateur

Supprime le compte, ses prédictions et ses jetons de réinitialisation. Réponse 204.

### `GET /api/admin/predictions?page=1&taille=20&utilisateur_id=2` — administrateur

Prédictions de tous les comptes, la plus récente d'abord. Le filtre
`utilisateur_id` est facultatif ; l'API répond 404 si ce compte n'existe pas.
Les éléments sont ceux de l'historique, plus `utilisateur_id` et `utilisateur_email`.

```json
{
  "elements": [
    {
      "id": 2,
      "cree_le": "2026-12-03T20:38:37.599568Z",
      "saisie": {"study_hours_per_day": 5.5, "focus_score": 70.0, "sleep_hours": 8.0, "phone_usage_hours": 4.0, "stress_level": 5.0, "attendance_percentage": 85.0},
      "score": 63.63,
      "score_borne": false,
      "niveau": {"code": "eleve", "libelle": "Élevé", "seuils": {"faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0}},
      "version_modele": "eeeb1939c01b576025f7b9178355bc15283d13009234ac38ec33cdbd6e9512a6",
      "utilisateur_id": 2,
      "utilisateur_email": "etudiant@exemple.fr"
    }
  ],
  "total": 2,
  "page": 1,
  "taille": 1,
  "pages": 2
}
```

### Mise à jour des données

Import d'un nouveau `train.csv` au format du jeu Kaggle. `data/raw/train.csv` n'est
jamais modifié : chaque fichier validé va dans un dossier numéroté
`data/imports/<n°>/` (`DATA_IMPORTS_DIR`), avec une copie de `data/raw/test.csv` et
`sample_submission.csv` (nécessaires au pipeline). Chaque envoi, accepté ou refusé,
est tracé (table `imports_donnees` : qui, quand, nom, taille, SHA-256, résultat).
Le modèle de prédiction n'est **jamais** réentraîné par l'API (commande manuelle :
voir PASSATION.md).

#### `POST /api/admin/dataset` — administrateur

Formulaire `multipart/form-data`, champ `fichier` (20 Mo au plus,
`DATASET_MAX_SIZE_MB`). Vérifications :

- encodage UTF-8, CSV lisible ;
- colonnes **exactes** du train.csv Kaggle (ordre libre) : `id`, `student_id`, les
  15 variables, `final_grade`, `productivity_score` ;
- au moins 100 lignes ;
- types numériques, valeurs finies, bornes de `BORNES_VALIDES` (pipeline) et
  `final_grade` dans [0 ; 100] ;
- `gender` dans `Female`, `Male`, `Other` ;
- `id` entier, renseigné, unique ; `productivity_score` renseigné.

Une valeur manquante dans une variable n'est qu'un avertissement (imputée par le
pipeline). Réponse **201** si le fichier est valide, **422** sinon, avec le même
corps. Le rapport ne contient jamais les valeurs du fichier, seulement les colonnes
et les numéros de ligne (en-tête = ligne 1).

```json
{
  "id": 3,
  "cree_le": "2026-12-06T20:09:12.391Z",
  "administrateur_id": 67,
  "administrateur_email": "admin@exemple.fr",
  "nom_fichier": "faux.csv",
  "taille_octets": 27011,
  "sha256": "9b1c…",
  "lignes": 200,
  "statut": "refuse",
  "dossier": null,
  "recalcule_le": null,
  "actif": false,
  "message": "Fichier refusé : 1 erreur(s), détaillées dans le rapport. Rien n'a été stocké ; corriger le fichier et le renvoyer.",
  "rapport": {
    "valide": false,
    "lignes": 200,
    "colonnes": 19,
    "erreurs": [
      {"code": "hors_bornes", "colonne": "sleep_hours", "message": "Valeur hors de [0 ; 24].", "nombre": 1, "lignes_exemples": [5]}
    ],
    "avertissements": [],
    "colonnes_attendues": ["id", "student_id", "age", "…", "final_grade", "productivity_score"]
  },
  "recalcul": null
}
```

Codes d'erreur : `fichier_vide`, `encodage`, `format`, `colonnes_manquantes`,
`colonnes_inattendues`, `colonnes_repetees`, `lignes_insuffisantes`, `type`,
`non_fini`, `hors_bornes`, `manquant`, `non_entier`, `categorie`, `doublon`.
Avertissements : `valeurs_manquantes`, `lignes_identiques`, `fichier_identique`,
`fichiers_kaggle_absents`. 413 si le fichier dépasse la taille maximale (tracé aussi).

#### `GET /api/admin/dataset?page=1&taille=20` — administrateur

Historique des imports, le plus récent d'abord (mêmes champs, sans `rapport` ni
`message`), et `import_actif` : numéro de l'import qui sert les indicateurs,
`null` pour le jeu de référence `data/processed`.

#### `GET /api/admin/dataset/{id}` — administrateur

Un import avec son rapport complet et son dernier recalcul. 404 s'il n'existe pas.

#### `POST /api/admin/dataset/{id}/recalcul` — administrateur

Relance le pipeline de préparation sur `data/imports/<n°>/` (sortie dans
`processed/`), puis recalcule les indicateurs du tableau de bord et les sert
depuis cet import (`actif: true`, conservé au redémarrage). Quelques secondes.
Réponse 200 : l'import, avec

```json
"recalcul": {"statut": "reussi", "par": "admin@exemple.fr", "duree_secondes": 1.6, "dossier_prepare": "data/imports/0004/processed",
             "dimensions": {"X_entrainement": [3200, 17], "X_validation": [800, 17], "X_test": [4000, 17]},
             "indicateurs": {"nombre_etudiants_analyses": "…", "score_moyen_productivite": "…"}}
```

409 si l'import a été refusé, si des fichiers manquent, si le pipeline échoue
(l'échec est tracé dans `recalcul`) ou si un recalcul est déjà en cours.

#### `DELETE /api/admin/dataset/actif` — administrateur

Revient aux indicateurs du jeu de référence `data/processed`. Réponse 200
`{"import_actif": null, "message": "Indicateurs recalculés depuis data/processed."}`.

### Suivi de la plateforme

Ces deux routes lisent les **comptes et prédictions en base** (`source.type =
"plateforme"`), jamais le jeu Kaggle. Les afficher à part des indicateurs du
tableau de bord. Le niveau d'un utilisateur est celui de sa **dernière** prédiction.

#### `GET /api/admin/profils-faibles?page=1&taille=20&facteurs=3` — administrateur

Utilisateurs dont la dernière prédiction est de niveau faible (score < 40), du
score le plus bas au plus haut, avec les `facteurs` (1 à 6, 3 par défaut)
contributions SHAP les plus négatives. Les comptes inactifs restent listés
(`actif: false`).

```json
{
  "source": {"type": "plateforme", "description": "Comptes et prédictions enregistrés sur la plateforme (base de données)."},
  "avertissement": "Liste fondée sur la dernière prédiction de chaque utilisateur. …",
  "seuil_faible": 40.0,
  "elements": [
    {
      "utilisateur_id": 68,
      "utilisateur_email": "etudiant@exemple.fr",
      "nom_complet": "Étudiant Exemple",
      "role": "etudiant",
      "actif": true,
      "prediction_id": 68,
      "cree_le": "2026-12-06T20:09:09.461Z",
      "score": 6.71,
      "niveau": {"code": "faible", "libelle": "Faible", "seuils": {"faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0}},
      "facteurs_negatifs": [
        {"variable": "study_hours_per_day", "libelle": "Heures d'étude par jour", "unite": "h", "valeur_saisie": 1.0,
         "moyenne_reference": 4.0, "contribution": -18.45, "explication": "…"},
        {"variable": "focus_score", "contribution": -11.18, "…": "…"},
        {"variable": "sleep_hours", "contribution": -4.14, "…": "…"}
      ],
      "version_modele": "eeeb1939…"
    }
  ],
  "total": 1, "page": 1, "taille": 20, "pages": 1
}
```

#### `GET /api/admin/statistiques` — administrateur

Performances globales de la plateforme.

```json
{
  "source": {"type": "plateforme", "description": "…"},
  "avertissement": "Statistiques des utilisateurs de la plateforme, distinctes des indicateurs du jeu Kaggle (/api/dashboard/indicators). …",
  "genere_le": "2026-12-06T20:09:14Z",
  "comptes": {"total": 3, "actifs": 3, "inactifs": 0,
              "par_role": {"administrateur": {"total": 2, "actifs": 2, "inactifs": 0},
                           "etudiant": {"total": 1, "actifs": 1, "inactifs": 0}}},
  "predictions": {"total": 2, "score_moyen": 33.82, "score_le_plus_bas": 6.71, "score_le_plus_haut": 60.93,
                  "utilisateurs_avec_prediction": 2, "moyenne_par_utilisateur": 1.0},
  "niveaux_utilisateurs": {"base": "dernière prédiction de chaque utilisateur", "utilisateurs": 2, "score_moyen": 33.82,
                           "seuils": {"faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0},
                           "repartition": {"faible": {"nombre": 1, "pourcentage": 50.0},
                                           "moyen": {"nombre": 0, "pourcentage": 0.0},
                                           "eleve": {"nombre": 1, "pourcentage": 50.0}}},
  "activite": {"7_jours": {"predictions": 2, "utilisateurs_actifs": 2, "nouveaux_comptes": 3},
               "30_jours": {"predictions": 2, "utilisateurs_actifs": 2, "nouveaux_comptes": 3},
               "predictions_par_jour": [{"jour": "2026-11-23", "predictions": 0}, "…", {"jour": "2026-12-06", "predictions": 2}],
               "derniere_prediction_le": "2026-12-06T20:09:09.461Z",
               "derniere_inscription_le": "2026-12-06T20:09:09.180Z"}
}
```

`score_moyen` de `predictions` porte sur toutes les prédictions ; celui de
`niveaux_utilisateurs` sur la dernière de chaque utilisateur. Les pourcentages
valent `null` quand il n'y a aucune prédiction. `predictions_par_jour` couvre les
14 derniers jours (UTC), du plus ancien au plus récent.
