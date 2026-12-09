"""Registre des routes, toutes préfixées par /api.

Exposées : santé, authentification (/auth), profil (/users/me), prédictions expliquées
avec leurs recommandations (/predictions), simulation « et si… » (/recommendations),
tableau de bord (/dashboard), administration et assistant (/assistant/questions).
"""

from fastapi import APIRouter

from app.api.routes import admin, assistant, auth, dashboard, health, predictions, recommandations, utilisateurs

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(utilisateurs.router)
api_router.include_router(predictions.router)
api_router.include_router(recommandations.router)
api_router.include_router(dashboard.router)
api_router.include_router(assistant.router)
api_router.include_router(admin.router)
api_router.include_router(admin.router_predictions)
api_router.include_router(admin.router_donnees)
api_router.include_router(admin.router_plateforme)
