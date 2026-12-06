"""Mise à jour des données par l'administrateur : import d'un train.csv, validation, trace, recalcul."""

import hashlib
import io

import pytest
from conftest import ROOT, necessite_donnees

from app.core.config import settings
from app.core.roles import UserRole
from app.models.import_donnees import ImportDonnees
from app.services import indicateurs, jeux_donnees

BRUT = ROOT / "data" / "raw"
necessite_brut = pytest.mark.skipif(
    not all((BRUT / nom).is_file() for nom in ("train.csv", "test.csv", "sample_submission.csv")),
    reason="data/raw incomplet (train.csv, test.csv, sample_submission.csv)",
)
pytestmark = necessite_brut
ROUTE = "/api/admin/dataset"


def _empreinte(chemin) -> str:
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def lignes_brutes() -> list[str]:
    return (BRUT / "train.csv").read_text(encoding="utf-8").splitlines()


@pytest.fixture
def csv_valide(lignes_brutes):
    """train.csv de n lignes tirées du vrai fichier (même format)."""

    def _csv(n: int = 300) -> list[str]:
        return list(lignes_brutes[: n + 1])

    return _csv


def _octets(lignes: list[str]) -> bytes:
    return ("\n".join(lignes) + "\n").encode("utf-8")


def _modifier(lignes: list[str], ligne_fichier: int, colonne: str, valeur: str) -> None:
    """Remplace une cellule ; ``ligne_fichier`` est le numéro de ligne du fichier (en-tête = 1)."""
    entete = lignes[0].split(",")
    cellules = lignes[ligne_fichier - 1].split(",")
    cellules[entete.index(colonne)] = valeur
    lignes[ligne_fichier - 1] = ",".join(cellules)


@pytest.fixture
def imports(tmp_path, monkeypatch):
    """Dossier d'imports temporaire ; le cache des indicateurs est restauré après le test."""
    dossier = tmp_path / "imports"
    monkeypatch.setattr(settings, "data_imports_dir", str(dossier))
    sauvegarde = (indicateurs._indicateurs, indicateurs._erreur)
    yield dossier
    indicateurs._indicateurs, indicateurs._erreur = sauvegarde


@pytest.fixture
def admin(creer_compte, entetes):
    creer_compte("admin@exemple.fr", role=UserRole.ADMIN)
    return entetes("admin@exemple.fr")


def _envoyer(client, entetes, contenu: bytes, nom: str = "train.csv"):
    return client.post(ROUTE, headers=entetes, files={"fichier": (nom, io.BytesIO(contenu), "text/csv")})


# --- Import valide ---------------------------------------------------------------------------


def test_import_valide_stocke_a_part_sans_toucher_data_raw(client, admin, imports, csv_valide, session_factory) -> None:
    avant = _empreinte(BRUT / "train.csv")
    contenu = _octets(csv_valide(300))
    reponse = _envoyer(client, admin, contenu, nom="mon_jeu.csv")
    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert corps["statut"] == "valide" and corps["rapport"]["valide"] is True
    assert corps["lignes"] == 300 and corps["rapport"]["erreurs"] == []
    assert corps["nom_fichier"] == "mon_jeu.csv"
    assert corps["administrateur_email"] == "admin@exemple.fr"
    assert corps["sha256"] == hashlib.sha256(contenu).hexdigest()
    assert corps["actif"] is False and "recalcul" in corps["message"]

    dossier = imports / f"{corps['id']:04d}"
    assert (dossier / "train.csv").read_bytes() == contenu
    assert (dossier / "test.csv").read_bytes() == (BRUT / "test.csv").read_bytes()
    assert (dossier / "sample_submission.csv").is_file()
    assert (dossier / "rapport_validation.json").is_file()
    assert _empreinte(BRUT / "train.csv") == avant  # jamais écrasé

    with session_factory() as session:
        trace = session.get(ImportDonnees, corps["id"])
        assert trace.statut == "valide" and trace.administrateur_email == "admin@exemple.fr"
        assert trace.cree_le is not None and trace.taille_octets == len(contenu)


def test_deux_imports_deux_dossiers_et_doublon_signale(client, admin, imports, csv_valide) -> None:
    contenu = _octets(csv_valide(200))
    premier = _envoyer(client, admin, contenu).json()
    second = _envoyer(client, admin, contenu).json()
    assert premier["dossier"] != second["dossier"]
    assert (imports / f"{premier['id']:04d}").is_dir() and (imports / f"{second['id']:04d}").is_dir()
    codes = [a["code"] for a in second["rapport"]["avertissements"]]
    assert "fichier_identique" in codes


def test_valeurs_manquantes_des_variables_avertissement_seulement(client, admin, imports, csv_valide) -> None:
    lignes = csv_valide(200)
    _modifier(lignes, 4, "sleep_hours", "")
    _modifier(lignes, 9, "gender", "")
    corps = _envoyer(client, admin, _octets(lignes)).json()
    assert corps["statut"] == "valide"
    manquants = {a["colonne"]: a for a in corps["rapport"]["avertissements"] if a["code"] == "valeurs_manquantes"}
    assert manquants["sleep_hours"]["lignes_exemples"] == [4]
    assert manquants["gender"]["lignes_exemples"] == [9]


# --- Fichiers refusés ------------------------------------------------------------------------


def _refuse(client, admin, contenu: bytes) -> dict:
    reponse = _envoyer(client, admin, contenu)
    assert reponse.status_code == 422, reponse.text
    corps = reponse.json()
    assert corps["statut"] == "refuse" and corps["rapport"]["valide"] is False
    assert corps["dossier"] is None and "refusé" in corps["message"]
    return corps


def test_colonnes_manquantes_et_inattendues(client, admin, imports, csv_valide) -> None:
    lignes = [ligne.replace("focus_score", "concentration", 1) if i == 0 else ligne
              for i, ligne in enumerate(csv_valide(200))]
    corps = _refuse(client, admin, _octets(lignes))
    erreurs = {e["code"]: e for e in corps["rapport"]["erreurs"]}
    assert "focus_score" in erreurs["colonnes_manquantes"]["message"]
    assert "concentration" in erreurs["colonnes_inattendues"]["message"]
    assert "focus_score" in corps["rapport"]["colonnes_attendues"]
    assert not imports.exists() or not any(imports.iterdir())  # rien de stocké


def test_colonne_repetee(client, admin, imports, csv_valide) -> None:
    lignes = [ligne + ",1" for ligne in csv_valide(200)]
    lignes[0] = lignes[0].rsplit(",", 1)[0] + ",age"
    codes = {e["code"] for e in _refuse(client, admin, _octets(lignes))["rapport"]["erreurs"]}
    assert "colonnes_repetees" in codes


def test_types_bornes_categories_et_doublons_avec_numeros_de_ligne(client, admin, imports, csv_valide) -> None:
    lignes = csv_valide(200)
    _modifier(lignes, 3, "age", "vingt-ans")
    _modifier(lignes, 5, "sleep_hours", "30")
    _modifier(lignes, 6, "stress_level", "0")
    _modifier(lignes, 7, "gender", "Inconnu")
    _modifier(lignes, 8, "productivity_score", "")
    _modifier(lignes, 10, "focus_score", "inf")
    _modifier(lignes, 11, "id", lignes[1].split(",")[0])  # même id que la ligne 2
    _modifier(lignes, 12, "id", "3.5")
    corps = _refuse(client, admin, _octets(lignes))
    erreurs = {(e["code"], e["colonne"]): e for e in corps["rapport"]["erreurs"]}
    assert erreurs[("type", "age")]["lignes_exemples"] == [3]
    assert erreurs[("hors_bornes", "sleep_hours")]["lignes_exemples"] == [5]
    assert "[0 ; 24]" in erreurs[("hors_bornes", "sleep_hours")]["message"]
    assert erreurs[("hors_bornes", "stress_level")]["lignes_exemples"] == [6]
    assert erreurs[("categorie", "gender")]["lignes_exemples"] == [7]
    assert erreurs[("manquant", "productivity_score")]["lignes_exemples"] == [8]
    assert erreurs[("non_fini", "focus_score")]["lignes_exemples"] == [10]
    assert erreurs[("doublon", "id")]["lignes_exemples"] == [2, 11]
    assert erreurs[("non_entier", "id")]["lignes_exemples"] == [12]
    # Les valeurs refusées ne sont jamais renvoyées.
    assert "vingt-ans" not in str(corps) and "Inconnu" not in str(corps)


def test_trop_peu_de_lignes(client, admin, imports, csv_valide) -> None:
    corps = _refuse(client, admin, _octets(csv_valide(20)))
    erreur = next(e for e in corps["rapport"]["erreurs"] if e["code"] == "lignes_insuffisantes")
    assert str(jeux_donnees.LIGNES_MINIMUM) in erreur["message"]


@pytest.mark.parametrize(("contenu", "code"), [(b"", "fichier_vide"), ("é".encode("latin-1") * 50, "encodage")])
def test_fichier_vide_ou_mal_encode(client, admin, imports, contenu, code) -> None:
    assert _refuse(client, admin, contenu)["rapport"]["erreurs"][0]["code"] == code


def test_fichier_trop_volumineux_trace(client, admin, imports, monkeypatch, session_factory) -> None:
    monkeypatch.setattr(settings, "dataset_max_size_mb", 1)
    reponse = _envoyer(client, admin, b"x" * (1024 * 1024 + 10))
    assert reponse.status_code == 413
    with session_factory() as session:
        trace = session.query(ImportDonnees).one()
        assert trace.statut == "refuse" and trace.rapport["erreurs"][0]["code"] == "taille"


def test_refus_trace_en_base(client, admin, imports, csv_valide, session_factory) -> None:
    _refuse(client, admin, _octets(csv_valide(10)))
    with session_factory() as session:
        trace = session.query(ImportDonnees).one()
        assert trace.statut == "refuse" and trace.dossier is None and trace.lignes == 10


def test_dossier_des_imports_jamais_dans_data_raw(client, admin, monkeypatch, csv_valide) -> None:
    monkeypatch.setattr(settings, "data_imports_dir", str(BRUT / "imports"))
    reponse = _envoyer(client, admin, _octets(csv_valide(200)))
    assert reponse.status_code == 503
    assert not (BRUT / "imports").exists()


# --- Droits, historique ----------------------------------------------------------------------


def test_reserve_aux_administrateurs(client, creer_compte, entetes, imports, csv_valide) -> None:
    creer_compte("alice@exemple.fr")
    contenu = _octets(csv_valide(200))
    assert client.post(ROUTE, files={"fichier": ("train.csv", contenu)}).status_code == 401
    alice = entetes("alice@exemple.fr")
    assert _envoyer(client, alice, contenu).status_code == 403
    assert client.get(ROUTE, headers=alice).status_code == 403
    assert client.post(f"{ROUTE}/1/recalcul", headers=alice).status_code == 403
    assert client.delete(f"{ROUTE}/actif", headers=alice).status_code == 403


def test_historique_qui_quand_resultat(client, admin, imports, csv_valide) -> None:
    valide = _envoyer(client, admin, _octets(csv_valide(200))).json()
    refuse = _envoyer(client, admin, _octets(csv_valide(5))).json()
    page = client.get(ROUTE, headers=admin).json()
    assert page["total"] == 2 and page["import_actif"] is None
    assert [e["id"] for e in page["elements"]] == [refuse["id"], valide["id"]]  # plus récent d'abord
    assert {e["statut"] for e in page["elements"]} == {"valide", "refuse"}
    assert all(e["administrateur_email"] == "admin@exemple.fr" and e["cree_le"] for e in page["elements"])
    detail = client.get(f"{ROUTE}/{refuse['id']}", headers=admin).json()
    assert detail["rapport"]["erreurs"]
    assert client.get(f"{ROUTE}/999999", headers=admin).status_code == 404


def test_trace_conservee_apres_suppression_de_l_administrateur(
    client, creer_compte, entetes, admin, imports, csv_valide, session_factory
) -> None:
    autre = creer_compte("admin2@exemple.fr", role=UserRole.ADMIN)
    corps = _envoyer(client, entetes("admin2@exemple.fr"), _octets(csv_valide(200))).json()
    assert client.delete(f"/api/admin/users/{autre.id}", headers=admin).status_code == 204
    with session_factory() as session:
        trace = session.get(ImportDonnees, corps["id"])
        assert trace.administrateur_id is None and trace.administrateur_email == "admin2@exemple.fr"


# --- Recalcul du pipeline et des indicateurs -------------------------------------------------


def test_recalcul_refuse_pour_un_import_refuse(client, admin, imports, csv_valide) -> None:
    refuse = _envoyer(client, admin, _octets(csv_valide(5))).json()
    assert client.post(f"{ROUTE}/{refuse['id']}/recalcul", headers=admin).status_code == 409
    assert client.post(f"{ROUTE}/999999/recalcul", headers=admin).status_code == 404


@necessite_donnees
def test_recalcul_puis_retour_au_jeu_de_reference(client, admin, imports, csv_valide) -> None:
    processed = ROOT / "data" / "processed"
    empreintes = {nom: _empreinte(processed / nom) for nom in ("X_train.csv", "rapport_preparation.json")}
    modele = _empreinte(ROOT / "models" / "preprocesseur.joblib")
    corps = _envoyer(client, admin, _octets(csv_valide(2000))).json()

    reponse = client.post(f"{ROUTE}/{corps['id']}/recalcul", headers=admin)
    assert reponse.status_code == 200, reponse.text
    recalcule = reponse.json()
    assert recalcule["actif"] is True and recalcule["recalcule_le"]
    assert recalcule["recalcul"]["statut"] == "reussi"
    assert recalcule["recalcul"]["par"] == "admin@exemple.fr"
    assert recalcule["recalcul"]["dimensions"]["X_entrainement"][0] == 1600
    prepare = imports / f"{corps['id']:04d}" / "processed"
    assert (prepare / "X_train.csv").is_file() and (prepare / "preprocesseur.joblib").is_file()

    source = client.get("/api/dashboard/indicators", headers=admin).json()
    assert source["source"]["type"] == "jeu_importe" and source["source"]["import_id"] == corps["id"]
    assert source["source"]["lignes"] == 1600
    assert source["indicateurs"]["nombre_etudiants_analyses"] is not None
    assert client.get(ROUTE, headers=admin).json()["import_actif"] == corps["id"]
    # Le jeu de référence et le modèle ne sont pas modifiés.
    assert {nom: _empreinte(processed / nom) for nom in empreintes} == empreintes
    assert _empreinte(ROOT / "models" / "preprocesseur.joblib") == modele

    # Redémarrage : le marqueur actif.json est relu.
    indicateurs.initialiser(forcer=True)
    assert indicateurs.indicateurs_kaggle()["source"]["type"] == "jeu_importe"

    retour = client.delete(f"{ROUTE}/actif", headers=admin)
    assert retour.status_code == 200 and retour.json()["import_actif"] is None
    source = client.get("/api/dashboard/indicators", headers=admin).json()["source"]
    assert source["type"] == "jeu_kaggle" and source["lignes"] == 12800
    assert not (imports / indicateurs.FICHIER_IMPORT_ACTIF).exists()


def test_recalcul_en_echec_trace(client, admin, imports, csv_valide, session_factory) -> None:
    corps = _envoyer(client, admin, _octets(csv_valide(200))).json()
    (imports / f"{corps['id']:04d}" / "test.csv").unlink()
    reponse = client.post(f"{ROUTE}/{corps['id']}/recalcul", headers=admin)
    assert reponse.status_code == 409 and "test.csv" in reponse.json()["detail"]
    assert client.get(ROUTE, headers=admin).json()["import_actif"] is None


# --- Réentraînement manuel ---------------------------------------------------------------------


def test_dossier_brut_configurable_pour_le_reentrainement(monkeypatch) -> None:
    from src.data_processing.contract import VARIABLE_DOSSIER_BRUT, raw_directory

    monkeypatch.delenv(VARIABLE_DOSSIER_BRUT, raising=False)
    assert raw_directory() == ROOT / "data" / "raw"
    monkeypatch.setenv(VARIABLE_DOSSIER_BRUT, "data/imports/0001")
    assert raw_directory() == ROOT / "data" / "imports" / "0001"
