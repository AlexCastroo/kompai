# Hito 15: Google Drive por MCP

**Objetivo:** que Kompai trabaje con Google Drive (carpetas, archivos, búsqueda, lectura, papelera) como **cliente MCP** del servidor oficial de Google, y aprender MCP de verdad. Es la pieza a; el PDF de los cuadrantes (un PDF por empleada y mes) es la pieza b/c (Hito 16).

Diseño: [../superpowers/specs/2026-12-12-drive-mcp-design.md](../superpowers/specs/2026-12-12-drive-mcp-design.md) · Plan: [../superpowers/plans/2026-12-12-hito-15-drive-mcp.md](../superpowers/plans/2026-12-12-hito-15-drive-mcp.md)

## Cómo funciona

```
Usuaria: "crea la carpeta Cuadrantes 2027"
  → agente (gpt-5.4-mini) pide drive_create_folder{name, parent_id: null}
  → drive_tools.py: null = carpeta "Kompai" (DRIVE_ROOT_FOLDER_ID)
  → McpDrive: GoogleTokens da un token de acceso (renovado con el refresh token)
      → sesión MCP (mcp.Client + Streamable HTTP, Bearer) con drivemcp.googleapis.com/mcp/v1self
      → search_files (¿ya existe?) → create_file (tipo carpeta)
  → {"ok": true, "folder": {...}} → "Hecho: creada la carpeta…"
```

## Decisiones

| Decisión | Por qué |
|---|---|
| **Servidor MCP oficial de Google** (usuaria) | Sin terceros; disponible para todos desde el 24-11-2026 |
| **Permiso `drive.file`: Kompai solo ve lo que crea** (usuaria, opción A) | Google no tiene permiso "solo esta carpeta"; elegir carpeta con el selector no da acceso a su contenido |
| **Kompai cliente MCP con 5 herramientas propias** (usuaria, enfoque 2) | El código sube los archivos (el modelo nunca toca bytes); pocos tokens; se aprende el protocolo |
| **Todo por MCP, sin API REST** (usuaria) | Si algo no va por MCP, se rediseña con MCP o se quita |
| **Papelera propia: `Kompai/Papelera`** (usuaria, tras la prueba real) | `trash_file` exige aprobación humana, también en `v1self`; `update_file` (mover) no. Se recupera moviéndolo de vuelta; se vacía a mano |
| **No aprobar automáticamente** lo que Google pide confirmar | Google lo pide para que decida una persona; Kompai rechaza y lo explica |
| Una sesión MCP por llamada | Lo más simple; cuesta ~1–2 s por acción |
| Carpetas sin duplicados; la raíz y la Papelera no se pueden mandar a la Papelera | Drive permite nombres repetidos; sin la raíz, Drive deja de funcionar |
| Cuenta de la desarrolladora para probar | Para pasar a la madre: repetir `drive_login.py` con su cuenta |

## Configuración (una vez)

Pasos detallados en el docstring de [`scripts/drive_login.py`](../../scripts/drive_login.py): proyecto de Google Cloud, activar `drive.googleapis.com` y `drivemcp.googleapis.com`, consentimiento **externo y publicado** (en pruebas, el permiso caduca a los 7 días y solo entran los testers), cliente **"Aplicación de escritorio"** marcado como **agente de IA**.

Problemas encontrados al configurar:
- `Error 403: access_denied` ("kompai no ha completado el proceso de verificación"): la app estaba en pruebas → **Publicar app**. Con `drive.file` no hace falta verificación.
- Google puede pedir enlaces de privacidad y condiciones al publicar: eran opcionales.

## Prueba real (2026-12-12, Drive de la desarrolladora)

`uv run python -m scripts.drive_check`:

| Paso | Resultado |
|---|---|
| Crear carpeta con `create_file` (`contentMimeType` = carpeta) | ✅ |
| Crear la misma carpeta otra vez | ✅ reutiliza (mismo id) |
| Subir `.txt` y **PDF** (base64, `disableConversionToGoogleType`) | ✅ el PDF sigue siendo PDF |
| Leer (`read_file_content`), también **PDF** | ✅ devuelve su texto |
| Buscar con `'<raíz>' in ancestors` | ✅ |
| Mover con `update_file` | ✅ sin aprobación |
| Papelera de Google (`trash_file`) | ❌ pide aprobación humana → Papelera propia |
| Subir con el Drive lleno | ❌ "The user's Drive storage quota has been exceeded" (lo borrado ocupa hasta vaciar la papelera) |

Agente (`uv run python -m scripts.ask_ai --drive`):
- "Crea en Drive una carpeta Cuadrantes 2027 y dentro otra Enero" → 2 llamadas a `drive_create_folder` encadenando el id ✅
- "¿Qué hay en mi carpeta de Drive?" → `drive_list` ✅
- "Borra la carpeta Pruebas Kompai" → `drive_search` + `drive_trash` → "la he mandado a la Papelera" ✅

**Coste:** ~1.280 tokens de entrada en la 1.ª vuelta con Drive (sin cuadrantes) frente a ~840 sin herramientas extra: **+~440 tokens por llamada**. Cada acción de Drive tarda 1,5–5 s (la papelera hace 3 llamadas MCP).

## Revisión independiente

Lista para fusionar tras dos arreglos:
- **401 del servidor MCP = permiso perdido:** el SDK de `mcp` convierte el 401 en un error genérico, así que con el permiso quitado Kompai decía "Drive no responde" hasta una hora. Ahora un *event hook* de `httpx2` ve el 401, descarta el token (`GoogleTokens.invalidate`) y responde "He perdido el acceso a Drive…".
- **`drive_trash` ya no dice "No existe" ante cualquier fallo:** solo cuando Google responde con error de herramienta (`DriveToolError`); sin red o sin permiso, sale el mensaje correcto.

## Pendientes menores

- Un emoji en un `.txt` vuelve estropeado al leerlo (`read_file_content`), incluso con `charset=utf-8`. No afecta a los PDF.
- Una vez, una llamada dio "Drive no responde" y al repetirla funcionó: sin reintentos automáticos de momento.
- `drive_read` devuelve el texto completo (un PDF enorme gastaría muchos tokens); las búsquedas devuelven como máximo 100 resultados.
- Sin test del camino de aprobación (elicitation) con el servidor falso, ni de nombres con barra invertida.
- Si alguien pusiera `LOG_LEVEL=DEBUG`, el logger de `mcp` escribiría el contenido de los mensajes.
- Los scripts importan `app.main` (configura el log del servidor).
- **Seguridad (previo, Hito 11):** sin lista de números autorizados, cualquiera que escriba al WhatsApp podría usar Drive cuando la app de Meta se publique.

## Archivos

- `app/domain/drive.py` → `DriveItem`, `DriveError`, `DriveAuthError`, `DriveApprovalRequired`
- `app/infrastructure/google_tokens.py` → `GoogleTokens.access_token()`
- `app/infrastructure/drive_mcp.py` → `McpDrive` (cliente MCP)
- `app/ai/drive_tools.py` → 5 herramientas, `DriveAccess`
- `app/ai/tools.py`, `app/ai/agent.py`, `app/ai/prompts.py` (`DRIVE_RULES`), `app/main.py` (`make_drive_access`), `app/config.py`
- `tests/fake_drive_server.py` → servidor MCP falso (`MCPServer`) para los tests
- `scripts/drive_login.py`, `scripts/drive_check.py`, `scripts/ask_ai.py --drive`
