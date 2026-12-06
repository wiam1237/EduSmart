"""Parcours complet d'un étudiant, uniquement par l'API (comme le fera le frontend).

inscription → connexion → schéma → prédiction → recommandations → simulation → historique
→ tableau de bord → suppression du compte.
"""

from conftest import necessite_donnees, necessite_modele

from app.models.prediction import Prediction
from app.models.utilisateur import Utilisateur


@necessite_modele
@necessite_donnees
def test_parcours_complet_etudiant(client, session_factory) -> None:
    # 1. Inscription et connexion.
    inscription = client.post("/api/auth/register", json={
        "email": "Parcours@EduSmart.fr", "mot_de_passe": "parcours-solide-1", "nom_complet": "Étudiante Parcours"})
    assert inscription.status_code == 201
    assert inscription.json()["role"] == "etudiant"
    connexion = client.post("/api/auth/login", data={"username": "parcours@edusmart.fr", "password": "parcours-solide-1"})
    assert connexion.status_code == 200
    h = {"Authorization": f"Bearer {connexion.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=h).json()["email"] == "parcours@edusmart.fr"

    # 2. Schéma du formulaire, puis saisie construite à partir de lui.
    schema = client.get("/api/predictions/schema", headers=h).json()
    saisie = {c["nom"]: c["valeur_par_defaut"] for c in schema["champs"]}
    saisie.update({"study_hours_per_day": 4, "focus_score": 70, "sleep_hours": 7.5,
                   "phone_usage_hours": 3, "stress_level": 4, "attendance_percentage": 85})
    for champ in schema["champs"]:
        assert champ["minimum"] <= saisie[champ["nom"]] <= champ["maximum"]

    # 3. Prédiction expliquée, avec ses recommandations.
    prediction = client.post("/api/predictions", json=saisie, headers=h)
    assert prediction.status_code == 201
    p = prediction.json()
    assert p["score"] == 58.51 and p["niveau"]["code"] == "moyen"
    assert len(p["explication"]["contributions"]) == 6
    assert len(p["recommandations"]["recommandations"]) == 3

    # 4. Recommandations par identifiant.
    recommandations = client.get(f"/api/predictions/{p['id']}/recommendations", headers=h).json()
    assert recommandations == p["recommandations"]

    # 5. Simulation des recommandations : redonne le score simulé, sans enregistrer.
    cibles = {r["variable"]: r["valeur_cible"] for r in recommandations["recommandations"]}
    simulation = client.post("/api/recommendations/simulation",
                             json={"prediction_id": p["id"], "modifications": cibles}, headers=h).json()
    assert simulation["score_simule"] == recommandations["score_simule"] == 67.68
    assert simulation["niveau_simule"]["code"] == "eleve"

    # 6. Deuxième prédiction (habitudes appliquées), puis historique.
    seconde = client.post("/api/predictions", json={**saisie, **cibles}, headers=h).json()
    assert seconde["score"] == simulation["score_simule"]
    historique = client.get("/api/predictions/me", headers=h).json()
    assert historique["total"] == 2
    assert {e["id"] for e in historique["elements"]} == {p["id"], seconde["id"]}

    # 7. Tableau de bord : jeu Kaggle et statistiques personnelles, séparés.
    indicateurs = client.get("/api/dashboard/indicators", headers=h).json()
    assert indicateurs["source"]["type"] == "jeu_kaggle"
    assert client.get("/api/dashboard/shap-global", headers=h).json()["source"]["type"] == "jeu_kaggle"
    personnel = client.get("/api/dashboard/me", headers=h).json()
    assert personnel["source"]["type"] == "historique_personnel"
    assert personnel["nombre_predictions"] == 2
    assert personnel["score_moyen"] == round((58.51 + 67.68) / 2, 2)

    # 8. Suppression du compte : le compte et ses prédictions disparaissent, le jeton ne vaut plus rien.
    assert client.delete("/api/users/me", headers=h).status_code == 204
    assert client.get("/api/predictions/me", headers=h).status_code == 401
    with session_factory() as session:
        assert session.query(Utilisateur).count() == 0
        assert session.query(Prediction).count() == 0
