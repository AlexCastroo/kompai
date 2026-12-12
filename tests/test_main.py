from app.main import api_docs_settings


def test_api_docs_are_hidden_in_production():
    # En producción nadie de fuera debe ver el mapa de la API (/docs, /redoc, /openapi.json).
    assert api_docs_settings("production") == {"docs_url": None, "redoc_url": None, "openapi_url": None}


def test_api_docs_are_available_in_development():
    # {} = los valores por defecto de FastAPI (/docs, /redoc y /openapi.json activos).
    assert api_docs_settings("development") == {}


def test_cuadrante_needs_drive():
    from app.ai.drive_tools import DriveAccess
    from app.main import make_cuadrante_access

    assert make_cuadrante_access(object(), object(), None) is None
    access = make_cuadrante_access(object(), object(), DriveAccess(object(), "ROOT"))
    assert access is not None and access.drive.root_id == "ROOT"


# --- Drive por cuenta (Hito 11) ---


def test_each_account_with_drive_gets_its_own_tools():
    import httpx

    from app.config import Settings
    from app.main import make_account_tools

    def drive(root):
        return {"google_refresh_token": "t", "drive_root_folder_id": root}

    settings = Settings(
        _env_file=None,
        google_client_id="id",
        google_client_secret="secret",
        kompai_accounts={
            "alex": {"phones": ["34600000001"], **drive("R1")},
            "madre": {"phones": ["34600000002"], **drive("R2")},
            "prima": {"phones": ["34600000003"]},  # aún sin permiso de Drive
        },
    )

    tools = make_account_tools(settings, httpx.AsyncClient(), object(), object())

    assert tools["alex"].drive.root_id == "R1"
    assert tools["madre"].drive.root_id == "R2"
    assert tools["madre"].cuadrante.drive is tools["madre"].drive
    assert "prima" not in tools


def test_no_drive_without_google_client():
    import httpx

    from app.config import Settings
    from app.main import make_account_tools

    settings = Settings(
        _env_file=None,
        kompai_accounts={"alex": {"phones": ["34600000001"], "google_refresh_token": "t", "drive_root_folder_id": "R"}},
    )

    assert make_account_tools(settings, httpx.AsyncClient(), object(), object()) == {}
