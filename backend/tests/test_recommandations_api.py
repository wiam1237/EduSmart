"""Recommandations dans l'API : prédiction, route par identifiant, simulation « et si… »."""

import pytest
from conftest import necessite_modele

from app.models.prediction import Prediction
from app.services import prediction as service
from src.recommendations.engine import MENTION, recommander_pour

pytestmark = necessite_modele

EXEMPLE = {
    "study_hours_per_day": 4,
    "focus_score": 70,
    "sleep_hours": 7.5,
    "phone_usage_hours": 3,
    "stress_level": 4,
    "attendance_percentage": 85,
}


@pytest.fixture
def alice(creer_compte, entetes):
    creer_compte("alice@edusmart.fr")
    return entetes("alice@edusmart.fr")


@pytest.fixture
def bruno(creer_compte, entetes):
    creer_compte("bruno@edusmart.fr")
    return entetes("bruno@edusmart.fr")


def _predire(client, en_tetes, saisie=EXEMPLE) -> dict:
    reponse = client.post("/api/predictions", json=saisie, headers=en_tetes)
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def _simuler(client, en_tetes, **corps):
    return client.post("/api/recommendations/simulation", json=corps, headers=en_tetes)


# --- Prédiction et route par identifiant ------------------------------------------------------


def test_prediction_renvoie_et_enregistre_les_recommandations(client, alice, session_factory) -> None:
    corps = _predire(client, alice)
    recommandations = corps["recommandations"]
    assert recommandations == recommander_pour(EXEMPLE)
    assert [r["regle"] for r in recommandations["recommandations"]] == [
        "ETUDE_PROGRESSIVE", "CONCENTRATION_SESSIONS", "TELEPHONE_REDUIT"]
    assert recommandations["score_actuel"] == corps["score"]
    assert all(r["mention"] == MENTION for r in recommandations["recommandations"])
    with session_factory() as session:
        assert session.get(Prediction, corps["id"]).recommandations == recommandations


def test_route_recommandations_par_identifiant(client, alice) -> None:
    corps = _predire(client, alice)
    reponse = client.get(f"/api/predictions/{corps['id']}/recommendations", headers=alice)
    assert reponse.status_code == 200
    assert reponse.json() == corps["recommandations"]


def test_route_recommandations_isolee_par_proprietaire(client, alice, bruno, creer_compte, entetes) -> None:
    from app.core.roles import UserRole

    identifiant = _predire(client, alice)["id"]
    creer_compte("admin@edusmart.fr", role=UserRole.ADMIN)
    for en_tetes in (bruno, entetes("admin@edusmart.fr")):
        reponse = client.get(f"/api/predictions/{identifiant}/recommendations", headers=en_tetes)
        assert reponse.status_code == 404
        assert reponse.json() == {"detail": "Prédiction introuvable."}
    assert client.get("/api/predictions/999999/recommendations", headers=alice).status_code == 404
    assert client.get(f"/api/predictions/{identifiant}/recommendations").status_code == 401


def test_ancienne_prediction_sans_recommandations_reste_lisible(client, alice, session_factory) -> None:
    corps = _predire(client, alice)
    with session_factory() as session:  # comme une ligne enregistrée avant la migration 0002
        session.get(Prediction, corps["id"]).recommandations = None
        session.commit()

    lue = client.get(f"/api/predictions/{corps['id']}", headers=alice)
    assert lue.status_code == 200
    assert lue.json()["recommandations"] is None
    assert lue.json()["score"] == corps["score"]
    assert client.get("/api/predictions/me", headers=alice).json()["total"] == 1
    # Même version de modèle : recalculées à partir de la saisie et de l'explication enregistrées.
    recalculees = client.get(f"/api/predictions/{corps['id']}/recommendations", headers=alice)
    assert recalculees.status_code == 200
    assert recalculees.json() == corps["recommandations"]


def test_ancienne_prediction_d_un_autre_modele_409(client, alice, session_factory) -> None:
    corps = _predire(client, alice)
    with session_factory() as session:
        ancienne = session.get(Prediction, corps["id"])
        ancienne.recommandations, ancienne.version_modele = None, "0" * 64
        session.commit()
    reponse = client.get(f"/api/predictions/{corps['id']}/recommendations", headers=alice)
    assert reponse.status_code == 409
    assert "autre version du modèle" in reponse.json()["detail"]
    assert client.get(f"/api/predictions/{corps['id']}", headers=alice).status_code == 200


def test_etudiant_optimal_message_positif(client, alice) -> None:
    optimal = {"study_hours_per_day": 6, "focus_score": 80, "sleep_hours": 8,
               "phone_usage_hours": 2, "stress_level": 3, "attendance_percentage": 90}
    recommandations = _predire(client, alice, optimal)["recommandations"]
    assert recommandations["recommandations"] == []
    assert recommandations["message"].startswith("Bravo")


# --- Simulation ------------------------------------------------------------------------------------


def test_simulation_depuis_une_prediction(client, alice, session_factory) -> None:
    corps = _predire(client, alice)
    reponse = _simuler(client, alice, prediction_id=corps["id"], modifications={"sleep_hours": 8, "phone_usage_hours": 2})
    assert reponse.status_code == 200
    simulation = reponse.json()

    from src.machine_learning.model_store import predire_un_etudiant

    attendu = predire_un_etudiant({**EXEMPLE, "sleep_hours": 8, "phone_usage_hours": 2})
    assert simulation["score_initial"] == corps["score"]
    assert simulation["score_simule"] == attendu
    assert simulation["ecart"] == round(attendu - corps["score"], 2)
    assert [v["variable"] for v in simulation["variations"]] == ["phone_usage_hours", "sleep_hours"]
    coefficients = service.obtenir_modele().metadonnees["coefficients"]["par_variable"]
    for v in simulation["variations"]:
        assert v["effet_estime"] == pytest.approx(coefficients[v["variable"]] * (v["valeur_simulee"] - v["valeur_initiale"]))
    assert simulation["avertissements"] == []
    assert simulation["mention"] == MENTION
    with session_factory() as session:  # rien n'est enregistré
        assert session.query(Prediction).count() == 1


def test_simulation_des_recommandations_redonne_le_score_simule(client, alice) -> None:
    corps = _predire(client, alice)
    cibles = {r["variable"]: r["valeur_cible"] for r in corps["recommandations"]["recommandations"]}
    simulation = _simuler(client, alice, prediction_id=corps["id"], modifications=cibles).json()
    assert simulation["score_simule"] == corps["recommandations"]["score_simule"]


def test_simulation_depuis_une_saisie_et_sans_modification(client, alice) -> None:
    simulation = _simuler(client, alice, base=EXEMPLE, modifications={}).json()
    assert simulation["prediction_id"] is None
    assert simulation["score_simule"] == simulation["score_initial"]
    assert simulation["ecart"] == 0 and simulation["variations"] == []


def test_simulation_signale_les_valeurs_hors_plage_saine(client, alice) -> None:
    simulation = _simuler(client, alice, base=EXEMPLE,
                          modifications={"sleep_hours": 10, "study_hours_per_day": 9, "phone_usage_hours": 6}).json()
    assert simulation["ecart"] > 0  # le modèle linéaire y gagne…
    assert len(simulation["avertissements"]) == 3  # …mais ce n'est pas présenté comme un objectif


def test_simulation_isolee_par_proprietaire(client, alice, bruno) -> None:
    identifiant = _predire(client, alice)["id"]
    reponse = _simuler(client, bruno, prediction_id=identifiant, modifications={"sleep_hours": 8})
    assert reponse.status_code == 404


def test_simulation_saisie_invalide_422_par_champ(client, alice) -> None:
    identifiant = _predire(client, alice)["id"]
    reponse = _simuler(client, alice, prediction_id=identifiant,
                       modifications={"sleep_hours": 30, "focus_score": "beaucoup", "humeur": 2})
    assert reponse.status_code == 422
    erreurs = {tuple(e["loc"]): e["msg"] for e in reponse.json()["detail"]}
    assert set(erreurs) == {("body", "modifications", "sleep_hours"), ("body", "modifications", "focus_score"),
                            ("body", "modifications", "humeur")}
    assert "beaucoup" not in reponse.text

    base = _simuler(client, alice, base={**EXEMPLE, "stress_level": 0})
    assert base.status_code == 422
    assert [e["loc"] for e in base.json()["detail"]] == [["body", "base", "stress_level"]]
    incomplete = _simuler(client, alice, base={"sleep_hours": 7})
    assert incomplete.status_code == 422
    assert len(incomplete.json()["detail"]) == 5


@pytest.mark.parametrize("corps", [{}, {"modifications": {"sleep_hours": 8}},
                                   {"prediction_id": 1, "base": EXEMPLE}, {"base": EXEMPLE, "autre": 1}])
def test_simulation_corps_mal_forme_422(client, alice, corps) -> None:
    reponse = client.post("/api/recommendations/simulation", json=corps, headers=alice)
    assert reponse.status_code == 422


def test_simulation_sans_jeton_401(client) -> None:
    assert client.post("/api/recommendations/simulation", json={"base": EXEMPLE}).status_code == 401


def test_simulation_modele_indisponible_503(client, alice, monkeypatch) -> None:
    monkeypatch.setattr(service, "_modele", None)
    monkeypatch.setattr(service, "_erreur", "Aucun modèle entraîné : le dossier models est vide ou absent.")
    assert _simuler(client, alice, base=EXEMPLE).status_code == 503
