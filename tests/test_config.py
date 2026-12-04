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
