"""Moteur de recommandations (src/recommendations/engine.py)."""

import json
import math
import random
import subprocess
import sys

import pytest
from conftest import ROOT, necessite_modele

from src.recommendations import engine
from src.recommendations.engine import (
    ETUDIANT_EXEMPLE,
    MENTION,
    MESSAGE_OPTIMAL,
    recommander,
    recommander_pour,
    valeurs_hors_plage_saine,
)

# Coefficients arrondis du modèle final : le moteur pur se teste sans fichiers.
COEFFICIENTS = {
    "study_hours_per_day": 4.3164,
    "focus_score": 0.3237,
    "sleep_hours": 2.6977,
    "phone_usage_hours": -1.6186,
    "stress_level": -1.0791,
    "attendance_percentage": 0.1619,
}
MOYENNES = {
    "study_hours_per_day": 5.27,
    "focus_score": 64.52,
    "sleep_hours": 6.54,
    "phone_usage_hours": 6.24,
    "stress_level": 5.46,
    "attendance_percentage": 69.78,
}
BASE = 50.34
OPTIMAL = {"study_hours_per_day": 6, "focus_score": 80, "sleep_hours": 8,
           "phone_usage_hours": 2, "stress_level": 3, "attendance_percentage": 90}
BORNES = {"study_hours_per_day": (0, 24), "focus_score": (0, 100), "sleep_hours": (0, 24),
          "phone_usage_hours": (0, 24), "stress_level": (1, 10), "attendance_percentage": (0, 100)}


def explication(saisie: dict) -> dict:
    """Explication SHAP linéaire, comme expliquer_un_etudiant (coefficient × (valeur − moyenne))."""
    return {
        "valeur_de_base": BASE,
        "contributions": [
            {"variable": v, "libelle": v, "unite": "", "contribution": COEFFICIENTS[v] * (float(x) - MOYENNES[v])}
            for v, x in saisie.items()
        ],
    }


def reco(saisie: dict, **options) -> dict:
    return recommander(saisie, explication(saisie), COEFFICIENTS, **options)


def saisies_aleatoires(nombre: int = 2000):
    hasard = random.Random(42)
    for _ in range(nombre):
        yield {v: round(hasard.uniform(*b), 2) for v, b in BORNES.items()}


def test_etudiant_exemple() -> None:
    resultat = reco(ETUDIANT_EXEMPLE)
    regles = [r["regle"] for r in resultat["recommandations"]]
    assert regles == ["ETUDE_PROGRESSIVE", "CONCENTRATION_SESSIONS", "TELEPHONE_REDUIT"]
    cibles = {r["variable"]: r["valeur_cible"] for r in resultat["recommandations"]}
    assert cibles == {"study_hours_per_day": 5.0, "focus_score": 80.0, "phone_usage_hours": 2.0}


def test_gain_egal_coefficient_fois_ecart() -> None:
    for saisie in list(saisies_aleatoires(300)) + [ETUDIANT_EXEMPLE]:
        for r in reco(saisie)["recommandations"]:
            attendu = COEFFICIENTS[r["variable"]] * (r["valeur_cible"] - r["valeur_actuelle"])
            assert r["gain_estime"] == pytest.approx(attendu, abs=1e-12)
            assert r["gain_estime"] >= engine.GAIN_MINIMUM


def test_score_simule_est_la_somme_des_gains_bornee() -> None:
    for saisie in saisies_aleatoires(300):
        resultat = reco(saisie)
        gains = sum(r["gain_estime"] for r in resultat["recommandations"])
        assert resultat["score_brut_simule"] == pytest.approx(resultat["score_brut_actuel"] + gains)
        attendu = round(min(max(resultat["score_brut_actuel"] + gains, 0), 100), 2)
        assert resultat["score_simule"] == attendu
        assert 0 <= resultat["score_simule"] <= 100
        assert resultat["score_simule"] >= resultat["score_actuel"]


def test_tri_par_gain_et_maximum_trois() -> None:
    for saisie in saisies_aleatoires(500):
        recommandations = reco(saisie)["recommandations"]
        assert len(recommandations) <= 3
        gains = [r["gain_estime"] for r in recommandations]
        assert gains == sorted(gains, reverse=True)
        assert len({r["variable"] for r in recommandations}) == len(recommandations)
    assert len(reco(ETUDIANT_EXEMPLE, nombre_max=6)["recommandations"]) == 6


def test_aucune_cible_hors_plage_saine() -> None:
    for saisie in saisies_aleatoires():
        for r in reco(saisie, nombre_max=6)["recommandations"]:
            cible, actuelle = r["valeur_cible"], r["valeur_actuelle"]
            if r["variable"] == "sleep_hours":
                assert cible <= engine.SOMMEIL_MAX_SAIN  # jamais plus de 9 h
                assert cible <= engine.SOMMEIL_OBJECTIF
            elif r["variable"] == "study_hours_per_day":
                assert cible <= engine.ETUDE_MAX_RAISONNABLE
            elif r["variable"] == "phone_usage_hours":
                assert cible >= engine.TELEPHONE_OBJECTIF
            elif r["variable"] == "stress_level":
                assert cible >= engine.STRESS_OBJECTIF
            elif r["variable"] == "focus_score":
                assert cible <= engine.CONCENTRATION_OBJECTIF
            else:
                assert cible <= engine.PRESENCE_OBJECTIF
            regle = engine.REGLES_PAR_VARIABLE[r["variable"]]
            assert 0 < abs(cible - actuelle) <= regle.pas_max + 1e-9


def test_sommeil_jamais_au_dela_de_9_h_meme_si_le_modele_y_gagne() -> None:
    for sommeil in (6.5, 8.5, 9, 9.5, 12):
        resultat = reco({**OPTIMAL, "sleep_hours": sommeil}, nombre_max=6)
        assert all(r["variable"] != "sleep_hours" or r["valeur_cible"] <= 9 for r in resultat["recommandations"])
    assert [r for r in reco({**OPTIMAL, "sleep_hours": 10})["recommandations"]] == []


def test_somme_des_heures_au_plus_24() -> None:
    heures = engine.VARIABLES_HEURES
    for saisie in saisies_aleatoires():
        resultat = reco(saisie, nombre_max=6)
        etat = dict(saisie)
        for r in resultat["recommandations"]:
            etat[r["variable"]] = r["valeur_cible"]
        total_initial = sum(saisie[h] for h in heures)
        total = sum(etat[h] for h in heures)
        assert resultat["heures_recommandees"] == pytest.approx(total)
        # Jamais de hausse d'heures qui ferait dépasser 24 h ; si la saisie dépasse déjà, le total ne monte pas.
        assert total <= max(24, total_initial) + 1e-9
        if total_initial <= 24:
            assert total <= 24 + 1e-9


def test_la_baisse_du_telephone_libere_la_place_d_une_hausse() -> None:
    saisie = {**OPTIMAL, "study_hours_per_day": 5, "sleep_hours": 7, "phone_usage_hours": 12}
    resultat = reco(saisie)
    cibles = {r["variable"]: r["valeur_cible"] for r in resultat["recommandations"]}
    assert cibles == {"phone_usage_hours": 10, "study_hours_per_day": 6, "sleep_hours": 8}
    assert resultat["heures_recommandees"] == 24


def test_etudiant_deja_optimal() -> None:
    resultat = reco(OPTIMAL)
    assert resultat["recommandations"] == []
    assert resultat["message"] == MESSAGE_OPTIMAL
    assert "Bravo" in resultat["message"]
    assert resultat["score_simule"] == resultat["score_actuel"]
    assert resultat["gain_total_estime"] == 0


def test_contenu_de_chaque_recommandation() -> None:
    resultat = reco(ETUDIANT_EXEMPLE)
    for r in resultat["recommandations"]:
        assert set(r) == {"regle", "variable", "libelle", "unite", "valeur_actuelle", "valeur_cible", "ecart",
                          "contribution_shap_actuelle", "raison", "gain_estime", "priorite", "titre",
                          "conseil", "mention"}
        assert r["regle"] in {regle.identifiant for regle in engine.REGLES}
        assert r["priorite"] in {"haute", "moyenne", "basse"}
        assert r["titre"] and len(r["conseil"]) > 40
        assert "estimation statistique, pas une garantie" in r["mention"]
        assert r["mention"] == MENTION
    assert "estimation" in resultat["avertissement"]


def test_raison_suit_le_signe_de_la_contribution_shap() -> None:
    saisie = {**OPTIMAL, "sleep_hours": 5, "study_hours_per_day": 5.5}  # sommeil sous la moyenne, étude au-dessus
    raisons = {r["variable"]: r for r in reco(saisie)["recommandations"]}
    assert raisons["sleep_hours"]["contribution_shap_actuelle"] < 0
    assert "fait baisser" in raisons["sleep_hours"]["raison"]
    assert raisons["study_hours_per_day"]["contribution_shap_actuelle"] > 0
    assert "peut encore progresser" in raisons["study_hours_per_day"]["raison"]


def test_stress_eleve_oriente_vers_le_service_d_accompagnement() -> None:
    eleve = {r["variable"]: r for r in reco({**OPTIMAL, "stress_level": 9})["recommandations"]}
    modere = {r["variable"]: r for r in reco({**OPTIMAL, "stress_level": 5})["recommandations"]}
    assert "service d'accompagnement" in eleve["stress_level"]["conseil"]
    assert "service d'accompagnement" not in modere["stress_level"]["conseil"]
    for mot in ("médicament", "traitement", "diagnostic", "thérapie"):
        assert mot not in eleve["stress_level"]["conseil"].lower()


def test_serialisation_json() -> None:
    resultat = reco(ETUDIANT_EXEMPLE)
    assert json.loads(json.dumps(resultat, ensure_ascii=False)) == resultat
    assert all(math.isfinite(r["gain_estime"]) for r in resultat["recommandations"])


def test_valeurs_hors_plage_saine() -> None:
    assert valeurs_hors_plage_saine(OPTIMAL) == []
    messages = valeurs_hors_plage_saine({**OPTIMAL, "sleep_hours": 10, "study_hours_per_day": 8, "phone_usage_hours": 7})
    assert len(messages) == 3
    assert any("9 h de sommeil" in m for m in messages)
    assert any("24 h" in m for m in messages)


@necessite_modele
def test_avec_le_vrai_modele_le_score_simule_est_celui_du_modele() -> None:
    """Le score simulé est exactement la prédiction du modèle sur la saisie modifiée."""
    from src.machine_learning.model_store import predire_un_etudiant

    resultat = recommander_pour(ETUDIANT_EXEMPLE)
    modifiee = dict(ETUDIANT_EXEMPLE)
    for r in resultat["recommandations"]:
        modifiee[r["variable"]] = r["valeur_cible"]
    assert resultat["score_actuel"] == predire_un_etudiant(ETUDIANT_EXEMPLE)
    assert resultat["score_simule"] == predire_un_etudiant(modifiee)
    assert [r["regle"] for r in resultat["recommandations"]] == [
        "ETUDE_PROGRESSIVE", "CONCENTRATION_SESSIONS", "TELEPHONE_REDUIT"]


@necessite_modele
def test_saisie_invalide_refusee() -> None:
    from src.machine_learning.model_store import SaisieInvalide

    with pytest.raises(SaisieInvalide) as erreur:
        recommander_pour({**ETUDIANT_EXEMPLE, "sleep_hours": 30})
    assert set(erreur.value.erreurs) == {"sleep_hours"}


@necessite_modele
def test_demonstration_en_ligne_de_commande() -> None:
    resultat = subprocess.run([sys.executable, "-m", "src.recommendations.engine", "--json"], cwd=ROOT,
                              capture_output=True, timeout=120, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    assert resultat.returncode == 0, resultat.stderr.decode("utf-8", "replace")
    sortie = json.loads(resultat.stdout.decode("utf-8"))
    assert len(sortie["recommandations"]) == 3


@necessite_modele
def test_moteur_sans_shap_ni_xgboost() -> None:
    script = (
        "import sys\n"
        "class Bloque:\n"
        "    def find_spec(self, nom, chemin=None, cible=None):\n"
        "        if nom.split('.')[0] in ('shap', 'xgboost'):\n"
        "            raise ImportError(nom + ' interdit')\n"
        "sys.meta_path.insert(0, Bloque())\n"
        "from src.recommendations.engine import recommander_pour, ETUDIANT_EXEMPLE\n"
        "print(len(recommander_pour(ETUDIANT_EXEMPLE)['recommandations']))\n"
    )
    resultat = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert resultat.returncode == 0, resultat.stderr
    assert resultat.stdout.strip() == "3"
