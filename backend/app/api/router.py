"""Registre des routes, toutes préfixées par /api.

Exposées : santé, authentification (/auth), profil (/users/me), prédictions expliquées
(/predictions), tableau de bord (/dashboard) et administration des comptes et des
prédictions (/admin/users, /admin/predictions).
Prévues : recommandations et assistant.
"""

from fastapi import APIRouter

from app.api.routes import admin, auth, dashboard, health, predictions, utilisateurs

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(utilisateurs.router)
api_router.include_router(predictions.router)
api_router.include_router(dashboard.router)
api_router.include_router(admin.router)
api_router.include_router(admin.router_predictions)
