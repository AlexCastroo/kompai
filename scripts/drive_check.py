"""Prueba real de Google Drive por MCP, sin el agente (Hito 15).

Uso (después de scripts/drive_login.py y con la cuenta en KOMPAI_ACCOUNTS):
    uv run python -m scripts.drive_check NOMBRE_DE_LA_CUENTA

Trabaja en una subcarpeta "prueba-<fecha y hora>" dentro de "Kompai" y al final
la mueve a "Kompai/Papelera" (la papelera de Google pide aprobación humana: la
prueba real lo mostró). Comprueba crear carpetas con create_file, subir, leer,
buscar con "in ancestors" y mover con update_file.
"""

import asyncio
import sys
from datetime import datetime

import httpx

from app.config import get_settings
from app.domain.drive import DriveError
from app.main import make_account_tools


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
    if len(sys.argv) != 2:
        raise SystemExit("Uso: uv run python -m scripts.drive_check NOMBRE_DE_LA_CUENTA")
    settings = get_settings()
    async with httpx.AsyncClient(timeout=30) as http:
        # Sin almacenes: aquí solo se usa el Drive, no el PDF.
        tools = make_account_tools(settings, http, None, None).get(sys.argv[1])
        if tools is None:
            raise SystemExit(f"La cuenta {sys.argv[1]!r} no tiene Drive: ejecuta antes scripts/drive_login.py --account")
        access = tools.drive
        drive, root = access.store, access.root_id

        name = f"prueba-{datetime.now():%Y%m%d-%H%M%S}"
        folder = await step("crear carpeta (create_file con tipo carpeta)", drive.create_folder(name, root))
        if not folder.is_folder:
            print("❌ create_file no creó una carpeta: revisar el campo del tipo")
        again = await step("crear la misma carpeta otra vez (reutiliza)", drive.create_folder(name, root))
        print(f"   {'✅' if again.id == folder.id else '❌'} mismo id")

        note = await step(
            "subir un archivo de texto",
            drive.upload("nota-kompai.txt", "Hola desde Kompai 🧹".encode(), "text/plain; charset=utf-8", folder.id),
        )
        listed = await step("listar la carpeta", drive.list_folder(folder.id))
        print(f"   {'✅' if any(i.id == note.id for i in listed) else '❌'} aparece el archivo")
        title, content = await step("leer el archivo", drive.read(note.id))
        print(f"   {title!r}: {content!r}")
        found = await step("buscar dentro de Kompai (in ancestors)", drive.search("nota-kompai", root))
        print(f"   {'✅' if any(i.id == note.id for i in found) else '❌'} lo encuentra")
        bin_ = await step("carpeta Papelera de Kompai", drive.create_folder("Papelera", root))
        await step("mover la carpeta de prueba a la Papelera (update_file)", drive.move(folder.id, bin_.id))
        print(f"\nCarpeta Kompai: {(await drive.metadata(root)).url}")


if __name__ == "__main__":
    asyncio.run(main())
