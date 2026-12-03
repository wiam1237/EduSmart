"""Explicabilité SHAP du modèle final.

Les tests construisent un modèle et sa référence SHAP sur le petit jeu brut synthétique
de test_model_store.py (dossiers temporaires). Les derniers tests portent sur les
fichiers réellement présents dans models/ ; ils sont ignorés s'ils n'existent pas.
"""

import json

import pytest

pytest.importorskip("sklearn")
pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")
shap = pytest.importorskip("shap")

from src.explainability.shap_explainer import (  # noqa: E402
    NOM_IMPORTANCE,
    NOM_REFERENCE,
    ErreurAdditivite,
    charger_reference,
    executer,
    expliquer_un_etudiant,
    valeurs_shap_lineaires,
    verifier_formule_lineaire,
)
from src.machine_learning.model_store import (  # noqa: E402
    NOM_METADONNEES,
    NOM_MODELE_FICHIER,
    ModeleIncompatible,
    SaisieInvalide,
    charger_metadonnees,
    charger_modele,
    predire_un_etudiant,
)
from src.machine_learning.model_store import executer as executer_modele  # noqa: E402
from src.paths import project_root  # noqa: E402
from test_model_store import SAISIE, VARIABLES, _projet_synthetique  # noqa: E402

TOL = 1e-9


@pytest.fixture(scope="module")
def projet(tmp_path_factory):
    brut, modeles, jeux = _projet_synthetique(tmp_path_factory.mktemp("projet_shap"))
    executer_modele(brut, modeles)
    resultat = executer(brut, modeles)
    return brut, modeles, jeux, resultat


def _saisies_variees(modeles, n=50, graine=0):
    bornes = {v["nom"]: v["bornes_observees_entrainement"] for v in charger_metadonnees(modeles)["variables"]}
    rng = np.random.default_rng(graine)
    return [{nom: float(rng.uniform(b["min"], b["max"])) for nom, b in bornes.items()} for _ in range(n)]


# --- Formule linéaire --------------------------------------------------------------------------


def test_valeurs_shap_egales_a_coefficient_fois_ecart_a_la_moyenne(projet) -> None:
    """Formule recalculée indépendamment : moyennes des lignes d'entraînement brutes, coefficients du modèle."""
    _, modeles, jeux, resultat = projet
    regression = charger_modele(modeles).named_steps["modele"]
    moyennes = jeux.X_entrainement_brut[VARIABLES].mean().to_numpy()
    attendu = (jeux.X_validation_brut[VARIABLES].to_numpy() - moyennes) * regression.coef_

    assert np.allclose(resultat.valeurs_shap_validation.values, attendu, rtol=0, atol=TOL)
    assert np.allclose(valeurs_shap_lineaires(jeux.X_validation_brut[VARIABLES], regression.coef_, moyennes), attendu)
    # Valeur de base = constante + coefficients · moyennes = prédiction moyenne sur la référence.
    base = resultat.reference["valeur_de_base"]
    assert base == pytest.approx(regression.intercept_ + regression.coef_ @ moyennes, abs=TOL)
    assert base == pytest.approx(regression.predict(jeux.X_entrainement_brut[VARIABLES]).mean(), abs=TOL)
    assert resultat.reference["moyennes_reference"] == pytest.approx(dict(zip(VARIABLES, moyennes)), abs=TOL)
    assert resultat.reference["donnees_de_reference"]["lignes"] == len(jeux.X_entrainement_brut)


def test_toute_la_reference_est_utilisee_et_non_un_echantillon(projet) -> None:
    """Un DataFrame passé tel quel à LinearExplainer serait réduit à 100 lignes tirées au hasard."""
    _, _, jeux, resultat = projet
    assert len(jeux.X_entrainement_brut) > 100
    assert len(resultat.explainer.masker.data) == len(jeux.X_entrainement_brut)


def test_verification_detecte_une_reference_differente(projet) -> None:
    _, modeles, _, resultat = projet
    modele = charger_modele(modeles)
    autre_reference = resultat.X_reference + 1.0  # moyennes décalées : SHAP ne colle plus à ces moyennes
    with pytest.raises(ErreurAdditivite):
        verifier_formule_lineaire(resultat.explainer, modele, autre_reference, resultat.X_validation)


# --- Explication individuelle ------------------------------------------------------------------


def test_additivite_et_coherence_avec_predire_un_etudiant(projet) -> None:
    _, modeles, _, _ = projet
    modele = charger_modele(modeles)
    for saisie in [SAISIE, *_saisies_variees(modeles)]:
        explication = expliquer_un_etudiant(saisie, dossier_modeles=modeles)
        somme = sum(c["contribution"] for c in explication["contributions"])
        brut = modele.predict(pd.DataFrame([saisie], columns=VARIABLES))[0]
        assert explication["valeur_de_base"] + somme == pytest.approx(brut, abs=TOL)
        assert explication["score_brut"] == brut
        assert explication["somme_contributions"] == pytest.approx(somme, abs=TOL)
        assert explication["score_predit"] == predire_un_etudiant(saisie, dossier_modeles=modeles)
        assert explication["score_borne"] is False and explication["bornage"]["applique"] is False


def test_contributions_egales_a_la_formule_et_a_shap(projet) -> None:
    _, modeles, _, resultat = projet
    ref = charger_reference(modeles)
    explication = expliquer_un_etudiant(SAISIE, dossier_modeles=modeles)
    shap_direct = resultat.explainer(pd.DataFrame([SAISIE], columns=VARIABLES).astype(float)).values[0]
    for c in explication["contributions"]:
        v = c["variable"]
        assert c["contribution"] == pytest.approx(ref["coefficients"][v] * (SAISIE[v] - ref["moyennes_reference"][v]), abs=TOL)
        assert c["contribution"] == pytest.approx(shap_direct[VARIABLES.index(v)], abs=TOL)
        assert c["valeur_saisie"] == float(SAISIE[v])


def test_signe_des_contributions(projet) -> None:
    _, modeles, _, _ = projet
    ref = charger_reference(modeles)
    for saisie in _saisies_variees(modeles, graine=1):
        for c in expliquer_un_etudiant(saisie, dossier_modeles=modeles)["contributions"]:
            attendu = "augmente" if c["contribution"] > 0 else "diminue" if c["contribution"] < 0 else "neutre"
            assert c["sens"] == attendu
            assert c["sens"] in c["explication"] or attendu == "neutre"
            # Signe = signe du coefficient × signe de l'écart à la moyenne.
            ecart = c["valeur_saisie"] - c["moyenne_reference"]
            assert np.sign(c["contribution"]) == np.sign(ref["coefficients"][c["variable"]]) * np.sign(ecart)

    # Cas lisible : plus d'heures d'étude que la moyenne augmente le score (coefficient positif),
    # plus de téléphone que la moyenne le diminue (coefficient négatif).
    saisie = {**SAISIE, "study_hours_per_day": 9.5, "phone_usage_hours": 11.0}
    par_variable = {c["variable"]: c for c in expliquer_un_etudiant(saisie, dossier_modeles=modeles)["contributions"]}
    assert par_variable["study_hours_per_day"]["sens"] == "augmente"
    assert par_variable["phone_usage_hours"]["sens"] == "diminue"


def test_valeur_egale_a_la_moyenne_est_neutre(projet) -> None:
    _, modeles, _, _ = projet
    ref = charger_reference(modeles)
    saisie = {**SAISIE, "focus_score": ref["moyennes_reference"]["focus_score"]}
    par_variable = {c["variable"]: c for c in expliquer_un_etudiant(saisie, dossier_modeles=modeles)["contributions"]}
    assert par_variable["focus_score"]["contribution"] == 0.0
    assert par_variable["focus_score"]["sens"] == "neutre"


def test_contributions_triees_par_valeur_absolue_decroissante(projet) -> None:
    _, modeles, _, _ = projet
    for saisie in _saisies_variees(modeles, graine=2):
        contributions = expliquer_un_etudiant(saisie, dossier_modeles=modeles)["contributions"]
        absolues = [abs(c["contribution"]) for c in contributions]
        assert absolues == sorted(absolues, reverse=True)
        assert sorted(c["variable"] for c in contributions) == sorted(VARIABLES)


def test_reponse_serialisable_en_json(projet) -> None:
    _, modeles, _, _ = projet
    saisie = {**SAISIE, "stress_level": np.int64(4), "focus_score": np.float32(70)}
    explication = expliquer_un_etudiant(saisie, dossier_modeles=modeles)
    texte = json.dumps(explication, ensure_ascii=False, allow_nan=False)
    assert json.loads(texte) == explication  # aucun type numpy, rien de perdu
    for c in explication["contributions"]:
        assert {"variable", "libelle", "valeur_saisie", "contribution", "sens", "explication"} <= set(c)
        assert c["libelle"] and c["libelle"] != c["variable"]
    assert "causal" in explication["avertissement"]


@pytest.mark.parametrize("modification, champs_en_erreur", [
    (lambda s: s.pop("sleep_hours"), {"sleep_hours"}),
    (lambda s: s.update(study_hours_per_day=25), {"study_hours_per_day"}),
    (lambda s: s.update(age=20), {"age"}),
    (lambda s: s.update(focus_score="70"), {"focus_score"}),
    (lambda s: s.update(focus_score=True), {"focus_score"}),
    (lambda s: s.update(sleep_hours=float("inf")), {"sleep_hours"}),
    (lambda s: s.update(phone_usage_hours=None), {"phone_usage_hours"}),
])
def test_saisie_invalide_refusee(projet, modification, champs_en_erreur) -> None:
    _, modeles, _, _ = projet
    saisie = dict(SAISIE)
    modification(saisie)
    with pytest.raises(SaisieInvalide) as erreur:
        expliquer_un_etudiant(saisie, dossier_modeles=modeles)
    assert set(erreur.value.erreurs) == champs_en_erreur
    with pytest.raises(SaisieInvalide):
        expliquer_un_etudiant(list(SAISIE.values()), dossier_modeles=modeles)


@pytest.mark.parametrize("extreme, score_attendu", [("haut", 100.0), ("bas", 0.0)])
def test_score_borne_signale(projet, extreme, score_attendu) -> None:
    _, modeles, _, _ = projet
    meta = charger_metadonnees(modeles)
    coef = meta["coefficients"]["par_variable"]
    bornes = {v["nom"]: v["bornes_valides"] for v in meta["variables"]}
    vers_haut = extreme == "haut"
    saisie = {n: (b["max"] if (coef[n] > 0) == vers_haut else b["min"]) for n, b in bornes.items()}

    explication = expliquer_un_etudiant(saisie, dossier_modeles=modeles)
    assert explication["score_predit"] == score_attendu == predire_un_etudiant(saisie, dossier_modeles=modeles)
    assert explication["score_borne"] is True and explication["bornage"]["applique"] is True
    assert (explication["score_brut"] > 100) if vers_haut else (explication["score_brut"] < 0)
    # L'additivité porte sur le score brut, avant bornage.
    somme = sum(c["contribution"] for c in explication["contributions"])
    assert explication["valeur_de_base"] + somme == pytest.approx(explication["score_brut"], abs=TOL)
    assert explication["valeur_de_base"] + somme != pytest.approx(score_attendu)
    json.dumps(explication, allow_nan=False)


# --- Fichiers ----------------------------------------------------------------------------------


def test_importance_globale_moyenne_des_valeurs_absolues_sur_la_validation(projet) -> None:
    _, modeles, jeux, resultat = projet
    importance = json.loads((modeles / NOM_IMPORTANCE).read_text(encoding="utf-8"))
    ref = charger_reference(modeles)
    X_val = jeux.X_validation_brut[VARIABLES]
    assert importance["lignes"] == len(X_val)
    lignes = importance["variables"]
    assert [v["rang"] for v in lignes] == list(range(1, len(VARIABLES) + 1))
    valeurs = [v["importance_moyenne_abs"] for v in lignes]
    assert valeurs == sorted(valeurs, reverse=True)
    assert sum(v["part_pourcent"] for v in lignes) == pytest.approx(100.0)
    for v in lignes:
        nom = v["variable"]
        attendu = np.mean(np.abs(ref["coefficients"][nom] * (X_val[nom] - ref["moyennes_reference"][nom])))
        assert v["importance_moyenne_abs"] == pytest.approx(attendu, abs=TOL)
    assert importance == resultat.importance


def test_fichiers_ecrits_dans_models(projet) -> None:
    _, modeles, _, _ = projet
    assert {NOM_REFERENCE, NOM_IMPORTANCE, NOM_MODELE_FICHIER, NOM_METADONNEES} <= {p.name for p in modeles.iterdir()}
    ref = json.loads((modeles / NOM_REFERENCE).read_text(encoding="utf-8"))
    assert ref["fichier_modele"]["sha256"] == charger_metadonnees(modeles)["fichier_modele"]["sha256"]
    assert ref["verification"]["ecarts_maximaux"]["valeurs_shap"] <= TOL


def test_reference_d_un_autre_modele_refusee(tmp_path) -> None:
    brut, modeles, _ = _projet_synthetique(tmp_path)
    executer_modele(brut, modeles)
    with pytest.raises(FileNotFoundError, match="shap_explainer"):
        expliquer_un_etudiant(SAISIE, dossier_modeles=modeles)
    executer(brut, modeles)
    chemin = modeles / NOM_REFERENCE
    ref = json.loads(chemin.read_text(encoding="utf-8"))
    ref["fichier_modele"]["sha256"] = "0" * 64
    chemin.write_text(json.dumps(ref), encoding="utf-8")
    with pytest.raises(ModeleIncompatible, match="empreinte"):
        expliquer_un_etudiant(SAISIE, dossier_modeles=modeles)


def test_l_api_n_a_pas_besoin_de_shap(monkeypatch, projet) -> None:
    """expliquer_un_etudiant n'importe pas shap : l'image de l'API ne l'installe pas."""
    import builtins

    _, modeles, _, _ = projet
    import_original = builtins.__import__

    def import_sans_shap(nom, *args, **kwargs):
        if nom == "shap" or nom.startswith("shap."):
            raise ImportError("shap indisponible")
        return import_original(nom, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_sans_shap)
    assert expliquer_un_etudiant(SAISIE, dossier_modeles=modeles)["contributions"]


# --- Fichiers réellement présents dans models/ ----------------------------------------------------

DOSSIER_PROJET = project_root() / "models"
reference_du_projet = pytest.mark.skipif(
    not (DOSSIER_PROJET / NOM_REFERENCE).is_file() or not (DOSSIER_PROJET / NOM_METADONNEES).is_file(),
    reason="référence SHAP non construite : python -m src.explainability.shap_explainer",
)


@reference_du_projet
def test_reference_du_projet_explique_l_exemple_de_controle() -> None:
    meta = charger_metadonnees(DOSSIER_PROJET)
    exemple = meta["exemple_de_controle"]
    explication = expliquer_un_etudiant(exemple["saisie"])
    assert explication["score_brut"] == exemple["prediction_brute"]
    assert explication["score_predit"] == exemple["score"]
    somme = sum(c["contribution"] for c in explication["contributions"])
    assert explication["valeur_de_base"] + somme == pytest.approx(exemple["prediction_brute"], abs=TOL)
    ref = charger_reference(DOSSIER_PROJET)
    assert ref["donnees_de_reference"]["lignes"] == meta["separation"]["lignes_entrainement"]
    assert ref["verification"]["lignes_controlees"] == meta["separation"]["lignes_validation"]


@reference_du_projet
def test_importance_du_projet_couvre_les_6_variables() -> None:
    importance = json.loads((DOSSIER_PROJET / NOM_IMPORTANCE).read_text(encoding="utf-8"))
    assert sorted(v["variable"] for v in importance["variables"]) == sorted(VARIABLES)
    assert importance["fichier_modele"]["sha256"] == charger_metadonnees(DOSSIER_PROJET)["fichier_modele"]["sha256"]
    assert importance["lignes"] == charger_reference(DOSSIER_PROJET)["verification"]["lignes_controlees"]
