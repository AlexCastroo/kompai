from app.main import api_docs_settings


def test_api_docs_are_hidden_in_production():
    # En producción nadie de fuera debe ver el mapa de la API (/docs, /redoc, /openapi.json).
    assert api_docs_settings("production") == {"docs_url": None, "redoc_url": None, "openapi_url": None}


def test_api_docs_are_available_in_development():
    # {} = los valores por defecto de FastAPI (/docs, /redoc y /openapi.json activos).
    assert api_docs_settings("development") == {}


def test_drive_is_off_without_credentials():
    import httpx

    from app.config import Settings
    from app.main import make_drive_access

    assert make_drive_access(Settings(_env_file=None, google_client_id=None), httpx.AsyncClient()) is None


def test_drive_is_on_with_credentials():
    import httpx

    from app.config import Settings
    from app.main import make_drive_access

    settings = Settings(
        _env_file=None,
        google_client_id="cid",
        google_client_secret="secret",
        google_refresh_token="refresh",
        drive_root_folder_id="ROOT",
    )

    access = make_drive_access(settings, httpx.AsyncClient())

    assert access is not None and access.root_id == "ROOT"


def test_cuadrante_needs_drive():
    from app.ai.drive_tools import DriveAccess
    from app.main import make_cuadrante_access

    assert make_cuadrante_access(object(), object(), None) is None
    access = make_cuadrante_access(object(), object(), DriveAccess(object(), "ROOT"))
    assert access is not None and access.drive.root_id == "ROOT"
