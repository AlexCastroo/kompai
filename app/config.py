from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración de la aplicación.

    Los valores se leen (por orden de prioridad) de variables de entorno,
    del fichero .env y, si no existen, de los valores por defecto.
    Pydantic valida los tipos: un ENVIRONMENT inválido falla al arrancar.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Kompai"
    environment: Literal["development", "production", "test"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


@lru_cache
def get_settings() -> Settings:
    # Cacheado: el .env se lee una sola vez por proceso.
    return Settings()
