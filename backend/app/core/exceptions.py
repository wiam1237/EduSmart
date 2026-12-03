"""Exceptions applicatives. Le client reçoit un message court, le détail reste dans les journaux."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("pfa.errors")


class AppError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def erreurs_de_validation(exc: RequestValidationError) -> list[dict[str, Any]]:
    """Erreurs de validation sans la valeur reçue.

    FastAPI renvoie par défaut la valeur refusée (champ ``input``) : un mot de passe trop
    court serait alors renvoyé en clair. Seuls l'emplacement, le message et le type restent.
    """
    return [
        {
            "loc": list(erreur.get("loc", ())),
            "msg": str(erreur.get("msg", "")).removeprefix("Value error, "),
            "type": erreur.get("type", ""),
        }
        for erreur in exc.errors()
    ]


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": erreurs_de_validation(exc)})

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        if isinstance(exc, StarletteHTTPException):
            return await http_exception_handler(request, exc)
        if isinstance(exc, RequestValidationError):
            return await handle_validation_error(request, exc)
        logger.exception("Erreur non gérée : %s", exc.__class__.__name__)
        return JSONResponse(
            status_code=500,
            content={"detail": "Erreur interne du serveur."},
        )
