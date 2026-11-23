from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración de la aplicación.

    Los valores se leen (por orden de prioridad) de variables de entorno,
    del fichero .env y, si no existen, de los valores por defecto.
    Pydantic valida los tipos: un ENVIRONMENT inválido falla al arrancar.
    Los campos sin valor por defecto son obligatorios: si faltan, la app no arranca.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Kompai"
    environment: Literal["development", "production", "test"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # --- WhatsApp Cloud API ---
    # SecretStr evita que el valor aparezca en logs o en repr(): hay que pedirlo
    # explícitamente con .get_secret_value().
    whatsapp_access_token: SecretStr
    whatsapp_phone_number_id: str
    # Lo inventamos nosotros; Meta lo envía al verificar el webhook.
    whatsapp_verify_token: SecretStr
    # "App Secret" de la app de Meta: sirve para validar la firma de cada webhook.
    whatsapp_app_secret: SecretStr
    whatsapp_api_version: str = "v23.0"


@lru_cache
def get_settings() -> Settings:
    # Cacheado: el .env se lee una sola vez por proceso.
    return Settings()
