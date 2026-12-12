from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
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
    whatsapp_api_version: str = "v25.0"

    # --- OpenAI ---
    openai_api_key: SecretStr
    openai_model: str = "gpt-5.4-mini"
    # Modelo que escucha las notas de voz y las pasa a texto (Hito 12).
    openai_audio_model: str = "gpt-audio-mini"
    # Límite de tokens de salida (en modelos de razonamiento incluye lo que "piensa").
    openai_max_output_tokens: int = 1000
    # Cuánto razona el modelo antes de responder: más = mejor pero más lento y caro.
    openai_reasoning_effort: str = "low"
    openai_timeout_seconds: float = 30.0

    # --- Google Drive por MCP (Hito 15) ---
    # Se obtienen con: uv run python -m scripts.drive_login. Sin las cuatro, no hay Drive.
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_refresh_token: SecretStr | None = None
    drive_root_folder_id: str | None = None

    # Zona horaria de la usuaria: se usa para decirle al modelo la fecha y hora.
    timezone: str = "Europe/Madrid"

    # --- Historial de conversación (memoria a corto plazo, Hito 5) ---
    # Cuántos mensajes recientes se envían al modelo. Cada uno se paga en cada vuelta.
    # ge=1: con 0 el recorte no recortaría nada (historial sin tope, coste sin límite).
    history_max_messages: int = Field(default=10, ge=1)
    # Horas sin escribir tras las que la conversación empieza de cero.
    history_idle_hours: float = Field(default=6.0, gt=0)

    # --- PostgreSQL (Hito 6) ---
    # SecretStr: la URL lleva la contraseña. Forma: postgresql+asyncpg://usuario:clave@host:puerto/base
    database_url: SecretStr
    # Base de pruebas (kompai_test). Opcional: sin ella, los tests de Postgres se saltan.
    test_database_url: SecretStr | None = None

    @property
    def drive_enabled(self) -> bool:
        """Drive solo se ofrece al agente si están las cuatro variables."""
        return all(
            (self.google_client_id, self.google_client_secret, self.google_refresh_token, self.drive_root_folder_id)
        )


@lru_cache
def get_settings() -> Settings:
    # Cacheado: el .env se lee una sola vez por proceso.
    return Settings()
