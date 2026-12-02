"""Pipeline de préparation. Ignoré si scikit-learn n'est pas installé (image de l'API)."""

import json

import pytest

pytest.importorskip("sklearn")
pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")
joblib = pytest.importorskip("joblib")

from src.data_processing.contract import PIPELINE_STEPS  # noqa: E402
from src.data_processing.pipeline import (  # noqa: E402
    COLONNES_NUMERIQUES,
    executer_pipeline,
    preparer,
)


def _jeu_propre(n: int, debut_id: int, graine: int, avec_cible: bool = True) -> "pd.DataFrame":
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
        df["productivity_score"] = rng.uniform(0, 100, n).round(2)
    return df


def _jeux_sales() -> tuple["pd.DataFrame", "pd.DataFrame"]:
    train = _jeu_propre(100, 0, graine=1)
    train.loc[0, "sleep_hours"] = np.nan            # manquant -> imputé
    train.loc[1, "productivity_score"] = np.nan     # cible manquante -> ligne écartée
    doublon = train.loc[[2]].assign(id=999, student_id=1000)
    train = pd.concat([train, doublon], ignore_index=True)  # doublon hors identifiants -> écarté
    train.loc[3, "age"] = 200                       # impossible -> manquant puis imputé
    train.loc[4, "productivity_score"] = 150.0      # cible impossible -> ligne écartée
    train.loc[5, "sleep_hours"] = 20.0              # étude + sommeil + téléphone > 24 h possible : gardé

    test = _jeu_propre(20, 2000, graine=2, avec_cible=False)
    test["coffee_intake_mg"] = test["coffee_intake_mg"].astype(object)
    test.loc[0, "coffee_intake_mg"] = "abc"         # non numérique -> manquant
    test.loc[1, "gender"] = "Unknown"               # modalité inconnue -> zéros
    test.loc[2, "exercise_minutes"] = -5            # impossible -> manquant
    test = pd.concat([test, test.loc[[3]].assign(id=3000)], ignore_index=True)  # doublon gardé
    return train, test


def test_comptes_du_rapport_sur_un_jeu_sale() -> None:
    train, test = _jeux_sales()
    jeux = preparer(train, test)
    etapes = jeux.rapport["etapes"]

    assert list(etapes) == list(PIPELINE_STEPS)
    assert etapes["exploration_validation"]["lignes_modifiees"] == {"train": 0, "test": 1}
    assert etapes["missing_values"]["lignes_ecartees"]["train"] == 1
    assert etapes["duplicates"]["lignes_ecartees"]["train"] == 1
    assert etapes["duplicates"]["details"]["doublons_test_detectes_et_gardes"] == 1
    assert etapes["outliers"]["lignes_ecartees"]["train"] == 1
    assert etapes["outliers"]["lignes_modifiees"] == {"train": 1, "test": 1}
    assert etapes["categorical_encoding"]["details"]["lignes_modalite_inconnue"]["test"] == 1

    # 101 lignes lues - cible manquante - doublon - cible impossible = 98
    assert len(jeux.X_entrainement) + len(jeux.X_validation) == 98
    assert len(jeux.X_test) == len(test) == len(jeux.ids_test)
    for X in (jeux.X_entrainement, jeux.X_validation, jeux.X_test):
        assert not X.isna().any().any()
        assert not {"id", "student_id", "final_grade", "productivity_score"} & set(X.columns)
    assert jeux.X_test.loc[1, ["gender_Female", "gender_Male", "gender_Other"]].sum() == 0
    json.dumps(jeux.rapport)


def test_ajustement_sur_l_entrainement_seul() -> None:
    train, test = _jeux_sales()
    jeux = preparer(train, test, random_state=0)
    moyennes_ent = jeux.X_entrainement[list(COLONNES_NUMERIQUES)].mean()
    assert np.allclose(moyennes_ent, 0, atol=1e-9)
    # La validation n'a pas servi à l'ajustement : ses moyennes ne sont pas exactement nulles.
    assert not np.allclose(jeux.X_validation[list(COLONNES_NUMERIQUES)].mean(), 0, atol=1e-9)


def test_normalisation_desactivable_et_reproductible() -> None:
    train, test = _jeux_sales()
    brut = preparer(train, test, normaliser=False)
    assert brut.X_entrainement["age"].between(17, 29).all()
    a, b = preparer(train, test, random_state=7), preparer(train, test, random_state=7)
    pd.testing.assert_frame_equal(a.X_validation, b.X_validation)


COLONNES_INTERDITES = {"id", "student_id", "final_grade"}


def _ecrire_brut(dossier, train, test, sample_submission=None):
    """Écrit les trois CSV d'entrée dans dossier/raw et renvoie ce dossier."""
    brut = dossier / "raw"
    brut.mkdir()
    train.to_csv(brut / "train.csv", index=False)
    test.to_csv(brut / "test.csv", index=False)
    if sample_submission is None:
        sample_submission = test[["id"]].assign(productivity_score=0)
    sample_submission.to_csv(brut / "sample_submission.csv", index=False)
    return brut


def _lire_csv(chemin) -> "pd.DataFrame":
    # pandas 3 relit par défaut les flottants exactement tels qu'ils ont été écrits.
    return pd.read_csv(chemin)


def _instantane(*dossiers) -> dict:
    return {p.relative_to(p.parents[1]).as_posix(): p.read_bytes()
            for d in dossiers for p in sorted(d.iterdir())}


def test_preprocesseur_recharge_identique_a_celui_en_memoire(tmp_path) -> None:
    train, test = _jeux_sales()
    brut = _ecrire_brut(tmp_path, train, test)
    executer_pipeline(brut, tmp_path / "processed", tmp_path / "models")
    recharge = joblib.load(tmp_path / "models" / "preprocesseur.joblib")
    en_memoire = preparer(
        pd.read_csv(brut / "train.csv"), pd.read_csv(brut / "test.csv"),
        pd.read_csv(brut / "sample_submission.csv"),
    )

    # Même transformation sur une saisie nouvelle, au bit près.
    saisie = _jeu_propre(50, 5000, graine=3, avec_cible=False)
    pd.testing.assert_frame_equal(
        recharge.transform(saisie), en_memoire.preprocesseur.transform(saisie), check_exact=True
    )
    # Les fichiers écrits sont exactement les jeux calculés en mémoire.
    pd.testing.assert_frame_equal(
        _lire_csv(tmp_path / "processed" / "X_test.csv"), en_memoire.X_test, check_exact=True
    )
    pd.testing.assert_frame_equal(
        _lire_csv(tmp_path / "processed" / "X_train.csv"), en_memoire.X_entrainement, check_exact=True
    )


def test_x_test_suit_l_ordre_de_sample_submission(tmp_path) -> None:
    train = _jeu_propre(60, 0, graine=1)
    test = _jeu_propre(20, 2000, graine=2, avec_cible=False)
    melange = test[["id"]].sample(frac=1, random_state=3).assign(productivity_score=0)
    assert melange["id"].tolist() != test["id"].tolist()
    brut = _ecrire_brut(tmp_path, train, test, melange)

    rapport = executer_pipeline(brut, tmp_path / "processed", tmp_path / "models", normaliser=False)

    ids = pd.read_csv(tmp_path / "processed" / "test_ids.csv")["id"]
    assert ids.tolist() == melange["id"].tolist()
    # Chaque ligne de X_test correspond bien à son id (valeurs non normalisées).
    X_test = _lire_csv(tmp_path / "processed" / "X_test.csv")
    attendu = test.set_index("id").loc[ids, ["study_hours_per_day", "focus_score"]]
    assert np.array_equal(X_test[["study_hours_per_day", "focus_score"]].to_numpy(), attendu.to_numpy())
    details = rapport["etapes"]["exploration_validation"]["details"]
    assert details["lignes_test_reordonnees_selon_sample_submission"] > 0


def test_id_differents_de_sample_submission_refuses() -> None:
    train = _jeu_propre(60, 0, graine=1)
    test = _jeu_propre(20, 2000, graine=2, avec_cible=False)
    incomplet = test[["id"]].iloc[1:].assign(productivity_score=0)
    with pytest.raises(ValueError, match="mêmes id"):
        preparer(train, test, incomplet)


def test_colonnes_interdites_absentes_des_sorties(tmp_path) -> None:
    train, test = _jeux_sales()
    brut = _ecrire_brut(tmp_path, train, test)
    rapport = executer_pipeline(brut, tmp_path / "processed", tmp_path / "models")

    for nom in ("X_train.csv", "X_validation.csv", "X_test.csv"):
        assert not COLONNES_INTERDITES & set(pd.read_csv(tmp_path / "processed" / nom).columns), nom
    assert not COLONNES_INTERDITES & set(rapport["colonnes_sortie"])
    preprocesseur = joblib.load(tmp_path / "models" / "preprocesseur.joblib")
    assert not COLONNES_INTERDITES & set(preprocesseur.get_feature_names_out())
    # Même si une saisie contient ces colonnes, elles sont ignorées.
    saisie = _jeu_propre(5, 7000, graine=4, avec_cible=False)
    assert COLONNES_INTERDITES <= set(saisie.columns)
    assert not COLONNES_INTERDITES & set(preprocesseur.transform(saisie).columns)


def test_deux_executions_donnent_des_fichiers_identiques(tmp_path) -> None:
    train, test = _jeux_sales()
    brut = _ecrire_brut(tmp_path, train, test)
    prepare, modeles = tmp_path / "processed", tmp_path / "models"

    executer_pipeline(brut, prepare, modeles)
    premiere = _instantane(prepare, modeles)
    executer_pipeline(brut, prepare, modeles)
    seconde = _instantane(prepare, modeles)

    assert sorted(premiere) == sorted(seconde)
    assert "models/preprocesseur.joblib" in premiere
    differents = [nom for nom in premiere if premiere[nom] != seconde[nom]]
    assert differents == []


def test_entrees_non_modifiees_et_ecriture_limitee(tmp_path) -> None:
    train, test = _jeux_sales()
    brut = _ecrire_brut(tmp_path, train, test)
    avant = {p.name: p.read_bytes() for p in brut.iterdir()}

    rapport = executer_pipeline(brut, tmp_path / "processed", tmp_path / "models")

    assert {p.name: p.read_bytes() for p in brut.iterdir()} == avant
    assert (tmp_path / "processed" / "rapport_preparation.json").is_file()
    assert rapport["etapes"]["exploration_validation"]["details"]["sample_submission_memes_id_que_test"]

    # Le préprocesseur rechargé s'applique à une saisie brute, comme le fera l'API.
    preprocesseur = joblib.load(tmp_path / "models" / "preprocesseur.joblib")
    saisie = test.drop(columns=["id", "student_id", "final_grade"]).iloc[[4]]
    assert preprocesseur.transform(saisie).shape == (1, 17)
