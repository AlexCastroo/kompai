from app.main import api_docs_settings


def test_api_docs_are_hidden_in_production():
    # En producción nadie de fuera debe ver el mapa de la API (/docs, /redoc, /openapi.json).
    assert api_docs_settings("production") == {"docs_url": None, "redoc_url": None, "openapi_url": None}


def test_api_docs_are_available_in_development():
    # {} = los valores por defecto de FastAPI (/docs, /redoc y /openapi.json activos).
    assert api_docs_settings("development") == {}
