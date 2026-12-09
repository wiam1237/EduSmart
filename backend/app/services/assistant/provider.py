"""Point d'extension pour une API LLM ou un modèle open source.

Le fournisseur reçoit un contexte déjà construit par la plateforme. Il n'est
appelé que si ce contexte suffit : une donnée absente est dite absente, sans
appel au fournisseur.
"""

from typing import Any, Protocol

from app.services.assistant.reponse import rediger


class LanguageModelProvider(Protocol):
    """Contrat d'un fournisseur de langage.

    `context` est construit à partir des données et résultats déjà calculés.
    Un fournisseur ne doit pas être appelé sans ce contexte.
    """

    def complete(self, prompt: str, context: dict[str, Any]) -> str:
        """Retourne une réponse conditionnée par le contexte fourni."""


class FormateurAncre:
    """Fournisseur par défaut : il met en phrases les champs du contexte, sans en ajouter."""

    def complete(self, prompt: str, context: dict[str, Any]) -> str:
        if not context.get("suffisant"):
            raise ValueError("Contexte insuffisant : le fournisseur ne doit pas être appelé.")
        del prompt
        return rediger(context)
