"""Point d'entrée de l'API.

Au démarrage (lifespan), le modèle de prédiction et sa référence SHAP sont chargés une
seule fois (``app.services.prediction``), et les indicateurs du jeu Kaggle sont calculés
une seule fois (``app.services.indicateurs``). Un fichier absent n'empêche pas l'API de
démarrer : les routes qui en ont besoin répondent alors 503 avec un message clair.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.services import indicateurs, prediction

configure_logging()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    prediction.initialiser()
    indicateurs.initialiser()
    yield


app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description=(
        "API de la plateforme d'analyse, de prédiction et d'amélioration "
        "de la productivité des étudiants."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["*"],
)

register_exception_handlers(app)
app.include_router(api_router, prefix="/api")
