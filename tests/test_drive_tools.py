"""Herramientas de Drive del agente (Hito 15), contra el servidor MCP falso."""

import json
from contextlib import nullcontext

import pytest

from app.ai.drive_tools import DRIVE_TOOL_DEFINITIONS, DriveAccess
from app.ai.tools import execute_tool
from app.domain.drive import DriveApprovalRequired, DriveAuthError, DriveError
from app.infrastructure.drive_mcp import McpDrive
from app.infrastructure.task_store import InMemoryTaskStore
from tests.fake_drive_server import ROOT, make_fake_drive

pytestmark = pytest.mark.anyio

ANA = "34600000001"


@pytest.fixture
def drive():
    server, files = make_fake_drive()
    access = DriveAccess(McpDrive(lambda: nullcontext(server)), ROOT)
    access.files = files  # para comprobar el "Drive" falso
    return access


async def call(drive, name: str, args: dict) -> dict:
    return await execute_tool(name, json.dumps(args), ANA, InMemoryTaskStore(), drive=drive)


def test_drive_tool_names():
    assert [t["name"] for t in DRIVE_TOOL_DEFINITIONS] == [
        "drive_list", "drive_create_folder", "drive_search", "drive_read", "drive_trash",
    ]
    assert all(t["strict"] for t in DRIVE_TOOL_DEFINITIONS)


async def test_list_root_by_default(drive):
    await call(drive, "drive_create_folder", {"name": "Diciembre", "parent_id": None})

    result = await call(drive, "drive_list", {"folder_id": None})

    assert result["ok"] is True
    [item] = result["items"]
    assert item["name"] == "Diciembre" and item["type"] == "carpeta"
    assert set(item) == {"id", "name", "type", "modified", "url"}


async def test_create_folder_tool(drive):
    month = await call(drive, "drive_create_folder", {"name": "Diciembre", "parent_id": None})
    inner = await call(drive, "drive_create_folder", {"name": "María", "parent_id": month["folder"]["id"]})

    assert month["ok"] and inner["ok"]
    assert drive.files[inner["folder"]["id"]]["parentId"] == month["folder"]["id"]


async def test_search_tool(drive):
    await call(drive, "drive_create_folder", {"name": "Cuadrantes 2027", "parent_id": None})

    result = await call(drive, "drive_search", {"text": "cuadrantes"})

    assert [i["name"] for i in result["items"]] == ["Cuadrantes 2027"]


async def test_read_tool(drive):
    item = await drive.store.upload("nota.txt", b"Hola", "text/plain", ROOT)

    result = await call(drive, "drive_read", {"file_id": item.id})

    assert result == {"ok": True, "name": "nota.txt", "content": "Hola"}


async def test_trash_moves_to_kompai_bin_and_says_what(drive):
    # Google exige aprobación humana para su papelera: Kompai usa la suya,
    # la carpeta "Papelera" dentro de Kompai (decisión de la usuaria).
    folder = await call(drive, "drive_create_folder", {"name": "Diciembre", "parent_id": None})

    result = await call(drive, "drive_trash", {"file_id": folder["folder"]["id"]})

    assert result == {"ok": True, "trashed": "Diciembre (carpeta)", "moved_to": "Papelera"}
    [bin_] = (await call(drive, "drive_list", {"folder_id": None}))["items"]
    assert bin_["name"] == "Papelera"
    inside = (await call(drive, "drive_list", {"folder_id": bin_["id"]}))["items"]
    assert [i["name"] for i in inside] == ["Diciembre"]


async def test_trash_refuses_the_bin_itself(drive):
    bin_ = await call(drive, "drive_create_folder", {"name": "Papelera", "parent_id": None})

    result = await call(drive, "drive_trash", {"file_id": bin_["folder"]["id"]})

    assert result["ok"] is False


async def test_trash_refuses_root(drive):
    result = await call(drive, "drive_trash", {"file_id": ROOT})

    assert result["ok"] is False
    assert drive.files[ROOT]["parentId"] is None


async def test_trash_unknown_id(drive):
    result = await call(drive, "drive_trash", {"file_id": "NO-EXISTE"})

    assert result["ok"] is False


class FailingStore:
    def __init__(self, error: Exception):
        self.error = error

    async def list_folder(self, folder_id):
        raise self.error

    async def metadata(self, file_id):
        raise self.error


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (DriveAuthError("x"), "He perdido el acceso a Drive; hay que volver a dar permiso."),
        (DriveError("Drive no responde ahora mismo"), "Drive no responde ahora mismo"),
    ],
)
async def test_trash_does_not_say_missing_when_drive_fails(error, message):
    # Revisión del Hito 15: sin red o sin permiso, decía "No existe ningún archivo".
    result = await call(DriveAccess(FailingStore(error), ROOT), "drive_trash", {"file_id": "F1"})

    assert result == {"ok": False, "error": message}


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (DriveAuthError("x"), "He perdido el acceso a Drive; hay que volver a dar permiso."),
        (DriveApprovalRequired("x"), "Google pide confirmar esta acción; hazlo desde Drive."),
        (DriveError("Drive no responde ahora mismo"), "Drive no responde ahora mismo"),
    ],
)
async def test_drive_errors_become_ok_false(error, message):
    result = await call(DriveAccess(FailingStore(error), ROOT), "drive_list", {"folder_id": None})

    assert result == {"ok": False, "error": message}


async def test_auth_error_message(caplog):
    result = await call(DriveAccess(FailingStore(DriveAuthError("x")), ROOT), "drive_list", {"folder_id": None})

    assert result["error"] == "He perdido el acceso a Drive; hay que volver a dar permiso."
    assert "Drive" in caplog.text  # queda en el log para arreglarlo (drive_login)


async def test_drive_tools_unknown_without_drive():
    result = await execute_tool("drive_list", json.dumps({"folder_id": None}), ANA, InMemoryTaskStore())

    assert result == {"ok": False, "error": "Herramienta desconocida: drive_list"}
