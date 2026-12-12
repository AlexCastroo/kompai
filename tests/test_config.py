"""Validación de la configuración: valores sin sentido no deben arrancar la app."""

import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.mark.parametrize("value", [0, -1])
def test_history_max_messages_must_be_positive(value):
    # Con 0 el recorte no recortaría nada: historial sin tope y coste sin límite.
    with pytest.raises(ValidationError):
        Settings(history_max_messages=value)


@pytest.mark.parametrize("value", [0, -2])
def test_history_idle_hours_must_be_positive(value):
    with pytest.raises(ValidationError):
        Settings(history_idle_hours=value)


def test_database_url_is_secret():
    # Lleva la contraseña: no debe aparecer al imprimir la configuración (logs).
    settings = Settings(database_url="postgresql+asyncpg://kompai:s3creta@127.0.0.1:5432/kompai")

    assert "s3creta" not in repr(settings)
    assert settings.database_url.get_secret_value().endswith("/kompai")


# --- Google Drive por MCP (Hito 15) ---

DRIVE_VARS = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN", "DRIVE_ROOT_FOLDER_ID")


def test_drive_disabled_by_default(monkeypatch):
    for var in DRIVE_VARS:
        monkeypatch.delenv(var, raising=False)
    # _env_file=None: sin leer el .env de desarrollo (puede tener Drive configurado).
    assert Settings(_env_file=None).drive_enabled is False


def test_drive_enabled_with_all_four(monkeypatch):
    for var in DRIVE_VARS:
        monkeypatch.setenv(var, "x")
    settings = Settings(_env_file=None)

    assert settings.drive_enabled is True
    assert "x" not in repr(settings.google_refresh_token)  # secreto


def test_drive_disabled_if_one_is_missing(monkeypatch):
    for var in DRIVE_VARS:
        monkeypatch.setenv(var, "x")
    monkeypatch.delenv("DRIVE_ROOT_FOLDER_ID")

    assert Settings(_env_file=None).drive_enabled is False


def test_empty_google_variables_mean_no_drive():
    # En el VPS, Compose pasa las variables de Google vacías si no están en .env.
    from app.config import Settings

    settings = Settings(
        _env_file=None,
        google_client_id="",
        google_client_secret="",
        google_refresh_token="",
        drive_root_folder_id="",
    )
    assert settings.drive_enabled is False
