from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app


def test_health_returns_ok():
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "app": "Kompai"}


def test_health_uses_configured_app_name():
    # Sustituimos la configuración para comprobar que el endpoint la usa
    # en vez de tener el nombre escrito a fuego.
    app.dependency_overrides[get_settings] = lambda: Settings(app_name="Kompai-Test")
    try:
        client = TestClient(app)
        response = client.get("/health")
    finally:
        app.dependency_overrides.clear()

    assert response.json()["app"] == "Kompai-Test"
