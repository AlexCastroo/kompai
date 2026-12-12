import re
from functools import lru_cache
from typing import Literal, Self

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ACCOUNT_NAME = re.compile(r"[a-z0-9_-]{1,32}")
PHONE = re.compile(r"\d{6,15}")  # como lo manda WhatsApp: solo dígitos, sin "+"


class AccountConfig(BaseModel):
    """Una persona (Hito 11): sus móviles y, si ha dado permiso, su Google Drive."""

    phones: list[str] = Field(min_length=1)
    google_refresh_token: SecretStr | None = None
    drive_root_folder_id: str | None = None

    @property
    def has_drive(self) -> bool:
        return self.google_refresh_token is not None and self.drive_root_folder_id is not None


class Settings(BaseSettings):
    """Configuración de la aplicación.

    Los valores se leen (por orden de prioridad) de variables de entorno,
    del fichero .env y, si no existen, de los valores por defecto.
    Pydantic valida los tipos: un ENVIRONMENT inválido falla al arrancar.
    Los campos sin valor por defecto son obligatorios: si faltan, la app no arranca.
    """

    # hide_input_in_errors: un error de configuración sale en el log; sin esto mostraría
    # trozos de los valores (tokens de Drive, contraseña de la base).
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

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
    # El cliente OAuth de Kompai (común). El permiso de cada persona va en su cuenta.
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None

    # --- Cuentas (Hito 11) ---
    # JSON: {"madre": {"phones": ["346..."], "google_refresh_token": "...", "drive_root_folder_id": "..."}}
    # Solo responden los números de alguna cuenta. Vacío en desarrollo: cada número
    # es su propia cuenta, sin Drive. En producción es obligatorio.
    kompai_accounts: dict[str, AccountConfig] = {}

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

    @model_validator(mode="after")
    def _check_accounts(self) -> Self:
        if self.environment == "production" and not self.kompai_accounts:
            raise ValueError("Falta KOMPAI_ACCOUNTS: sin cuentas, nadie podría usar Kompai")
        owner: dict[str, str] = {}
        for name, account in self.kompai_accounts.items():
            if not ACCOUNT_NAME.fullmatch(name):
                raise ValueError(f"Cuenta {name!r}: el nombre solo puede llevar a-z, 0-9, - y _")
            if (account.google_refresh_token is None) != (account.drive_root_folder_id is None):
                raise ValueError(
                    f"Cuenta {name!r}: google_refresh_token y drive_root_folder_id van juntos (o ninguno)"
                )
            for phone in account.phones:
                if not PHONE.fullmatch(phone):
                    raise ValueError(f"Cuenta {name!r}: los números van solo con dígitos, sin '+' ni espacios")
                if phone in owner:
                    raise ValueError(f"Un número está en dos cuentas ({owner[phone]!r} y {name!r})")
                owner[phone] = name
        return self

@lru_cache
def get_settings() -> Settings:
    # Cacheado: el .env se lee una sola vez por proceso.
    return Settings()
