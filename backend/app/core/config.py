"""Configuration centralisée, lue depuis l'environnement et le fichier .env racine."""

from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = PROJECT_ROOT / ".env"

# Valeur d'exemple de .env.example : acceptée en développement seulement.
CLE_JWT_EXEMPLE = "a_changer_cle_de_developpement_jwt_edusmart_32_caracteres_min"
LONGUEUR_MINIMALE_CLE_JWT = 32
ENVIRONNEMENT_DEVELOPPEMENT = "development"


class ConfigurationInvalide(ValueError):
    """Configuration refusée au démarrage (par exemple une clé JWT d'exemple en production)."""


class Settings(BaseSettings):
    app_name: str = "Plateforme de productivité étudiante"
    environment: str = ENVIRONNEMENT_DEVELOPPEMENT
    backend_host: str = "0.0.0.0"
    backend_port: int = 8001
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    database_url: str = (
        "postgresql+psycopg://pfa_user:change_me@127.0.0.1:5436/pfa_productivity"
    )

    # Authentification (JWT signé par HMAC).
    jwt_secret_key: str = CLE_JWT_EXEMPLE
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    # Réinitialisation du mot de passe. Aucun service d'email : en développement, le lien est
    # écrit dans les journaux. FRONTEND_URL sert à construire ce lien.
    frontend_url: str = "http://127.0.0.1:5173"
    password_reset_expire_minutes: int = 30
    # Réinitialisation forcée par un administrateur : le lien doit être transmis à la main.
    password_reset_admin_expire_minutes: int = 1440

    # Imports de train.csv par l'administrateur : un sous-dossier numéroté par fichier validé.
    # Vide = data/imports à la racine du dépôt. data/raw n'est jamais modifié.
    data_imports_dir: str = ""
    dataset_max_size_mb: int = 20

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _verifier_cle_jwt(self) -> "Settings":
        """Hors développement, la clé d'exemple ou une clé trop courte empêche le démarrage."""
        if self.environment != ENVIRONNEMENT_DEVELOPPEMENT:
            if self.jwt_secret_key == CLE_JWT_EXEMPLE:
                raise ConfigurationInvalide(
                    f"JWT_SECRET_KEY vaut la clé d'exemple alors que ENVIRONMENT={self.environment}. "
                    "Générer une clé : python -c \"import secrets; print(secrets.token_urlsafe(48))\""
                )
            if len(self.jwt_secret_key) < LONGUEUR_MINIMALE_CLE_JWT:
                raise ConfigurationInvalide(
                    f"JWT_SECRET_KEY doit contenir au moins {LONGUEUR_MINIMALE_CLE_JWT} caractères."
                )
        if self.jwt_algorithm not in {"HS256", "HS384", "HS512"}:
            raise ConfigurationInvalide("JWT_ALGORITHM doit être HS256, HS384 ou HS512.")
        if self.jwt_expire_minutes <= 0:
            raise ConfigurationInvalide("JWT_EXPIRE_MINUTES doit être strictement positif.")
        if self.password_reset_expire_minutes <= 0 or self.password_reset_admin_expire_minutes <= 0:
            raise ConfigurationInvalide("Les durées de réinitialisation doivent être strictement positives.")
        if self.dataset_max_size_mb <= 0:
            raise ConfigurationInvalide("DATASET_MAX_SIZE_MB doit être strictement positif.")
        return self

    @property
    def est_developpement(self) -> bool:
        return self.environment == ENVIRONNEMENT_DEVELOPPEMENT

    @property
    def dossier_imports(self) -> Path:
        """Dossier des train.csv importés (relatif à la racine du dépôt s'il n'est pas absolu)."""
        if not self.data_imports_dir:
            return PROJECT_ROOT / "data" / "imports"
        chemin = Path(self.data_imports_dir)
        return chemin if chemin.is_absolute() else PROJECT_ROOT / chemin

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [item.strip() for item in self.cors_origins.split(",") if item.strip()]
        return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
