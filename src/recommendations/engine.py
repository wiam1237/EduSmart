"""Moteur de recommandations personnalisées, fondé sur des règles explicites et sur le modèle.

Point d'entrée de démonstration : ``python -m src.recommendations.engine`` depuis la racine
du dépôt (étudiant exemple ; ``--json`` pour la réponse complète).

Principe
--------
Chaque règle porte sur une des six variables du modèle et fixe un **objectif sain** (plage
recommandée, écrite en constante ci-dessous) et un **pas réaliste** (changement maximal
proposé en une fois). Pour un étudiant donné, une règle n'est retenue que si le facteur peut
encore progresser vers son objectif *et* si ce progrès augmente le score du modèle. En
pratique, cela couvre les facteurs dont la contribution SHAP est négative (sous la moyenne de
référence) et ceux qui, déjà au-dessus, restent en deçà de l'objectif sain.

Gain estimé exact : le modèle final est une régression linéaire appliquée aux valeurs brutes
(le préprocesseur n'impute que des valeurs manquantes). Passer de ``x`` à ``x'`` change donc
la prédiction de ``coefficient × (x' − x)``, exactement. Le score simulé, quand toutes les
recommandations sont appliquées, est le score brut actuel plus la somme des gains, borné
à [0 ; 100] comme le score affiché.

Garde-fous
----------
- Aucune cible hors plage saine : sommeil jamais au-delà de 9 h, même si le modèle linéaire
  y gagnerait encore ; étude plafonnée à 6 h ; pas d'objectif extrême ailleurs.
- La somme étude + sommeil + téléphone de l'état recommandé ne dépasse jamais 24 h : une
  hausse d'étude ou de sommeil est réduite (ou abandonnée) si elle ferait dépasser ce total.
- Au plus ``NOMBRE_MAX_RECOMMANDATIONS`` recommandations, triées par gain décroissant.
- Ton bienveillant, aucun conseil médical. Pour un stress élevé, le conseil invite seulement
  à en parler au service d'accompagnement de l'école.

Le module n'importe ni ``shap`` ni ``xgboost`` : seulement la bibliothèque standard
(``recommander``), et le code du modèle pour ``recommander_pour``.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

# --- Plages saines et pas réalistes -------------------------------------------------------

# Sommeil : 7 à 9 h par nuit, fourchette recommandée pour les jeunes adultes (National Sleep
# Foundation, American Academy of Sleep Medicine). Objectif proposé : 8 h, milieu de la
# plage. Le modèle linéaire gagnerait encore au-delà de 9 h : on ne le conseille jamais.
SOMMEIL_MIN_SAIN = 7.0
SOMMEIL_MAX_SAIN = 9.0
SOMMEIL_OBJECTIF = 8.0
SOMMEIL_PAS_MAX = 1.0  # un coucher avancé d'une heure au plus à la fois

# Étude personnelle : plafond de 6 h par jour, en plus des cours. Au-delà, la fatigue réduit
# l'efficacité ; le modèle linéaire ne le voit pas (jeu synthétique, jusqu'à 10 h observées).
ETUDE_MAX_RAISONNABLE = 6.0
ETUDE_PAS_MAX = 1.0  # une heure de plus par jour au plus à la fois

# Téléphone (loisir) : objectif de 2 h par jour, repère courant de temps d'écran de loisir.
# Pas de 2 h au plus : une réduction progressive est plus facile à tenir.
TELEPHONE_OBJECTIF = 2.0
TELEPHONE_PAS_MAX = 2.0

# Stress (échelle 1 à 10) : objectif 3, un stress bas mais réaliste en période d'études
# (viser 1 n'a pas de sens). Pas de 2 points. À partir de 7, le stress est considéré élevé :
# le conseil propose d'en parler au service d'accompagnement de l'école.
STRESS_OBJECTIF = 3.0
STRESS_PAS_MAX = 2.0
STRESS_ELEVE = 7.0

# Concentration (score sur 100) : objectif 80, seuil du niveau « élevé » des indicateurs du
# tableau de bord (SEUIL_CONCENTRATION_ELEVEE). Pas de 10 points.
CONCENTRATION_OBJECTIF = 80.0
CONCENTRATION_PAS_MAX = 10.0

# Présence aux cours : objectif 90 %, niveau d'assiduité courant exigé par les établissements ;
# viser 100 % ne tiendrait pas compte des absences justifiées. Pas de 10 points.
PRESENCE_OBJECTIF = 90.0
PRESENCE_PAS_MAX = 10.0

# Total quotidien étude + sommeil + téléphone dans l'état recommandé.
HEURES_PAR_JOUR = 24.0
VARIABLES_HEURES = ("study_hours_per_day", "sleep_hours", "phone_usage_hours")

NOMBRE_MAX_RECOMMANDATIONS = 3
# Gain minimal pour proposer un changement : en dessous d'un quart de point, l'effet se perd
# dans l'arrondi du score et le conseil ne vaut pas l'effort demandé.
GAIN_MINIMUM = 0.25
# Bornes du score affiché (mêmes valeurs que model_store, sans l'importer : module autonome).
SCORE_MINIMUM, SCORE_MAXIMUM, DECIMALES = 0.0, 100.0, 2

# Seuils de priorité, en points de score gagnés.
PRIORITE_HAUTE = 3.0
PRIORITE_MOYENNE = 1.0

MENTION = "Gain estimé par le modèle : estimation statistique, pas une garantie."
AVERTISSEMENT = (
    "Ces recommandations viennent de règles simples et d'un modèle entraîné sur un jeu de "
    "données synthétique. Les gains sont des estimations statistiques, pas une garantie, et "
    "ne remplacent pas l'avis d'un professionnel de santé ou d'accompagnement."
)
MESSAGE_OPTIMAL = (
    "Bravo : chacune de vos habitudes est déjà dans la plage saine visée. Il n'y a rien de "
    "prioritaire à changer, continuez ainsi."
)

# Libellés de repli si l'explication n'en fournit pas.
LIBELLES = {
    "study_hours_per_day": ("Heures d'étude par jour", "h"),
    "focus_score": ("Score de concentration", "/100"),
    "sleep_hours": ("Heures de sommeil", "h"),
    "phone_usage_hours": ("Temps d'utilisation du téléphone", "h"),
    "stress_level": ("Niveau de stress", "/10"),
    "attendance_percentage": ("Taux de présence", "%"),
}


@dataclass(frozen=True)
class Regle:
    """Une règle : variable, sens du progrès, objectif sain et pas réaliste."""

    identifiant: str
    variable: str
    sens: int  # +1 : augmenter vers l'objectif ; -1 : diminuer vers l'objectif
    objectif: float
    pas_max: float
    titre: str


REGLES: tuple[Regle, ...] = (
    Regle("ETUDE_PROGRESSIVE", "study_hours_per_day", +1, ETUDE_MAX_RAISONNABLE, ETUDE_PAS_MAX,
          "Ajouter un peu de temps d'étude"),
    Regle("SOMMEIL_PLAGE_SAINE", "sleep_hours", +1, SOMMEIL_OBJECTIF, SOMMEIL_PAS_MAX,
          "Dormir un peu plus, dans la plage de 7 à 9 h"),
    Regle("TELEPHONE_REDUIT", "phone_usage_hours", -1, TELEPHONE_OBJECTIF, TELEPHONE_PAS_MAX,
          "Réduire le temps passé sur le téléphone"),
    Regle("STRESS_APAISE", "stress_level", -1, STRESS_OBJECTIF, STRESS_PAS_MAX,
          "Faire baisser la pression"),
    Regle("CONCENTRATION_SESSIONS", "focus_score", +1, CONCENTRATION_OBJECTIF, CONCENTRATION_PAS_MAX,
          "Travailler la concentration"),
    Regle("PRESENCE_REGULIERE", "attendance_percentage", +1, PRESENCE_OBJECTIF, PRESENCE_PAS_MAX,
          "Assister plus régulièrement aux cours"),
)
REGLES_PAR_VARIABLE = {r.variable: r for r in REGLES}


# --- Mise en forme -------------------------------------------------------------------------


def _fr(valeur: float, decimales: int = 2) -> str:
    """Nombre en français, sans zéros inutiles : 7.50 → « 7,5 »."""
    texte = f"{valeur:.{decimales}f}".rstrip("0").rstrip(".")
    return (texte if texte not in ("", "-0") else "0").replace(".", ",")


def _avec_unite(valeur: float, unite: str) -> str:
    return f"{_fr(valeur)}{unite}" if unite.startswith("/") else f"{_fr(valeur)} {unite}".rstrip()


def _borner(score: float) -> float:
    return round(min(max(score, SCORE_MINIMUM), SCORE_MAXIMUM), DECIMALES)


def _priorite(gain: float) -> str:
    return "haute" if gain >= PRIORITE_HAUTE else "moyenne" if gain >= PRIORITE_MOYENNE else "basse"


def _conseil(regle: Regle, actuelle: float, cible: float) -> str:
    ecart = abs(cible - actuelle)
    if regle.variable == "study_hours_per_day":
        return (
            f"Ajoutez environ {_fr(ecart)} h d'étude par jour pour atteindre {_fr(cible)} h, par "
            "exemple en blocs de 25 à 50 minutes séparés de courtes pauses. Inutile d'aller "
            f"au-delà de {_fr(ETUDE_MAX_RAISONNABLE)} h : la fatigue réduit l'efficacité."
        )
    if regle.variable == "sleep_hours":
        return (
            f"Visez {_fr(cible)} h de sommeil (environ {_fr(ecart)} h de plus) en vous couchant un "
            "peu plus tôt, à heure régulière, et en posant les écrans avant d'aller au lit. "
            f"Restez entre {_fr(SOMMEIL_MIN_SAIN)} et {_fr(SOMMEIL_MAX_SAIN)} h : dormir davantage n'est pas un objectif."
        )
    if regle.variable == "phone_usage_hours":
        return (
            f"Essayez de réduire le téléphone d'environ {_fr(ecart)} h par jour (objectif {_fr(cible)} h) : "
            "notifications coupées ou téléphone dans une autre pièce pendant le travail, et des "
            "plages sans écran choisies à l'avance."
        )
    if regle.variable == "stress_level":
        texte = (
            "Quelques habitudes aident souvent à faire baisser la pression : planifier la semaine, "
            "découper les gros travaux, prévoir des pauses et une activité physique ou un moment "
            "de détente qui vous fait du bien."
        )
        if actuelle >= STRESS_ELEVE:
            texte += (
                " Votre niveau de stress est élevé : en parler au service d'accompagnement ou "
                "d'écoute de votre école peut vraiment aider, vous n'avez pas à gérer cela seul."
            )
        return texte
    if regle.variable == "focus_score":
        return (
            f"Pour gagner en concentration (objectif {_fr(cible)}/100), travaillez par sessions "
            "courtes sur un seul objectif à la fois, dans un endroit calme, sans notifications."
        )
    return (
        f"Visez {_fr(cible)} % de présence (environ {_fr(ecart)} points de plus) : les cours "
        "suivis en direct facilitent la compréhension et le travail personnel."
    )


# --- Moteur ------------------------------------------------------------------------------------


def _cible(regle: Regle, actuelle: float) -> float:
    """Objectif sain atteint par un pas réaliste ; la valeur actuelle si rien n'est à gagner."""
    if regle.sens > 0:
        cible = min(regle.objectif, actuelle + regle.pas_max)
        if regle.variable == "sleep_hours":
            cible = min(cible, SOMMEIL_MAX_SAIN)
        return max(cible, actuelle)
    return min(max(regle.objectif, actuelle - regle.pas_max), actuelle)


def recommander(
    saisie: Mapping[str, float],
    explication: Mapping[str, Any],
    coefficients: Mapping[str, float],
    nombre_max: int = NOMBRE_MAX_RECOMMANDATIONS,
) -> dict[str, Any]:
    """Recommandations pour une saisie déjà validée et son explication SHAP.

    ``saisie`` : les six valeurs ; ``explication`` : la sortie de ``expliquer_un_etudiant``
    (valeur de base, contributions, score brut) ; ``coefficients`` : coefficients du modèle
    linéaire par variable (``modele_final.json``). Renvoie un dictionnaire sérialisable en JSON.
    """
    contributions = {c["variable"]: c for c in explication["contributions"]}
    score_brut = float(explication["valeur_de_base"]) + sum(float(c["contribution"]) for c in contributions.values())

    etat = {v: float(x) for v, x in saisie.items()}

    def cible_possible(regle: Regle) -> float:
        """Cible de la règle dans l'état courant : une hausse d'heures ne dépasse pas 24 h au total."""
        actuelle = float(saisie[regle.variable])
        cible = _cible(regle, actuelle)
        if regle.variable in VARIABLES_HEURES and cible > actuelle:
            autres = sum(etat[h] for h in VARIABLES_HEURES if h != regle.variable and h in etat)
            cible = max(actuelle, min(cible, HEURES_PAR_JOUR - autres))
        return round(cible, DECIMALES)

    # Sélection itérative : à chaque tour, toutes les règles restantes sont réévaluées sur
    # l'état obtenu avec les recommandations déjà retenues, et la meilleure est gardée. Une
    # baisse du téléphone peut ainsi libérer la place d'une hausse d'étude ou de sommeil.
    restantes = [r for r in REGLES if r.variable in saisie and r.variable in coefficients]
    retenues: list[dict[str, Any]] = []
    while restantes and len(retenues) < nombre_max:
        evaluees = [
            (coefficients[r.variable] * (cible_possible(r) - float(saisie[r.variable])), r) for r in restantes
        ]
        gain, regle = min(evaluees, key=lambda e: (-e[0], e[1].identifiant))  # plus grand gain
        if gain < GAIN_MINIMUM:
            break
        restantes.remove(regle)
        variable = regle.variable
        actuelle = float(saisie[variable])
        cible = cible_possible(regle)
        etat[variable] = cible
        contribution = contributions.get(variable, {})
        libelle, unite = LIBELLES.get(variable, (variable, ""))
        libelle, unite = contribution.get("libelle", libelle), contribution.get("unite", unite)
        retenues.append({
            "regle": regle.identifiant,
            "variable": variable,
            "libelle": libelle,
            "unite": unite,
            "valeur_actuelle": actuelle,
            "valeur_cible": cible,
            "ecart": round(cible - actuelle, DECIMALES),
            "contribution_shap_actuelle": contribution.get("contribution"),
            "raison": (
                "facteur qui fait baisser votre score par rapport à l'étudiant moyen"
                if (contribution.get("contribution") or 0) < 0
                else "facteur favorable qui peut encore progresser dans la plage saine"
            ),
            "gain_estime": gain,
            "priorite": _priorite(gain),
            "titre": regle.titre,
            "conseil": _conseil(regle, actuelle, cible),
            "mention": MENTION,
        })

    retenues.sort(key=lambda r: (-r["gain_estime"], r["regle"]))
    gain_total = sum(r["gain_estime"] for r in retenues)
    score_actuel = _borner(score_brut)
    score_simule = _borner(score_brut + gain_total)
    if retenues:
        message = (
            f"En appliquant {'ces ' + str(len(retenues)) + ' recommandations' if len(retenues) > 1 else 'cette recommandation'}, "
            f"le modèle estime votre score à {_fr(score_simule)} au lieu de {_fr(score_actuel)}."
        )
    else:
        message = MESSAGE_OPTIMAL
    return {
        "recommandations": retenues,
        "score_actuel": score_actuel,
        "score_simule": score_simule,
        "gain_total_estime": round(score_simule - score_actuel, DECIMALES),
        "score_brut_actuel": score_brut,
        "score_brut_simule": score_brut + gain_total,
        "heures_recommandees": round(sum(etat[h] for h in VARIABLES_HEURES if h in etat), DECIMALES),
        "message": message,
        "avertissement": AVERTISSEMENT,
    }


def valeurs_hors_plage_saine(saisie: Mapping[str, float]) -> list[str]:
    """Messages pour une saisie (par exemple simulée) qui sort des plages saines ou des 24 h."""
    messages = []
    sommeil = saisie.get("sleep_hours")
    if sommeil is not None and sommeil > SOMMEIL_MAX_SAIN:
        messages.append(
            f"Au-delà de {_fr(SOMMEIL_MAX_SAIN)} h de sommeil, le modèle linéaire continue d'augmenter "
            "le score, mais ce n'est pas un objectif recommandé."
        )
    if sommeil is not None and sommeil < SOMMEIL_MIN_SAIN:
        messages.append(f"Moins de {_fr(SOMMEIL_MIN_SAIN)} h de sommeil est en dessous de la plage saine.")
    etude = saisie.get("study_hours_per_day")
    if etude is not None and etude > ETUDE_MAX_RAISONNABLE:
        messages.append(
            f"Au-delà de {_fr(ETUDE_MAX_RAISONNABLE)} h d'étude par jour, la fatigue réduit l'efficacité ; "
            "le modèle linéaire ne le prend pas en compte."
        )
    total = sum(float(saisie[h]) for h in VARIABLES_HEURES if h in saisie)
    if total > HEURES_PAR_JOUR:
        messages.append(
            f"Étude + sommeil + téléphone = {_fr(total)} h : plus que les {_fr(HEURES_PAR_JOUR)} h d'une journée."
        )
    return messages


def recommander_pour(saisie: Mapping[str, Any], dossier_modeles: Path | None = None) -> dict[str, Any]:
    """Valide la saisie, l'explique avec le modèle sauvegardé et renvoie les recommandations.

    Lève ``SaisieInvalide`` (``src.machine_learning.model_store``) si la saisie est refusée.
    """
    from src.explainability.shap_explainer import expliquer_un_etudiant
    from src.machine_learning.model_store import charger_metadonnees, valider_saisie

    metadonnees = charger_metadonnees(dossier_modeles)
    valeurs = valider_saisie(saisie, metadonnees)
    explication = expliquer_un_etudiant(valeurs, dossier_modeles)
    return recommander(valeurs, explication, metadonnees["coefficients"]["par_variable"])


# --- Démonstration -------------------------------------------------------------------------------

ETUDIANT_EXEMPLE = {
    "study_hours_per_day": 4.0,
    "focus_score": 70.0,
    "sleep_hours": 7.5,
    "phone_usage_hours": 3.0,
    "stress_level": 4.0,
    "attendance_percentage": 85.0,
}


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Recommandations pour l'étudiant exemple.")
    parser.add_argument("--json", action="store_true", help="Afficher la réponse complète en JSON.")
    args = parser.parse_args(arguments)
    resultat = recommander_pour(ETUDIANT_EXEMPLE)
    if args.json:
        print(json.dumps(resultat, ensure_ascii=False, indent=2))
        return
    print("Étudiant exemple :", ", ".join(f"{k} = {_fr(v)}" for k, v in ETUDIANT_EXEMPLE.items()))
    print(f"Score actuel : {_fr(resultat['score_actuel'])}")
    for rang, r in enumerate(resultat["recommandations"], start=1):
        print(f"{rang}. [{r['priorite']}] {r['titre']} ({r['regle']}) : {_avec_unite(r['valeur_actuelle'], r['unite'])} "
              f"-> {_avec_unite(r['valeur_cible'], r['unite'])}, gain estimé +{_fr(r['gain_estime'])} points")
        print(f"   {r['conseil']}")
    print(f"Score simulé si tout est appliqué : {_fr(resultat['score_simule'])} "
          f"(+{_fr(resultat['gain_total_estime'])})")
    print(resultat["message"])
    print(MENTION)


if __name__ == "__main__":
    main()
