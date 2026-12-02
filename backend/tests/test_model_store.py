"""Modèle final : sauvegarde, rechargement et prédiction individuelle.

Les tests construisent un modèle sur un petit jeu brut synthétique (dossiers temporaires).
Deux tests portent sur le modèle réellement sauvegardé dans models/ ; ils sont ignorés
s'il n'a pas encore été construit (python -m src.machine_learning.model_store).
"""

import json

import pytest

pytest.importorskip("sklearn")
pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")

from sklearn.linear_model import LinearRegression  # noqa: E402

from src.data_processing.pipeline import construire_preprocesseur, preparer  # noqa: E402
from src.evaluation.metrics import calculer_metriques  # noqa: E402
from src.machine_learning import model_store  # noqa: E402
from src.machine_learning.model_store import (  # noqa: E402
    NOM_METADONNEES,
    NOM_MODELE_FICHIER,
    ModeleIncompatible,
    SaisieInvalide,
    charger_metadonnees,
    charger_modele,
    executer,
    predire_un_etudiant,
    valider_saisie,
)
from src.machine_learning.selection import NOM_SELECTION  # noqa: E402
from src.machine_learning.tuning import NOM_OPTIMISATION  # noqa: E402
from src.paths import project_root  # noqa: E402

VARIABLES = [
    "study_hours_per_day", "focus_score", "sleep_hours",
    "phone_usage_hours", "stress_level", "attendance_percentage",
]
SAISIE = {
    "study_hours_per_day": 4.0, "focus_score": 70, "sleep_hours": 7.5,
    "phone_usage_hours": 3.0, "stress_level": 4, "attendance_percentage": 85.0,
}


def _brut(n: int, debut_id: int, graine: int, avec_cible: bool = True) -> "pd.DataFrame":
    rng = np.random.default_rng(graine)
    df = pd.DataFrame({
        "id": np.arange(debut_id, debut_id + n),
        "student_id": np.arange(debut_id + 1, debut_id + n + 1),
        "age": rng.integers(17, 30, n),
        "gender": rng.choice(["Male", "Female", "Other"], n),
        "study_hours_per_day": rng.uniform(0.5, 10, n).round(2),
        "sleep_hours": rng.uniform(3, 10, n).round(2),
        "phone_usage_hours": rng.uniform(0.5, 12, n).round(2),
        "social_media_hours": rng.uniform(0, 8, n).round(2),
        "youtube_hours": rng.uniform(0, 6, n).round(2),
        "gaming_hours": rng.uniform(0, 6, n).round(2),
        "breaks_per_day": rng.integers(1, 15, n),
        "coffee_intake_mg": rng.integers(0, 500, n),
        "exercise_minutes": rng.integers(0, 120, n),
        "assignments_completed": rng.integers(0, 20, n),
        "attendance_percentage": rng.uniform(40, 100, n).round(2),
        "stress_level": rng.integers(1, 11, n),
        "focus_score": rng.integers(30, 100, n),
        "final_grade": rng.uniform(40, 100, n).round(2),
    })
    if avec_cible:
        # Même forme que le jeu réel : formule linéaire ramenée à [0 ; 100], arrondie au centième.
        brut = (8 * df["study_hours_per_day"] + 0.6 * df["focus_score"] + 5 * df["sleep_hours"]
                - 3 * df["phone_usage_hours"] - 2 * df["stress_level"] + 0.3 * df["attendance_percentage"])
        df["productivity_score"] = ((brut - brut.min()) / (brut.max() - brut.min()) * 100).round(2)
    return df


def _projet_synthetique(racine, rmse_etape_3: float | None = None, choisi: str = "linear_regression"):
    """Écrit data/raw et les rapports des étapes 2 et 3 ; renvoie (dossier brut, dossier modèles)."""
    brut, modeles = racine / "raw", racine / "models"
    brut.mkdir(parents=True)
    modeles.mkdir(parents=True)
    train, test = _brut(400, 0, graine=1), _brut(50, 1000, graine=2, avec_cible=False)
    train.to_csv(brut / "train.csv", index=False)
    test.to_csv(brut / "test.csv", index=False)
    test[["id"]].assign(productivity_score=0.0).to_csv(brut / "sample_submission.csv", index=False)

    # RMSE de référence calculée par un autre chemin : jeux normalisés de la semaine 1,
    # comme à l'étape 3. Le modèle final doit retrouver la même valeur.
    jeux = preparer(train, test, normaliser=True)
    reference = LinearRegression().fit(jeux.X_entrainement[VARIABLES], jeux.y_entrainement)
    rmse = calculer_metriques(jeux.y_validation, reference.predict(jeux.X_validation[VARIABLES]))["rmse"]

    (modeles / NOM_SELECTION).write_text(json.dumps(
        {"selection_confirmee": True, "variables_retenues": VARIABLES, "colonnes_retenues": VARIABLES}), encoding="utf-8")
    (modeles / NOM_OPTIMISATION).write_text(json.dumps({
        "parametres": {"lignes": {"entrainement": len(jeux.X_entrainement), "validation": len(jeux.X_validation)}},
        "choix": {"modele_choisi": choisi},
        "modeles": {"linear_regression": {
            "meilleurs_parametres": {"modele": "LinearRegression", "modele__fit_intercept": True},
            "validation": {"rmse": rmse if rmse_etape_3 is None else rmse_etape_3},
        }},
    }), encoding="utf-8")
    return brut, modeles, jeux


@pytest.fixture(scope="module")
def projet(tmp_path_factory):
    brut, modeles, jeux = _projet_synthetique(tmp_path_factory.mktemp("projet"))
    resultat = executer(brut, modeles)
    return brut, modeles, jeux, resultat


def test_modele_recharge_redonne_exactement_la_meme_prediction(projet) -> None:
    _, modeles, _, resultat = projet
    exemple = resultat.metadonnees["exemple_de_controle"]
    recharge = charger_modele(modeles)
    ligne = pd.DataFrame([exemple["saisie"]], columns=VARIABLES)
    assert recharge.predict(ligne)[0] == exemple["prediction_brute"]  # égalité exacte
    assert np.array_equal(recharge.predict(resultat.X_validation), resultat.predictions_validation)
    assert predire_un_etudiant(exemple["saisie"], dossier_modeles=modeles) == exemple["score"]
    assert sorted(p.name for p in modeles.iterdir()) == sorted(
        [NOM_MODELE_FICHIER, NOM_METADONNEES, NOM_SELECTION, NOM_OPTIMISATION])


def test_metadonnees_completes(projet) -> None:
    _, modeles, jeux, resultat = projet
    meta = charger_metadonnees(modeles)
    assert [v["nom"] for v in meta["variables"]] == VARIABLES
    assert list(meta["coefficients"]["par_variable"]) == VARIABLES
    assert meta["hyperparametres"]["fit_intercept"] is True and meta["random_state"] == 42
    assert {"python", "scikit-learn", "xgboost", "pandas"} <= set(meta["versions"])
    assert meta["metriques_validation"]["r2"] > 0.9999
    assert meta["coherence_etape_3"]["ecart_absolu"] < 1e-9
    # Bornes observées : lignes d'entraînement seulement, mêmes lignes que la semaine 1.
    assert meta["separation"]["lignes_entrainement"] == len(jeux.X_entrainement_brut)
    for v in meta["variables"]:
        assert v["bornes_observees_entrainement"] == {
            "min": float(jeux.X_entrainement_brut[v["nom"]].min()),
            "max": float(jeux.X_entrainement_brut[v["nom"]].max()),
        }
        assert v["type"].startswith("numérique")
    assert meta == resultat.metadonnees


@pytest.mark.parametrize("modification, champs_en_erreur", [
    (lambda s: s.pop("sleep_hours"), {"sleep_hours"}),                               # incomplète
    (lambda s: s.update(study_hours_per_day=25), {"study_hours_per_day"}),           # > 24 h
    (lambda s: s.update(stress_level=0), {"stress_level"}),                          # < 1
    (lambda s: s.update(attendance_percentage=-1), {"attendance_percentage"}),
    (lambda s: s.update(age=20), {"age"}),                                           # champ inconnu
    (lambda s: s.update(focus_score="70"), {"focus_score"}),                         # texte
    (lambda s: s.update(focus_score=True), {"focus_score"}),                         # booléen
    (lambda s: s.update(sleep_hours=float("nan")), {"sleep_hours"}),
    (lambda s: s.update(phone_usage_hours=None), {"phone_usage_hours"}),
    (lambda s: (s.pop("focus_score"), s.update(sleep_hours=30)), {"focus_score", "sleep_hours"}),
])
def test_saisie_invalide_refusee(projet, modification, champs_en_erreur) -> None:
    _, modeles, _, _ = projet
    saisie = dict(SAISIE)
    modification(saisie)
    with pytest.raises(SaisieInvalide) as erreur:
        predire_un_etudiant(saisie, dossier_modeles=modeles)
    assert set(erreur.value.erreurs) == champs_en_erreur
    assert isinstance(erreur.value, ValueError)


def test_saisie_non_dictionnaire_refusee(projet) -> None:
    with pytest.raises(SaisieInvalide):
        predire_un_etudiant(list(SAISIE.values()), dossier_modeles=projet[1])


def test_bornes_incluses_et_types_numeriques_acceptes(projet) -> None:
    meta = charger_metadonnees(projet[1])
    bornes = {v["nom"]: v["bornes_valides"] for v in meta["variables"]}
    for cote in ("min", "max"):
        saisie = {nom: b[cote] for nom, b in bornes.items()}
        assert valider_saisie(saisie, meta) == {k: float(v) for k, v in saisie.items()}
    saisie = {**SAISIE, "stress_level": np.int64(4), "focus_score": np.float32(70)}
    assert predire_un_etudiant(saisie, dossier_modeles=projet[1]) == predire_un_etudiant(SAISIE, dossier_modeles=projet[1])


def test_score_toujours_entre_0_et_100(projet) -> None:
    _, modeles, _, _ = projet
    meta = charger_metadonnees(modeles)
    modele = charger_modele(modeles)
    bornes = {v["nom"]: v["bornes_valides"] for v in meta["variables"]}
    coef = meta["coefficients"]["par_variable"]
    # Étudiants extrêmes : chaque variable à la borne qui maximise (ou minimise) le score.
    haut = {n: b["max"] if coef[n] > 0 else b["min"] for n, b in bornes.items()}
    bas = {n: b["min"] if coef[n] > 0 else b["max"] for n, b in bornes.items()}
    assert modele.predict(pd.DataFrame([haut], columns=VARIABLES))[0] > 100  # le modèle seul déborde
    assert modele.predict(pd.DataFrame([bas], columns=VARIABLES))[0] < 0
    assert predire_un_etudiant(haut, dossier_modeles=modeles) == 100.0
    assert predire_un_etudiant(bas, dossier_modeles=modeles) == 0.0

    rng = np.random.default_rng(0)
    for _ in range(300):
        saisie = {n: float(rng.uniform(b["min"], b["max"])) for n, b in bornes.items()}
        score = predire_un_etudiant(saisie, dossier_modeles=modeles)
        assert 0.0 <= score <= 100.0
        assert score == round(score, 2)


def test_version_de_scikit_learn_differente_refusee(tmp_path) -> None:
    brut, modeles, _ = _projet_synthetique(tmp_path)
    executer(brut, modeles)
    chemin = modeles / NOM_METADONNEES
    meta = json.loads(chemin.read_text(encoding="utf-8"))
    meta["versions"]["scikit-learn"] = "0.0.1"
    chemin.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ModeleIncompatible, match=r"scikit-learn 0\.0\.1.*réentraîner"):
        charger_modele(modeles)
    with pytest.raises(ModeleIncompatible):
        predire_un_etudiant(SAISIE, dossier_modeles=modeles)


def test_fichier_modele_modifie_refuse(tmp_path) -> None:
    brut, modeles, _ = _projet_synthetique(tmp_path)
    executer(brut, modeles)
    with (modeles / NOM_MODELE_FICHIER).open("ab") as f:
        f.write(b"\0")
    with pytest.raises(ModeleIncompatible, match="empreinte"):
        charger_modele(modeles)


def test_incoherence_avec_l_etape_3_refusee(tmp_path) -> None:
    brut, modeles, _ = _projet_synthetique(tmp_path, rmse_etape_3=1.0)
    with pytest.raises(ValueError, match="différente de l'étape 3"):
        executer(brut, modeles)
    assert not (modeles / NOM_MODELE_FICHIER).exists()


def test_autre_choix_a_l_etape_3_refuse(tmp_path) -> None:
    brut, modeles, _ = _projet_synthetique(tmp_path, choisi="xgboost_regressor")
    with pytest.raises(ValueError, match="xgboost_regressor"):
        executer(brut, modeles)


def test_preprocesseur_limite_aux_variables_retenues() -> None:
    preprocesseur = construire_preprocesseur(normaliser=False, numeriques=VARIABLES, categorielles=[])
    assert [nom for nom, *_ in preprocesseur.transformers] == ["numerique"]
    X = _brut(30, 0, graine=3)
    assert list(preprocesseur.fit_transform(X).columns) == VARIABLES
    with pytest.raises(ValueError, match="inconnues"):
        construire_preprocesseur(numeriques=["final_grade"])


# --- Modèle réellement sauvegardé dans models/ ---------------------------------------------

DOSSIER_PROJET = project_root() / "models"
modele_du_projet = pytest.mark.skipif(
    not (DOSSIER_PROJET / NOM_METADONNEES).is_file(),
    reason="modèle final non construit : python -m src.machine_learning.model_store",
)


@modele_du_projet
def test_modele_du_projet_reproduit_son_exemple_de_controle() -> None:
    meta = charger_metadonnees(DOSSIER_PROJET)
    exemple = meta["exemple_de_controle"]
    recharge = charger_modele(DOSSIER_PROJET)
    assert recharge.predict(pd.DataFrame([exemple["saisie"]], columns=list(exemple["saisie"])))[0] == exemple["prediction_brute"]
    assert predire_un_etudiant(exemple["saisie"]) == exemple["score"]


@modele_du_projet
def test_metadonnees_du_projet_listent_les_6_variables() -> None:
    meta = charger_metadonnees(DOSSIER_PROJET)
    selection = json.loads((DOSSIER_PROJET / NOM_SELECTION).read_text(encoding="utf-8"))
    noms = [v["nom"] for v in meta["variables"]]
    assert noms == VARIABLES == selection["variables_retenues"]
    for v in meta["variables"]:
        assert v["type"] and v["bornes_observees_entrainement"]["min"] <= v["bornes_observees_entrainement"]["max"]
    assert meta["nom_modele"] == model_store.NOM_DU_MODELE
