"""Da permiso a Kompai sobre Google Drive, una sola vez (Hito 15).

Antes, en Google Cloud (https://console.cloud.google.com), con la cuenta que dará el permiso:
  1. Crea un proyecto (p. ej. "Kompai").
  2. "APIs y servicios" → activa "Google Drive API" y "Google Drive MCP API"
     (o: gcloud services enable drive.googleapis.com drivemcp.googleapis.com).
  3. "Google Auth Platform":
     - Branding: nombre "Kompai" y tu correo.
     - Audience: "Externo" y luego "Publicar app" (EN PRODUCCIÓN). En "pruebas",
       Google caduca el permiso a los 7 días. drive.file no necesita verificación.
     - Data Access: añade el permiso .../auth/drive.file
     - Clients → Crear cliente → "Aplicación de escritorio", y marca
       "Use this client for an AI-powered agent" (sin eso, el MCP de Drive lo rechaza).
  4. Copia el ID y el secreto del cliente al .env:
       GOOGLE_CLIENT_ID=...
       GOOGLE_CLIENT_SECRET=...

Después, para cada cuenta de KOMPAI_ACCOUNTS (Hito 11):
    uv run python -m scripts.drive_login --account madre

Abre el navegador: elige la cuenta de Google de ESA persona (mejor en una ventana
de incógnito, para no dar el permiso con otra cuenta abierta) y da permiso. El
script imprime la cuenta lista para KOMPAI_ACCOUNTS (con su google_refresh_token y
su drive_root_folder_id). Crea la carpeta "Kompai" en su Drive (si ya existe una
creada por Kompai, la reutiliza).
"""

import argparse
import asyncio
import base64
import hashlib
import json
import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from app.config import ACCOUNT_NAME, get_settings
from app.infrastructure.drive_mcp import McpDrive
from app.infrastructure.google_tokens import TOKEN_URL, GoogleTokens

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
SCOPE = "https://www.googleapis.com/auth/drive.file"
ROOT_NAME = "Kompai"


def _wait_for_code(server: HTTPServer, state: str) -> str:
    """Espera a que Google redirija al navegador a 127.0.0.1 con el código."""
    received: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            query = parse_qs(urlparse(self.path).query)
            received.update({k: v[0] for k, v in query.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("Listo: ya puedes cerrar esta pestaña y volver a la terminal.".encode())

        def log_message(self, *args):  # sin ruido en la terminal
            pass

    server.RequestHandlerClass = Handler
    server.handle_request()  # una sola petición
    if received.get("state") != state:
        sys.exit("La respuesta no corresponde a esta petición (state distinto). Vuelve a intentarlo.")
    if "error" in received:
        sys.exit(f"Google no dio permiso: {received['error']}")
    return received["code"]


def account_entry(account: str, phones: list[str], refresh_token: str, root_id: str) -> str:
    """La cuenta en JSON, lista para pegar dentro de KOMPAI_ACCOUNTS (Hito 11)."""
    entry = {"phones": phones, "google_refresh_token": refresh_token, "drive_root_folder_id": root_id}
    return json.dumps({account: entry}, ensure_ascii=False)


async def main(account: str) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if not ACCOUNT_NAME.fullmatch(account):
        sys.exit(f"El nombre de cuenta {account!r} no vale: solo a-z, 0-9, - y _ (máximo 32).")
    settings = get_settings()
    if not settings.google_client_id or not settings.google_client_secret:
        sys.exit("Falta GOOGLE_CLIENT_ID o GOOGLE_CLIENT_SECRET en el .env (mira las instrucciones arriba).")
    client_id = settings.google_client_id
    client_secret = settings.google_client_secret.get_secret_value()

    # Puerto libre en 127.0.0.1: los clientes de escritorio aceptan cualquier puerto local.
    server = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    redirect_uri = f"http://127.0.0.1:{server.server_port}"
    state = secrets.token_urlsafe(16)  # comprueba que la respuesta es de ESTA petición
    # PKCE: aunque alguien viera el código, sin este secreto no podría canjearlo.
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()

    url = AUTH_URL + "?" + urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",  # para recibir el refresh token
        # consent: que lo dé aunque ya se hubiera dado permiso antes.
        # select_account: que Google pregunte con qué cuenta (cada persona, la suya).
        "prompt": "consent select_account",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    print(f"Abriendo el navegador: permiso de Drive para la cuenta {account!r}.")
    print("Elige la cuenta de Google de esa persona (mejor en una ventana de incógnito).")
    print(f"Si no se abre, copia esta dirección:\n{url}\n")
    webbrowser.open(url)
    code = await asyncio.to_thread(_wait_for_code, server, state)

    async with httpx.AsyncClient(timeout=30) as http:
        response = await http.post(TOKEN_URL, data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        })
        if response.is_error:
            sys.exit(f"Google rechazó el canje del código ({response.status_code}): {response.text}")
        refresh_token = response.json().get("refresh_token")
        if not refresh_token:
            sys.exit("Google no devolvió refresh token. Quita el acceso de Kompai en tu cuenta y repite.")

        drive = McpDrive.for_google(GoogleTokens(http, client_id, client_secret, refresh_token))
        root = await drive.ensure_root(ROOT_NAME)

    # Sus móviles, si la cuenta ya está en el .env; si no, hay que ponerlos.
    current = settings.kompai_accounts.get(account)
    phones = current.phones if current else ["NUMERO_SIN_+"]
    print(f"✅ Permiso concedido. En KOMPAI_ACCOUNTS (el .env del VPS), la cuenta {account!r} queda así:")
    print(account_entry(account, phones, refresh_token, root.id))
    print("⚠️ Lleva un token secreto: no lo pegues en ningún chat.")
    print(f"Carpeta: {root.url}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Permiso de Google Drive para una cuenta de Kompai.")
    parser.add_argument("--account", required=True, help="Nombre de la cuenta en KOMPAI_ACCOUNTS (p. ej. madre)")
    asyncio.run(main(parser.parse_args().account))
