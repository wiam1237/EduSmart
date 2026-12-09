"""Rédige une réponse uniquement à partir d'un contexte déjà calculé.

Aucune valeur chiffrée n'est produite ici : chaque nombre affiché est formaté
depuis un champ du contexte (prédiction, recommandations, indicateurs ou SHAP).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any


def nombre_fr(valeur: float, decimales: int = 2) -> str:
    """Formate un nombre déjà calculé, avec une virgule décimale."""
    return f"{float(valeur):.{decimales}f}".replace(".", ",")


def date_fr(valeur: datetime | str | None) -> str:
    if isinstance(valeur, datetime):
        return valeur.strftime("%d/%m/%Y %H:%M UTC")
    if isinstance(valeur, str) and valeur:
        return valeur.replace("T", " ")[:16] + " UTC"
    return "date non enregistrée"


def rediger(contexte: dict[str, Any]) -> str:
    """Assemble le texte des blocs demandés. Chaque bloc doit déjà être rempli."""
    paragraphes: list[str] = []
    for bloc in contexte.get("blocs") or []:
        if bloc == "portee":
            paragraphes.append(str(contexte["portee"]))
        elif bloc == "prediction":
            paragraphes.append(_prediction(contexte["prediction"]))
        elif bloc == "recommandations":
            paragraphes.append(_recommandations(contexte["recommandations"]))
        elif bloc == "indicateurs":
            paragraphes.append(_indicateurs(contexte["indicateurs"]))
        elif bloc == "shap":
            paragraphes.append(_shap(contexte["shap"]))
        elif bloc == "personnel":
            paragraphes.append(_personnel(contexte["personnel"]))
        else:
            raise ValueError(f"Bloc inconnu : {bloc}")
    for note in contexte.get("notes") or []:
        paragraphes.append(str(note))
    texte = "\n\n".join(paragraphe for paragraphe in paragraphes if paragraphe)
    if not texte:
        raise ValueError("Contexte sans texte rédigeable.")
    return texte


def _prediction(prediction: dict[str, Any]) -> str:
    lignes = [
        (
            f"Prédiction n°{prediction['id']} du {date_fr(prediction.get('cree_le'))} : "
            f"score estimé {nombre_fr(prediction['score'])} sur 100 "
            f"(niveau {prediction['niveau']})."
        ),
        str(prediction["avertissement_score"]),
    ]
    if prediction.get("score_borne") and prediction.get("bornage"):
        lignes.append(str(prediction["bornage"]))
    lignes.append("Contributions enregistrées pour cette saisie, de la plus influente à la moins influente :")
    contributions = prediction.get("contributions") or []
    if not contributions:
        lignes.append("Aucune contribution SHAP n'est enregistrée avec cette prédiction.")
    for contribution in contributions:
        phrase = contribution.get("explication")
        if phrase:
            lignes.append(f"- {phrase}")
        else:
            lignes.append(
                f"- {contribution.get('libelle') or contribution.get('variable')} : "
                f"{nombre_fr(contribution['contribution'])} points ({contribution.get('sens') or 'sens non enregistré'})."
            )
    if prediction.get("avertissement_shap"):
        lignes.append(str(prediction["avertissement_shap"]))
    return "\n".join(lignes)


def _recommandations(bloc: dict[str, Any]) -> str:
    lignes = ["Recommandations enregistrées par le moteur de règles pour cette prédiction :"]
    if bloc.get("message"):
        lignes.append(str(bloc["message"]))
    conseils = bloc.get("conseils") or []
    if not conseils and not bloc.get("message"):
        lignes.append("Aucun conseil n'est enregistré.")
    for conseil in conseils:
        cible = (
            f"De {nombre_fr(conseil['valeur_actuelle'])} à {nombre_fr(conseil['valeur_cible'])}"
            f"{_unite(conseil.get('unite'))}, gain estimé {nombre_fr(conseil['gain_estime'])} points."
        )
        lignes.append(f"- {conseil['titre']}. {conseil['conseil']} {cible} {conseil['mention']}")
    if bloc.get("score_actuel") is not None and bloc.get("score_simule") is not None:
        lignes.append(
            "Score estimé si ces conseils sont appliqués : "
            f"{nombre_fr(bloc['score_simule'])} au lieu de {nombre_fr(bloc['score_actuel'])}."
        )
    if bloc.get("avertissement"):
        lignes.append(str(bloc["avertissement"]))
    return "\n".join(lignes)


def _indicateurs(bloc: dict[str, Any]) -> str:
    indicateurs = bloc["indicateurs"]
    lignes = [
        "Ces indicateurs décrivent le jeu utilisé pour l'entraînement, pas les comptes de la plateforme.",
        str(bloc["avertissement"]),
        f"Étudiants analysés : {int(indicateurs['nombre_etudiants_analyses'])}.",
        f"Score moyen de productivité : {nombre_fr(indicateurs['score_moyen_productivite'])}.",
        f"Moyenne des heures d'étude : {nombre_fr(indicateurs['moyenne_heures_etude'])} h.",
        f"Moyenne des heures de sommeil : {nombre_fr(indicateurs['moyenne_heures_sommeil'])} h.",
        "Répartition des niveaux de productivité : " + _repartition(indicateurs["repartition_niveaux_productivite"]),
        "Répartition des niveaux de concentration : " + _repartition(indicateurs["repartition_niveaux_concentration"]),
        "Facteurs les plus associés (corrélations, pas des causes) :",
    ]
    for facteur in indicateurs.get("facteurs_les_plus_associes") or []:
        lignes.append(
            f"- {facteur['variable']} : {nombre_fr(facteur['correlation'], 3)} ({facteur['sens']}, {facteur['methode']})."
        )
    return "\n".join(lignes)


def _shap(bloc: dict[str, Any]) -> str:
    lignes = [
        "Importance globale des variables dans le modèle, calculée sur le jeu de validation.",
        str(bloc["avertissement"]),
        f"Valeur de base du modèle : {nombre_fr(bloc['valeur_de_base'])} points.",
    ]
    for variable in bloc.get("variables") or []:
        lignes.append(
            f"- {variable['rang']}. {variable.get('libelle') or variable['variable']} : "
            f"{nombre_fr(variable['part_pourcent'], 1)} % de l'importance moyenne absolue "
            f"({nombre_fr(variable['importance_moyenne_abs'])} points). {variable['sens']}."
        )
    return "\n".join(lignes)


def _personnel(bloc: dict[str, Any]) -> str:
    lignes = [
        "Ces statistiques portent uniquement sur vos prédictions enregistrées, pas sur le jeu d'entraînement.",
        str(bloc["avertissement"]),
        f"Nombre de prédictions : {int(bloc['nombre_predictions'])}.",
    ]
    if bloc.get("dernier_score") is not None:
        niveau = bloc.get("dernier_niveau") or {}
        libelle = niveau.get("libelle", "niveau non calculé")
        lignes.append(f"Dernier score : {nombre_fr(bloc['dernier_score'])} ({libelle}).")
    if bloc.get("score_moyen") is not None:
        lignes.append(f"Score moyen : {nombre_fr(bloc['score_moyen'])}.")
    if bloc.get("meilleur_score") is not None and bloc.get("score_le_plus_bas") is not None:
        lignes.append(
            f"Plus haut : {nombre_fr(bloc['meilleur_score'])}. Plus bas : {nombre_fr(bloc['score_le_plus_bas'])}."
        )
    if bloc.get("variation_depuis_precedente") is not None:
        lignes.append(
            "Écart entre les deux dernières prédictions : "
            f"{nombre_fr(bloc['variation_depuis_precedente'])} points."
        )
    evolution = bloc.get("evolution") or []
    if evolution:
        lignes.append("Évolution enregistrée, de la plus ancienne à la plus récente :")
        for point in evolution:
            lignes.append(f"- {date_fr(point.get('cree_le'))} : {nombre_fr(point['score'])}.")
    return "\n".join(lignes)


def _repartition(bloc: dict[str, Any]) -> str:
    morceaux = []
    for niveau in bloc.get("niveaux") or []:
        morceaux.append(
            f"{niveau['niveau']} {int(niveau['effectif'])} ({nombre_fr(niveau['pourcentage'])} %)"
        )
    return ", ".join(morceaux) if morceaux else "répartition non enregistrée"


def _unite(unite: str | None) -> str:
    if not unite:
        return ""
    if unite.startswith("/"):
        return f" {unite}"
    return f" {unite}"
