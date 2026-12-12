"""Google Drive por MCP (Hito 15): tipos y errores que usan la IA y la aplicación."""

from dataclasses import dataclass


class DriveError(Exception):
    """Drive no pudo hacer lo pedido (el mensaje se puede enseñar al modelo)."""


class DriveToolError(DriveError):
    """La herramienta de Google respondió con un error (p. ej. el archivo no existe)."""


class DriveAuthError(DriveError):
    """Se perdió el permiso de Google (refresh token revocado o caducado)."""


class DriveApprovalRequired(DriveError):
    """Google pide que una persona apruebe la acción en pantalla."""


@dataclass(frozen=True)
class DriveItem:
    id: str
    name: str
    is_folder: bool
    modified: str | None = None
    url: str | None = None
