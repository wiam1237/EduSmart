"""Registre des routes, toutes préfixées par /api.

Exposées : santé, authentification (/auth), profil (/users/me) et administration
des comptes (/admin/users).
Prévues : prédictions, explications SHAP, indicateurs, recommandations et assistant.
"""

from fastapi import APIRouter

from app.api.routes import admin, auth, health, utilisateurs

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(utilisateurs.router)
api_router.include_router(admin.router)
