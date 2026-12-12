"""Servidor MCP falso que imita al de Google Drive, en memoria (Hito 15).

Hecho con la misma librería `mcp` que usa Kompai como cliente: así los tests
prueban el protocolo de verdad (en el mismo proceso, sin internet).
Solo entiende las consultas que usa McpDrive.
"""

import base64
import itertools
import re

from mcp.server.mcpserver import MCPServer

FOLDER = "application/vnd.google-apps.folder"
ROOT = "ROOT"


def _value(raw: str) -> str:
    return raw.replace("\\'", "'").replace("\\\\", "\\")


# Una cláusula de búsqueda: campo, operador y valor entre comillas simples (con escapes).
_QUOTED = r"'((?:[^'\\]|\\.)*)'"
_CLAUSES = [
    (re.compile(rf"^parentId = {_QUOTED}$"), lambda files, f, v: f.get("parentId") == v),
    (re.compile(rf"^{_QUOTED} in ancestors$"), lambda files, f, v: v in _ancestors(files, f)),
    (re.compile(rf"^title = {_QUOTED}$"), lambda files, f, v: f["title"] == v),
    (re.compile(rf"^title contains {_QUOTED}$"), lambda files, f, v: v.lower() in f["title"].lower()),
    (re.compile(rf"^mimeType = {_QUOTED}$"), lambda files, f, v: f["mimeType"] == v),
]


def _ancestors(files: dict, file: dict) -> list[str]:
    found, parent = [], file.get("parentId")
    while parent:
        found.append(parent)
        parent = files.get(parent, {}).get("parentId")
    return found


def _split_and(query: str) -> list[str]:
    """Separa por " and " fuera de las comillas (respetando \' dentro)."""
    clauses, current, quoted, i = [], "", False, 0
    while i < len(query):
        char = query[i]
        if quoted and char == "\\":
            current += query[i : i + 2]
            i += 2
            continue
        if char == "'":
            quoted = not quoted
        if not quoted and query.startswith(" and ", i):
            clauses.append(current)
            current, i = "", i + 5
            continue
        current += char
        i += 1
    return [*clauses, current]


def _matches(files: dict, file: dict, query: str) -> bool:
    for clause in _split_and(query):
        clause = clause.strip()
        if clause == "trashed = false":
            if file.get("trashed"):
                return False
            continue
        for pattern, check in _CLAUSES:
            match = pattern.match(clause)
            if match:
                if not check(files, file, _value(match.group(1))):
                    return False
                break
        else:
            raise ValueError(f"Consulta no soportada por el falso: {clause}")
    return True


def make_fake_drive(fail: dict[str, str] | None = None) -> tuple[MCPServer, dict[str, dict]]:
    """Devuelve el servidor y su "Drive" (id → archivo), con la carpeta ROOT creada."""
    fail = fail or {}
    files: dict[str, dict] = {ROOT: {"id": ROOT, "title": "Kompai", "mimeType": FOLDER, "parentId": None}}
    ids = itertools.count(1)
    calls: list[tuple[str, dict]] = []
    server = MCPServer("fake-drive")

    def check(name: str, arguments: dict) -> None:
        calls.append((name, arguments))
        if name in fail:
            raise ValueError(fail[name])

    def public(file: dict) -> dict:
        return {k: v for k, v in file.items() if k not in ("content", "trashed")} | {
            "viewUrl": f"https://drive.google.com/fake/{file['id']}",
            "modifiedTime": "2026-12-12T10:00:00Z",
        }

    @server.tool()
    def search_files(query: str, pageSize: int | None = None) -> dict:
        check("search_files", {"query": query})
        return {"files": [public(f) for f in files.values() if _matches(files, f, query)]}

    @server.tool()
    def create_file(
        title: str,
        contentMimeType: str | None = None,
        base64Content: str | None = None,
        parentId: str | None = None,
        disableConversionToGoogleType: bool | None = None,
    ) -> dict:
        check("create_file", {
            "title": title, "contentMimeType": contentMimeType, "base64Content": base64Content,
            "parentId": parentId, "disableConversionToGoogleType": disableConversionToGoogleType,
        })
        file_id = f"F{next(ids)}"
        files[file_id] = {
            "id": file_id, "title": title, "mimeType": contentMimeType or "application/octet-stream",
            "parentId": parentId, "content": base64.b64decode(base64Content) if base64Content else b"",
        }
        return public(files[file_id])

    @server.tool()
    def read_file_content(fileId: str) -> dict:
        check("read_file_content", {"fileId": fileId})
        file = files[fileId]
        return {"title": file["title"], "fileContent": file["content"].decode(errors="replace")}

    @server.tool()
    def get_file_metadata(fileId: str) -> dict:
        check("get_file_metadata", {"fileId": fileId})
        return public(files[fileId])

    @server.tool()
    def update_file(fileId: str, title: str | None = None, parentId: str | None = None) -> dict:
        args = {"fileId": fileId} | ({"title": title} if title else {}) | ({"parentId": parentId} if parentId else {})
        check("update_file", args)
        if title:
            files[fileId]["title"] = title
        if parentId:
            files[fileId]["parentId"] = parentId
        return public(files[fileId])

    @server.tool()
    def trash_file(fileId: str) -> dict:
        check("trash_file", {"fileId": fileId})
        files[fileId]["trashed"] = True
        return {}

    server.calls = calls  # para que los tests vean qué se pidió
    return server, files
