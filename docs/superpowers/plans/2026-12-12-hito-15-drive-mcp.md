# Hito 15: Google Drive por MCP — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Kompai se conecta como cliente MCP al servidor oficial de Google Drive y ofrece al agente 5 herramientas (listar, crear carpeta, buscar, leer, papelera) limitadas a lo que crea Kompai.

**Architecture:** `GoogleTokens` renueva el token de acceso con el refresh token (httpx). `McpDrive` abre una sesión MCP por llamada (`mcp.Client` + `streamable_http_client` con cabecera Bearer) contra `v1self` y traduce las herramientas de Google a métodos con tipos propios. `drive_tools.py` define las herramientas estrictas del agente y su registro; `execute_tool` y `Agent` las ofrecen solo si Drive está configurado. Los tests usan un servidor MCP falso en memoria (`MCPServer`) conectado en proceso.

**Tech Stack:** Python 3.13, `mcp` 2.3 (ya en `pyproject.toml`, usa `httpx2`), httpx, Pydantic v2, pytest + anyio.

**Spec:** `docs/superpowers/specs/2026-12-12-drive-mcp-design.md`

## Global Constraints

- Servidor: `https://drivemcp.googleapis.com/mcp/v1self`. Permiso: solo `https://www.googleapis.com/auth/drive.file`.
- **Todo por MCP:** nunca llamar a la API REST de Drive. Si una herramienta de Google no funciona, rediseñar con otras herramientas MCP o quitarla.
- Herramientas de Google y argumentos (de su referencia): `search_files{query, pageSize}`, `create_file{title, contentMimeType, base64Content?, parentId?, disableConversionToGoogleType?}`, `read_file_content{fileId}`, `get_file_metadata{fileId}`, `trash_file{fileId}`. Objeto File: `id, title, mimeType, parentId, viewUrl, modifiedTime`. Carpeta = `application/vnd.google-apps.folder`. Consultas: `parentId = 'ID'`, `'ID' in ancestors`, `title = 'x'`, `title contains 'x'`, `mimeType = '…'`, `trashed = false`; valores entre comillas simples.
- Variables: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` (SecretStr), `GOOGLE_REFRESH_TOKEN` (SecretStr), `DRIVE_ROOT_FOLDER_ID`. Drive activo solo si están las cuatro.
- Nunca en el log: tokens, nombres ni contenidos de archivos. Solo nombre de herramienta, `ok` y códigos de error.
- La carpeta raíz no se manda a la papelera. Carpetas sin duplicados (mismo nombre y padre → se reutiliza).
- Errores para la usuaria: aprobación pedida → `"Google pide confirmar esta acción; hazlo desde Drive."`; permiso perdido → `"He perdido el acceso a Drive; hay que volver a dar permiso."`.
- Sin confirmación previa para crear ni papelera; `drive_trash` dice qué ha mandado a la papelera.

## Review Focus

1. Nombres con comilla simple o barra invertida (`Calle O'Donnell`) en `drive_search`/`drive_create_folder`: la consulta de Google no se rompe ni se inyecta → test `test_query_values_are_escaped` (Task 2).
2. Google devuelve `is_error` o una excepción de transporte (red caída, 401): la herramienta devuelve `ok: false` con texto claro, la usuaria recibe respuesta → `test_mcp_error_becomes_drive_error`, `test_drive_errors_become_ok_false` (Tasks 2, 3).
3. Refresh token revocado (`invalid_grant`): `DriveAuthError` → mensaje de permiso perdido, no "error interno" → `test_revoked_refresh_token_raises_auth_error` (Task 1) y `test_auth_error_message` (Task 3).
4. Dos peticiones a la vez con el token caducado: solo una renovación → `test_concurrent_calls_refresh_once` (Task 1).
5. `drive_trash` con el id de la raíz o con un id que no existe: rechazo claro, nada se borra → `test_trash_refuses_root`, `test_trash_unknown_id` (Task 3).

---

### Task 1: Configuración y token de acceso

**Files:**
- Modify: `app/config.py`, `.env.example`
- Create: `app/domain/drive.py`, `app/infrastructure/google_tokens.py`
- Test: `tests/test_google_tokens.py`, `tests/test_config.py`

**Interfaces:**
- Produces:
  - `app/domain/drive.py`: `class DriveError(Exception)`, `class DriveAuthError(DriveError)`, `class DriveApprovalRequired(DriveError)`, `@dataclass(frozen=True) class DriveItem(id: str, name: str, is_folder: bool, modified: str | None, url: str | None)`.
  - `Settings.google_client_id: str | None = None`, `google_client_secret: SecretStr | None = None`, `google_refresh_token: SecretStr | None = None`, `drive_root_folder_id: str | None = None`, propiedad `drive_enabled -> bool` (las cuatro presentes).
  - `GoogleTokens(http: httpx.AsyncClient, client_id: str, client_secret: str, refresh_token: str, clock: Callable[[], float] = time.monotonic)` con `async def access_token(self) -> str`. Constante `TOKEN_URL = "https://oauth2.googleapis.com/token"`.

- [ ] **Step 1: Tests que fallan** (`tests/test_google_tokens.py`, httpx `MockTransport`, reloj falso):
  - `test_first_call_refreshes_and_returns_token`: POST a `TOKEN_URL` con form `grant_type=refresh_token`, `client_id`, `client_secret`, `refresh_token`; respuesta `{"access_token": "A1", "expires_in": 3599}` → devuelve `"A1"`.
  - `test_token_is_reused_until_a_minute_before_expiry`: reloj en 0 → "A1"; reloj en 3500 → sigue "A1" (1 POST); reloj en 3540 → nuevo POST → "A2".
  - `test_concurrent_calls_refresh_once`: `asyncio.gather` de 5 `access_token()` → 1 POST.
  - `test_revoked_refresh_token_raises_auth_error`: respuesta 400 `{"error": "invalid_grant"}` → `DriveAuthError`.
  - `test_other_token_errors_raise_drive_error`: 500 → `DriveError` (no `DriveAuthError`).
  - `test_token_is_not_logged` (caplog DEBUG): ni "A1" ni el refresh token en el log.
  - En `tests/test_config.py`: `test_drive_disabled_by_default` y `test_drive_enabled_with_all_four` (monkeypatch de las 4 variables).
- [ ] **Step 2:** `uv run pytest tests/test_google_tokens.py tests/test_config.py -q` → FAIL (módulos/atributos no existen).
- [ ] **Step 3: Implementar.** `asyncio.Lock` alrededor de la renovación; caduca en `clock() + expires_in - 60`. En `.env.example`, bloque comentado "Google Drive por MCP (Hito 15)" con las 4 variables y "se obtienen con `uv run python -m scripts.drive_login`".
- [ ] **Step 4:** mismo comando → PASS; `uv run pytest -q` → todo verde.
- [ ] **Step 5: Commit** `Hito 15: configuración de Drive y renovación del token de Google`.

---

### Task 2: Cliente MCP de Drive + servidor MCP falso

**Files:**
- Create: `app/infrastructure/drive_mcp.py`, `tests/fake_drive_server.py`
- Test: `tests/test_drive_mcp.py`

**Interfaces:**
- Consumes: `GoogleTokens.access_token()`, `DriveItem`, `DriveError`, `DriveAuthError`, `DriveApprovalRequired` (Task 1).
- Produces:
  - `DRIVE_MCP_URL = "https://drivemcp.googleapis.com/mcp/v1self"`, `FOLDER_MIME = "application/vnd.google-apps.folder"`.
  - `McpDrive(connect: Callable[[], AbstractAsyncContextManager[Any]])` — `connect()` da lo que se pasa a `mcp.Client(...)`. Constructor de producción: `McpDrive.for_google(tokens: GoogleTokens) -> McpDrive` (cada llamada: token → `httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})` → `streamable_http_client(DRIVE_MCP_URL, http_client=...)`; cierra el cliente httpx2 al terminar).
  - Métodos: `list_folder(folder_id: str) -> list[DriveItem]`, `find_folder(name: str, parent_id: str) -> DriveItem | None`, `create_folder(name: str, parent_id: str) -> DriveItem` (reutiliza si existe), `search(text: str, root_id: str) -> list[DriveItem]`, `read(file_id: str) -> tuple[str, str]` (título, texto), `metadata(file_id: str) -> DriveItem`, `trash(file_id: str) -> None`, `upload(name: str, data: bytes, mime: str, parent_id: str) -> DriveItem` (base64 + `disableConversionToGoogleType=True`).
  - Interno `async def _call(name: str, arguments: dict) -> dict`: una sesión `mcp.Client` por llamada; resultado = `structured_content` si es dict, si no `json.loads` del primer bloque de texto; `is_error` → `DriveError(texto)`; `elicitation_callback` que **rechaza** → `DriveApprovalRequired`; 401/`invalid_token` → `DriveAuthError`; otra excepción de transporte → `DriveError("Drive no responde")`.
  - `tests/fake_drive_server.py`: `make_fake_drive() -> tuple[MCPServer, dict[str, dict]]` — `MCPServer` (`from mcp.server.mcpserver import MCPServer`) con las 5 herramientas de Google sobre un dict en memoria `id → File`. Su `search_files` entiende solo las cláusulas que usa `McpDrive` (unidas con `and`): `parentId = '…'`, `'…' in ancestors`, `title = '…'`, `title contains '…'`, `mimeType = '…'`, `trashed = false`. Una herramienta del falso puede configurarse para devolver error (`fail={"trash_file": "boom"}`).

- [ ] **Step 1: Tests que fallan** (`tests/test_drive_mcp.py`; `McpDrive(lambda: nullcontext(server))`, conexión en proceso):
  - `test_create_folder_then_list_it`: `create_folder("Diciembre", ROOT)` → `DriveItem(is_folder=True, name="Diciembre")`; `list_folder(ROOT)` la contiene.
  - `test_create_folder_reuses_existing`: dos veces el mismo nombre/padre → mismo id; 1 carpeta en el falso.
  - `test_search_stays_inside_root`: archivo "María.pdf" dentro de ROOT/Diciembre y otro "María.pdf" fuera de ROOT → `search("María", ROOT)` devuelve solo el de dentro.
  - `test_query_values_are_escaped`: `create_folder("Calle O'Donnell", ROOT)` dos veces → reutiliza (la consulta enviada contiene `O\'Donnell`).
  - `test_upload_sends_base64_and_keeps_pdf`: `upload("a.pdf", b"%PDF-1", "application/pdf", ROOT)` → el falso recibe `base64Content == "JVBERi0x"`, `contentMimeType == "application/pdf"`, `disableConversionToGoogleType is True`.
  - `test_read_returns_title_and_text`, `test_trash_removes_from_listing`.
  - `test_mcp_error_becomes_drive_error`: falso con `fail={"trash_file": "boom"}` → `DriveError`.
- [ ] **Step 2:** `uv run pytest tests/test_drive_mcp.py -q` → FAIL.
- [ ] **Step 3: Implementar** `McpDrive` y el falso. Escape de valores en consultas: `\` → `\\`, `'` → `\'`.
- [ ] **Step 4:** → PASS; suite completa verde.
- [ ] **Step 5: Commit** `Hito 15: cliente MCP de Drive (y servidor MCP falso para los tests)`.

---

### Task 3: Herramientas del agente y conexión con el Agent

**Files:**
- Create: `app/ai/drive_tools.py`
- Modify: `app/ai/tools.py`, `app/ai/agent.py`, `app/ai/prompts.py`, `app/main.py`, `app/api/whatsapp_webhook.py`
- Test: `tests/test_drive_tools.py`, `tests/test_agent.py`, `tests/test_prompts.py`

**Interfaces:**
- Consumes: `McpDrive` (Task 2), errores (Task 1).
- Produces:
  - `@dataclass(frozen=True) class DriveAccess(store: McpDrive, root_id: str)` en `drive_tools.py`.
  - `DRIVE_TOOL_DEFINITIONS` (estrictas, como las de cuadrantes): `drive_list{folder_id: string|null}`, `drive_create_folder{name: string, parent_id: string|null}`, `drive_search{text: string}`, `drive_read{file_id: string}`, `drive_trash{file_id: string}`. `null` = carpeta raíz "Kompai".
  - `DRIVE_REGISTRY = {nombre: (ArgsModel, handler)}`, handlers `async (args, user_id, drive: DriveAccess) -> dict`. Ítems al modelo: `{"id","name","type": "carpeta"|"archivo","modified","url"}`.
  - `execute_tool(..., cleanings=None, drive: DriveAccess | None = None)`: despacha `DRIVE_REGISTRY` si `drive`; captura `DriveAuthError` → `{"ok": False, "error": "He perdido el acceso a Drive; hay que volver a dar permiso."}` (y `logger.error` sin detalles), `DriveApprovalRequired` → mensaje de aprobación, `DriveError` → `{"ok": False, "error": str(exc)}`.
  - `Agent(..., drive: DriveAccess | None = None)`: añade `DRIVE_TOOL_DEFINITIONS` y `build_instructions(..., with_drive=True)` añade `DRIVE_RULES`.
  - `DRIVE_RULES` (en `prompts.py`): todo vive en la carpeta "Kompai"; usar los ids que devuelven las herramientas, nunca inventarlos; para "la carpeta X" primero `drive_list`/`drive_search`; tras `drive_trash`, decir qué se ha mandado a la papelera; compartir enlaces `url` cuando los pida.
  - `app.state.drive`: `DriveAccess(McpDrive.for_google(GoogleTokens(...)), settings.drive_root_folder_id)` si `settings.drive_enabled`, si no `None`; `get_agent` pasa `drive=request.app.state.drive`.

- [ ] **Step 1: Tests que fallan:**
  - `tests/test_drive_tools.py` (con el falso de Task 2): `test_drive_tool_names`, `test_list_root_by_default` (`folder_id: null` → contenido de ROOT), `test_create_folder_tool`, `test_search_tool`, `test_read_tool`, `test_trash_says_what_was_trashed` (`{"ok": True, "trashed": "Diciembre (carpeta)"}`), `test_trash_refuses_root` (`ok: False`, la raíz sigue), `test_trash_unknown_id` (`ok: False`), `test_drive_errors_become_ok_false`, `test_auth_error_message` (store que lanza `DriveAuthError` → mensaje exacto), `test_drive_tools_unknown_without_drive` ("Herramienta desconocida: drive_list").
  - `tests/test_agent.py`: `test_agent_without_drive_does_not_offer_drive_tools`, `test_agent_with_drive_offers_drive_tools`.
  - `tests/test_prompts.py`: `test_drive_rules_only_when_enabled`.
- [ ] **Step 2:** `uv run pytest tests/test_drive_tools.py tests/test_agent.py tests/test_prompts.py -q` → FAIL.
- [ ] **Step 3: Implementar** y conectar en `main.py` / webhook.
- [ ] **Step 4:** → PASS; suite completa verde.
- [ ] **Step 5: Commit** `Hito 15: el agente usa Drive por MCP (5 herramientas)`.

---

### Task 4: Login, prueba real y documentación

**Files:**
- Create: `scripts/drive_login.py`, `scripts/drive_check.py`, `docs/hitos/15-drive-mcp.md`, `docs/conceptos/mcp.md`, `docs/conceptos/oauth-google.md`
- Modify: `docs/ESTADO.md`, `scripts/ask_ai.py` (flag `--drive`)

**Interfaces:**
- Consumes: todo lo anterior.

- [ ] **Step 1: `drive_login.py`** (sin tests: interactivo). Lee `GOOGLE_CLIENT_ID`/`SECRET` del `.env`; servidor `http.server` en `127.0.0.1` puerto libre; abre `https://accounts.google.com/o/oauth2/v2/auth` con `scope=drive.file`, `access_type=offline`, `prompt=consent`, `redirect_uri=http://127.0.0.1:<puerto>`, `state` aleatorio (comprobarlo) y PKCE S256; canjea el código en `TOKEN_URL`; crea la carpeta raíz "Kompai" con `McpDrive` (reutiliza si existe); imprime `GOOGLE_REFRESH_TOKEN=…` y `DRIVE_ROOT_FOLDER_ID=…`. Incluye en el docstring los pasos de Google Cloud: proyecto, activar `drive.googleapis.com` y `drivemcp.googleapis.com`, consentimiento externo **en producción**, cliente "Aplicación de escritorio" con "Use this client for an AI-powered agent".
- [ ] **Step 2: `drive_check.py`**: subcarpeta `prueba-<fecha-hora>` en la raíz → `upload` de un `.txt` → `list_folder` → `read` → `search` → `trash` de la subcarpeta. Imprime ✅/❌ por paso, incluido si `create_file` hizo carpeta, si `trash_file` pidió aprobación y si `in ancestors` encontró el archivo.
- [ ] **Step 3: `ask_ai.py --drive`**: si `drive_enabled`, pasa `DriveAccess` al Agent.
- [ ] **Step 4: Prueba real con la usuaria** (necesita que ella configure Google Cloud y ejecute `drive_login`): `drive_check` y `ask_ai --drive` con "crea la carpeta Cuadrantes 2027" y "¿qué hay en Drive?". Si alguna comprobación falla → rediseñar con MCP o quitar la herramienta (regla global) y anotarlo como `Ruling`.
- [ ] **Step 5: Docs.** Hito (decisiones, resultados de `drive_check`, coste en tokens medido con `ask_ai`), conceptos `mcp.md` (cliente/servidor, herramientas, transporte Streamable HTTP, elicitation, v1 vs v1self) y `oauth-google.md` (cliente, consentimiento, refresh vs access token, PKCE, por qué "en producción"), `ESTADO.md`.
- [ ] **Step 6:** `uv run pytest -q` verde. **Commit** `Hito 15: login de Google, prueba real y documentación`.
