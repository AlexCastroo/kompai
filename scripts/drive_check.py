"""Prueba real de Google Drive por MCP, sin el agente (Hito 15).

Uso (después de scripts/drive_login.py y con el .env completo):
    uv run python -m scripts.drive_check

Trabaja en una subcarpeta "prueba-<fecha y hora>" dentro de "Kompai" y al final
la manda a la papelera. Comprueba lo que la documentación de Google no deja claro:
crear carpetas con create_file, buscar con "in ancestors" y la papelera sin aprobación.
"""

import asyncio
import sys
from datetime import datetime

import httpx

from app.config import get_settings
from app.domain.drive import DriveError
from app.main import make_drive_access


async def step(name: str, action):
    try:
        result = await action
    except DriveError as exc:
        print(f"❌ {name}: {type(exc).__name__}: {exc}")
        raise SystemExit(1) from exc
    print(f"✅ {name}")
    return result


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    settings = get_settings()
    async with httpx.AsyncClient(timeout=30) as http:
        access = make_drive_access(settings, http)
        if access is None:
            raise SystemExit("Drive no está configurado: ejecuta antes scripts/drive_login.py")
        drive, root = access.store, access.root_id

        name = f"prueba-{datetime.now():%Y%m%d-%H%M%S}"
        folder = await step("crear carpeta (create_file con tipo carpeta)", drive.create_folder(name, root))
        if not folder.is_folder:
            print("❌ create_file no creó una carpeta: revisar el campo del tipo")
        again = await step("crear la misma carpeta otra vez (reutiliza)", drive.create_folder(name, root))
        print(f"   {'✅' if again.id == folder.id else '❌'} mismo id")

        note = await step(
            "subir un archivo de texto",
            drive.upload("nota-kompai.txt", "Hola desde Kompai 🧹".encode(), "text/plain", folder.id),
        )
        listed = await step("listar la carpeta", drive.list_folder(folder.id))
        print(f"   {'✅' if any(i.id == note.id for i in listed) else '❌'} aparece el archivo")
        title, content = await step("leer el archivo", drive.read(note.id))
        print(f"   {title!r}: {content!r}")
        found = await step("buscar dentro de Kompai (in ancestors)", drive.search("nota-kompai", root))
        print(f"   {'✅' if any(i.id == note.id for i in found) else '❌'} lo encuentra")
        await step("mandar la carpeta de prueba a la papelera (sin aprobación)", drive.trash(folder.id))
        print(f"\nCarpeta Kompai: {(await drive.metadata(root)).url}")


if __name__ == "__main__":
    asyncio.run(main())
