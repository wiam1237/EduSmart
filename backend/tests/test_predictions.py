"""Route POST /api/predictions et schéma du formulaire, avec le vrai modèle de models/.

Ignorés si models/ n'a pas été généré (voir ``necessite_modele`` dans conftest.py).
"""

import math
import subprocess
import sys

import pytest
from conftest import ROOT, necessite_modele

from app.core.roles import UserRole
from app.models.prediction import VARIABLES_SAISIES, Prediction
from app.services import prediction as service

pytestmark = necessite_modele

SAISIE = {
    "study_hours_per_day": 5.5,
    "focus_score": 70,
    "sleep_hours": 7,
    "phone_usage_hours": 4,
    "stress_level": 5,
    "attendance_percentage": 85,
}
# Bornes valides extrêmes : le modèle linéaire sort de l'échelle [0 ; 100].
SAISIE_TRES_HAUTE = {**SAISIE, "study_hours_per_day": 24, "focus_score": 100, "sleep_hours": 24,
                     "phone_usage_hours": 0, "stress_level": 1, "attendance_percentage": 100}
SAISIE_TRES_BASSE = {**SAISIE, "study_hours_per_day": 0, "focus_score": 0, "sleep_hours": 0,
                     "phone_usage_hours": 24, "stress_level": 10, "attendance_percentage": 0}


@pytest.fixture
def etudiant(creer_compte, entetes):
    creer_compte("etudiant@edusmart.fr")
    return entetes("etudiant@edusmart.fr")


def _erreurs(reponse) -> dict[str, str]:
    assert reponse.status_code == 422, reponse.text
    return {"/".join(map(str, e["loc"][1:])) or "body": e["msg"] for e in reponse.json()["detail"]}


def test_prediction_valide_enregistree(client, etudiant, session_factory) -> None:
    reponse = client.post("/api/predictions", json=SAISIE, headers=etudiant)
    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()

    attendu = service.obtenir_modele()
    from src.machine_learning.model_store import predire_un_etudiant

    assert corps["score"] == predire_un_etudiant(SAISIE, attendu.dossier_modeles) == 60.93
    assert corps["niveau"]["code"] == "eleve"
    assert corps["niveau"]["seuils"] == {"faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0}
    assert corps["saisie"] == {k: float(v) for k, v in SAISIE.items()}
    assert corps["version_modele"] == attendu.version
    assert "estimation" in corps["avertissement"]
    assert corps["explication"]["avertissement"]

    with session_factory() as session:
        enregistree = session.get(Prediction, corps["id"])
        assert enregistree is not None
        assert enregistree.saisie == corps["saisie"]
        assert enregistree.score == corps["score"]
        assert enregistree.score_brut == corps["score_brut"]
        assert enregistree.explication["contributions"] == corps["explication"]["contributions"]
        assert enregistree.version_modele == attendu.version


def test_explication_shap_additive_et_triee(client, etudiant) -> None:
    corps = client.post("/api/predictions", json=SAISIE, headers=etudiant).json()
    explication = corps["explication"]
    contributions = explication["contributions"]

    assert {c["variable"] for c in contributions} == set(VARIABLES_SAISIES)
    somme = sum(c["contribution"] for c in contributions)
    assert math.isclose(explication["valeur_de_base"] + somme, corps["score_brut"], abs_tol=1e-9)
    assert math.isclose(explication["somme_contributions"], somme, abs_tol=1e-9)
    absolues = [abs(c["contribution"]) for c in contributions]
    assert absolues == sorted(absolues, reverse=True)
    for c in contributions:
        assert c["sens"] == ("augmente" if c["contribution"] > 0 else "diminue" if c["contribution"] < 0 else "neutre")
        assert c["libelle"] and c["explication"]


@pytest.mark.parametrize(("saisie", "score", "niveau"), [(SAISIE_TRES_HAUTE, 100.0, "eleve"), (SAISIE_TRES_BASSE, 0.0, "faible")])
def test_score_borne_a_l_echelle(client, etudiant, saisie, score, niveau) -> None:
    corps = client.post("/api/predictions", json=saisie, headers=etudiant).json()
    assert corps["score"] == score
    assert corps["score_borne"] is True
    assert (corps["score_brut"] > 100) if score == 100 else (corps["score_brut"] < 0)
    assert corps["niveau"]["code"] == niveau
    assert corps["explication"]["bornage"]["applique"] is True
    assert corps["explication"]["bornage"]["message"]
    # Les contributions expliquent le score brut, pas le score borné.
    somme = sum(c["contribution"] for c in corps["explication"]["contributions"])
    assert math.isclose(corps["explication"]["valeur_de_base"] + somme, corps["score_brut"], abs_tol=1e-9)


@pytest.mark.parametrize(("score", "niveau"), [(0, "faible"), (39.99, "faible"), (40, "moyen"), (59.99, "moyen"), (60, "eleve"), (100, "eleve")])
def test_niveaux_aux_seuils_de_indicators(score, niveau) -> None:
    assert service.niveau_du_score(score)["code"] == niveau


def test_saisie_invalide_un_message_par_champ(client, etudiant, session_factory) -> None:
    saisie = {**SAISIE, "study_hours_per_day": -1, "focus_score": "beaucoup", "sleep_hours": None,
              "stress_level": True, "attendance_percentage": 100.5, "humeur": 3}
    del saisie["phone_usage_hours"]
    erreurs = _erreurs(client.post("/api/predictions", json=saisie, headers=etudiant))

    assert set(erreurs) == {"study_hours_per_day", "focus_score", "sleep_hours", "stress_level",
                            "attendance_percentage", "phone_usage_hours", "humeur"}
    assert "hors des bornes [0 ; 24]" in erreurs["study_hours_per_day"]
    assert "hors des bornes [0 ; 100]" in erreurs["attendance_percentage"]
    assert "valeur numérique attendue" in erreurs["focus_score"]
    assert "valeur numérique attendue" in erreurs["sleep_hours"]
    assert "valeur numérique attendue" in erreurs["stress_level"]
    assert erreurs["phone_usage_hours"] == "champ manquant"
    assert erreurs["humeur"].startswith("champ inconnu")
    with session_factory() as session:
        assert session.query(Prediction).count() == 0


def test_saisie_invalide_ne_renvoie_pas_les_valeurs(client, etudiant) -> None:
    reponse = client.post("/api/predictions", json={**SAISIE, "focus_score": "secret-123"}, headers=etudiant)
    assert reponse.status_code == 422
    assert "secret-123" not in reponse.text


@pytest.mark.parametrize("champ", VARIABLES_SAISIES)
def test_chaque_champ_manquant_signale(client, etudiant, champ) -> None:
    saisie = {k: v for k, v in SAISIE.items() if k != champ}
    assert _erreurs(client.post("/api/predictions", json=saisie, headers=etudiant)) == {champ: "champ manquant"}


def test_corps_qui_n_est_pas_un_objet(client, etudiant) -> None:
    reponse = client.post("/api/predictions", json=[1, 2, 3], headers=etudiant)
    assert reponse.status_code == 422


def test_bornes_incluses(client, etudiant) -> None:
    saisie = {**SAISIE, "stress_level": 10, "attendance_percentage": 0, "sleep_hours": 24}
    assert client.post("/api/predictions", json=saisie, headers=etudiant).status_code == 201


def test_administrateur_peut_predire(client, creer_compte, entetes) -> None:
    creer_compte("admin@edusmart.fr", role=UserRole.ADMIN)
    reponse = client.post("/api/predictions", json=SAISIE, headers=entetes("admin@edusmart.fr"))
    assert reponse.status_code == 201


def test_sans_jeton_401(client) -> None:
    assert client.post("/api/predictions", json=SAISIE).status_code == 401
    assert client.get("/api/predictions/schema").status_code == 401


def test_compte_desactive_403(client, creer_compte, entetes, session_factory) -> None:
    compte = creer_compte("inactif@edusmart.fr")
    en_tetes = entetes("inactif@edusmart.fr")
    from app.models.utilisateur import Utilisateur

    with session_factory() as session:
        session.get(Utilisateur, compte.id).actif = False
        session.commit()
    assert client.post("/api/predictions", json=SAISIE, headers=en_tetes).status_code == 403


def test_schema_du_formulaire(client, etudiant) -> None:
    reponse = client.get("/api/predictions/schema", headers=etudiant)
    assert reponse.status_code == 200
    corps = reponse.json()
    metadonnees = service.obtenir_modele().metadonnees

    assert [c["nom"] for c in corps["champs"]] == list(VARIABLES_SAISIES)
    for champ, variable in zip(corps["champs"], metadonnees["variables"]):
        assert champ["libelle"] and champ["unite"]
        assert champ["type"] == "number"
        assert (champ["minimum"], champ["maximum"]) == (variable["bornes_valides"]["min"], variable["bornes_valides"]["max"])
        assert champ["minimum_observe"] <= champ["valeur_par_defaut"] <= champ["maximum_observe"]
    libelles = {c["nom"]: c["libelle"] for c in corps["champs"]}
    assert libelles["sleep_hours"] == "Heures de sommeil"
    assert corps["score"] == {"minimum": 0.0, "maximum": 100.0, "decimales": 2}
    assert corps["niveaux"] == {"faible_si_inferieur_a": 40.0, "eleve_a_partir_de": 60.0}
    assert corps["version_modele"] == service.obtenir_modele().version


def test_modele_indisponible_503(client, etudiant, monkeypatch) -> None:
    monkeypatch.setattr(service, "_modele", None)
    monkeypatch.setattr(service, "_erreur", "Aucun modèle entraîné : le dossier models est vide ou absent.")
    for reponse in (client.post("/api/predictions", json=SAISIE, headers=etudiant),
                    client.get("/api/predictions/schema", headers=etudiant)):
        assert reponse.status_code == 503
        assert "vide ou absent" in reponse.json()["detail"]
    assert client.get("/api/health").json()["modele"] == "down"


def test_api_n_a_besoin_ni_de_shap_ni_de_xgboost() -> None:
    """L'image Docker n'installe ni shap ni xgboost : le code utilisé par l'API doit s'en passer."""
    script = (
        "import sys\n"
        "class Bloque:\n"
        "    def find_spec(self, nom, chemin=None, cible=None):\n"
        "        if nom.split('.')[0] in ('shap', 'xgboost'):\n"
        "            raise ImportError(nom + ' interdit')\n"
        "sys.meta_path.insert(0, Bloque())\n"
        "from app.services import prediction\n"
        "prediction.initialiser()\n"
        "assert prediction.etat_modele() == 'up', 'modèle non chargé'\n"
        "print('ok')\n"
    )
    resultat = subprocess.run([sys.executable, "-c", script], cwd=ROOT / "backend",
                              capture_output=True, text=True, timeout=120)
    assert resultat.returncode == 0, resultat.stderr
    assert resultat.stdout.strip().endswith("ok")
