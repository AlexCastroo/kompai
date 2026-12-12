"""Cliente MCP de Drive contra un servidor MCP falso (Hito 15)."""

from contextlib import nullcontext

import pytest

from app.domain.drive import DriveError
from app.infrastructure.drive_mcp import McpDrive
from tests.fake_drive_server import FOLDER, ROOT, make_fake_drive


def drive_for(server) -> McpDrive:
    # En los tests se conecta en proceso: Client(servidor) en vez de una URL.
    return McpDrive(lambda: nullcontext(server))


@pytest.fixture
def fake():
    return make_fake_drive()


@pytest.mark.anyio
async def test_create_folder_then_list_it(fake):
    server, _ = fake
    drive = drive_for(server)

    folder = await drive.create_folder("Diciembre", ROOT)

    assert folder.is_folder and folder.name == "Diciembre"
    assert [item.name for item in await drive.list_folder(ROOT)] == ["Diciembre"]


@pytest.mark.anyio
async def test_create_folder_reuses_existing(fake):
    server, files = fake
    drive = drive_for(server)

    first = await drive.create_folder("Diciembre", ROOT)
    second = await drive.create_folder("Diciembre", ROOT)

    assert first.id == second.id
    assert sum(1 for f in files.values() if f["mimeType"] == FOLDER) == 2  # ROOT + Diciembre


@pytest.mark.anyio
async def test_search_stays_inside_root(fake):
    server, files = fake
    drive = drive_for(server)
    december = await drive.create_folder("Diciembre", ROOT)
    inside = await drive.upload("María.pdf", b"%PDF", "application/pdf", december.id)
    files["OUT"] = {"id": "OUT", "title": "María.pdf", "mimeType": "application/pdf", "parentId": None, "content": b""}

    found = await drive.search("María", ROOT)

    assert [item.id for item in found] == [inside.id]


@pytest.mark.anyio
async def test_query_values_are_escaped(fake):
    server, _ = fake
    drive = drive_for(server)

    first = await drive.create_folder("Calle O'Donnell", ROOT)
    second = await drive.create_folder("Calle O'Donnell", ROOT)

    assert first.id == second.id
    queries = [args["query"] for name, args in server.calls if name == "search_files"]
    assert "title = 'Calle O\\'Donnell'" in queries[-1]


@pytest.mark.anyio
async def test_upload_sends_base64_and_keeps_pdf(fake):
    server, _ = fake

    item = await drive_for(server).upload("a.pdf", b"%PDF-1", "application/pdf", ROOT)

    assert item.name == "a.pdf" and not item.is_folder
    args = [a for name, a in server.calls if name == "create_file"][-1]
    assert args["base64Content"] == "JVBERi0x"
    assert args["contentMimeType"] == "application/pdf"
    assert args["disableConversionToGoogleType"] is True
    assert args["parentId"] == ROOT


@pytest.mark.anyio
async def test_read_returns_title_and_text(fake):
    server, _ = fake
    drive = drive_for(server)
    item = await drive.upload("nota.txt", "Hola María".encode(), "text/plain", ROOT)

    assert await drive.read(item.id) == ("nota.txt", "Hola María")


@pytest.mark.anyio
async def test_metadata_returns_item(fake):
    server, _ = fake
    drive = drive_for(server)
    folder = await drive.create_folder("Enero", ROOT)

    item = await drive.metadata(folder.id)

    assert item.name == "Enero" and item.is_folder
    assert item.url and item.modified


@pytest.mark.anyio
async def test_move_changes_the_parent(fake):
    # Prueba real: trash_file pide aprobación humana; update_file (mover) no.
    server, files = fake
    drive = drive_for(server)
    old = await drive.create_folder("Viejo", ROOT)
    bin_ = await drive.create_folder("Papelera", ROOT)

    await drive.move(old.id, bin_.id)

    assert files[old.id]["parentId"] == bin_.id
    assert [i.name for i in await drive.list_folder(ROOT)] == ["Papelera"]
    assert ("update_file", {"fileId": old.id, "parentId": bin_.id}) in server.calls


@pytest.mark.anyio
async def test_mcp_error_becomes_drive_error():
    server, _ = make_fake_drive(fail={"update_file": "boom"})

    with pytest.raises(DriveError):
        await drive_for(server).move("F1", ROOT)


@pytest.mark.anyio
async def test_ensure_root_creates_then_reuses_top_folder():
    server, files = make_fake_drive()
    del files[ROOT]  # Drive recién autorizado: aún no hay carpeta de Kompai
    drive = drive_for(server)

    first = await drive.ensure_root("Kompai")
    second = await drive.ensure_root("Kompai")

    assert first.id == second.id and first.is_folder
    assert files[first.id]["parentId"] is None  # en "Mi unidad", sin carpeta padre
