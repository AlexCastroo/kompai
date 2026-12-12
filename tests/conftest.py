import array
import asyncio
import io
import math
import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig

# Valores falsos y deterministas para los tests. Se fijan ANTES de importar
# la app, porque app.main lee la configuración al importarse.
# Las variables de entorno tienen prioridad sobre .env, así que los tests
# nunca usan credenciales reales.
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "WHATSAPP_ACCESS_TOKEN": "test-access-token",
        "WHATSAPP_PHONE_NUMBER_ID": "123456789",
        "WHATSAPP_VERIFY_TOKEN": "test-verify-token",
        "WHATSAPP_APP_SECRET": "test-app-secret",
        "OPENAI_API_KEY": "test-openai-key",
        # URL falsa (puerto 1): la app nunca se conecta en los tests. Los tests
        # de Postgres usan TEST_DATABASE_URL (del .env), con la fixture pg_url.
        "DATABASE_URL": "postgresql+asyncpg://test:test@127.0.0.1:1/test",
    }
)

# Después de fijar el entorno (leen la configuración al importarse).
from app.config import get_settings  # noqa: E402
from app.infrastructure.db import make_engine  # noqa: E402


# --- PostgreSQL de pruebas (Hito 6) ---


async def _can_connect(url: str) -> bool:
    engine = make_engine(url)
    try:
        async with engine.connect():
            return True
    except OSError:  # conexión rechazada: Docker/Postgres parado
        return False
    finally:
        await engine.dispose()


@pytest.fixture(scope="session")
def pg_url() -> str:
    """URL de la base de pruebas (kompai_test), ya migrada con Alembic.

    _can_connect y Alembic (plantilla async) usan asyncio.run(), que falla si ya
    hay un bucle de eventos en marcha: pasa cuando la pide por primera vez una
    fixture async (p. ej. con request.getfixturevalue). Por eso se ejecutan en
    un hilo aparte, que no tiene bucle propio: funciona la pida quien la pida.
    Si Postgres no está disponible, los tests que la piden se SALTAN (con aviso).
    """
    secret = get_settings().test_database_url
    if secret is None:
        pytest.skip("Postgres no disponible: falta TEST_DATABASE_URL en .env")
    url = secret.get_secret_value()
    with ThreadPoolExecutor(max_workers=1) as worker:
        if not worker.submit(asyncio.run, _can_connect(url)).result():
            pytest.skip("Postgres no disponible: docker compose up -d")
        # Si la migración falla, el test FALLA (no se salta): sería un error nuestro.
        worker.submit(_migrate, url).result()
    return url


def _migrate(url: str) -> None:
    cfg = AlembicConfig("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")


# --- Notas de voz (Hito 12) ---


def _make_ogg(seconds: float, rate: int = 48000) -> bytes:
    """Una nota de voz de prueba: un pitido en ogg/Opus, como las de WhatsApp."""
    import av

    buffer = io.BytesIO()
    with av.open(buffer, "w", format="ogg") as container:
        stream = container.add_stream("libopus", rate=rate, layout="mono")
        total = int(seconds * rate)
        samples = array.array("h", (int(9000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(total)))
        frame = av.AudioFrame(format="s16", layout="mono", samples=total)
        frame.planes[0].update(samples.tobytes())
        frame.sample_rate = rate
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    return buffer.getvalue()


@pytest.fixture
def make_ogg():
    return _make_ogg
