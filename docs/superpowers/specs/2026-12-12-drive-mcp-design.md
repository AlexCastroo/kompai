# Diseño: Google Drive por MCP (Hito 15, pieza a)

> **Estado: APROBADO** por la usuaria (2026-12-12), incluida la dependencia `mcp`. Revisado por un constructor independiente (2026-12-12).

## Para qué

Que Kompai trabaje con Google Drive para los cuadrantes: crear carpetas, guardar archivos (más adelante los PDF), buscarlos, leerlos y mandarlos a la papelera. Y que la usuaria **aprenda MCP de verdad**: conectarse a un servidor, listar sus herramientas, llamarlas y manejar sus errores.

Este hito es la **pieza a** de tres:

| Pieza | Qué | Hito |
|---|---|---|
| **a. Drive por MCP** | Conexión, autorización y herramientas de Drive | **este** |
| b. PDF de los cuadrantes | **Un PDF por empleada y mes**; el agente decide el diseño; el código pone datos y totales | 16 |
| c. Unirlas | "Haz el cuadrante de diciembre de María en la carpeta Diciembre" | 16 |

Las imágenes (foto del folio) van aparte, en el Hito 17.

## Decisiones de la usuaria

- **Servidor MCP oficial de Google** (`drivemcp.googleapis.com`), no uno de terceros.
- **Acceso A: Kompai solo ve lo que él crea** (permiso `drive.file`). Kompai crea su carpeta y todo lo que hay dentro; lo que se suba a mano no lo ve. En la práctica es "una carpeta y todo su contenido" con el permiso mínimo.
- **Enfoque 2: Kompai es el cliente MCP** y ofrece al modelo herramientas propias y pequeñas (no las de Google tal cual).
- **Los PDF no se editan: se regeneran** desde Postgres (la fuente de verdad) y se sustituyen.
- **El diseño del PDF lo decide el agente** (pieza b); los datos y totales los pone el código.
- **Cuenta de Google: la de la usuaria (desarrolladora) para probar.** Más adelante se cambia a la de su madre (y su móvil) repitiendo `drive_login.py`; ella dará el permiso con la usuaria configurándolo.
- **Todo por MCP, sin atajos:** si una acción no funciona por MCP, se rediseña con otras herramientas MCP (p. ej. recorrer carpetas con `parentId` en vez de `ancestors`) o se quita; **no** se llama a la API REST de Drive.

## Enfoques considerados

| Enfoque | Decisión |
|---|---|
| 1. OpenAI llama al MCP directamente (herramienta `mcp` de la API) | ❌ Para subir un PDF el modelo tendría que escribir el archivo entero en base64; además el protocolo lo haría OpenAI y no se aprende MCP |
| **2. Kompai cliente MCP + herramientas propias** | ✅ El código sube los archivos; pocos tokens; se aprende MCP |
| 3. Pasar las 12 herramientas de Google al modelo | ❌ Muchos tokens, ids y parámetros de Google en manos del modelo |

Acceso: `drive.file` (✅) frente a `drive` completo limitado por código (❌: el token abriría todo el Drive). Elegir carpeta con el selector de Google no sirve: con `drive.file` no da acceso a lo que hay dentro.

## Qué entra

1. **Autorización de Google (OAuth), una sola vez:**
   - Proyecto de Google Cloud con `drive.googleapis.com` y `drivemcp.googleapis.com` activados.
   - Cliente OAuth de tipo **aplicación de escritorio**, marcado como **"Use this client for an AI-powered agent"** (Google rechaza los que no lo están).
   - Pantalla de consentimiento **en producción**, no en pruebas: en pruebas, Google caduca el *refresh token* a los 7 días. `drive.file` es un permiso no sensible, así que no hace falta verificación de Google.
   - Script `scripts/drive_login.py`: abre el navegador, la persona da permiso, recoge el código en `localhost` y obtiene un **refresh token** (`access_type=offline`, `prompt=consent`). Después crea la carpeta raíz **"Kompai"** en Drive. Imprime el refresh token y el id de la carpeta para ponerlos en el `.env`.
2. **Token de acceso renovado solo:** con el refresh token se pide un token de acceso (dura 1 h) a `oauth2.googleapis.com/token`; se reutiliza hasta un minuto antes de caducar. Con `httpx`, sin librerías de Google.
3. **Cliente MCP** (`app/infrastructure/drive_mcp.py`): se conecta a `https://drivemcp.googleapis.com/mcp/v1self` (la versión para programas que no pueden pedir aprobación en pantalla) con la librería oficial `mcp`, transporte *Streamable HTTP*, cabecera `Authorization: Bearer <token>`. Una función para llamar a una herramienta por nombre y devolver su resultado o un error claro.
4. **Herramientas para el agente** (`app/ai/drive_tools.py`, modo estricto como las demás):

   | Herramienta | Qué hace | Herramienta MCP de Google |
   |---|---|---|
   | `drive_list(folder_id \| null)` | Lista carpetas y archivos de una carpeta (null = la carpeta "Kompai") | `search_files` con `parentId = '…'` |
   | `drive_create_folder(name, parent_id \| null)` | Crea una carpeta (null = dentro de "Kompai") | `create_file` con tipo carpeta |
   | `drive_search(text)` | Busca por nombre en lo de Kompai | `search_files` con `title contains '…'` y `'<raíz>' in ancestors` |
   | `drive_read(file_id)` | Devuelve el texto de un archivo (también PDF) | `read_file_content` |
   | `drive_trash(file_id)` | Lo manda a la papelera (recuperable 30 días) y dice qué ha borrado | `get_file_metadata` + `trash_file` |

   El código también tendrá `upload(name, data, mime, parent_id)` (`create_file` con `base64Content`), que usará la pieza c para los PDF. Este hito no da al modelo una herramienta para subir.
5. **Solo si está configurado:** como con los cuadrantes, el agente solo ofrece las herramientas de Drive si hay credenciales (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, `DRIVE_ROOT_FOLDER_ID`). Sin ellas, Kompai funciona igual que hoy.
6. **Pruebas:** un **servidor MCP falso** hecho con la misma librería (`FastMCP`), que imita las herramientas de Google en memoria. Así se prueban el cliente y las herramientas sin internet, y se practica MCP por los dos lados. Más un script de prueba real (`scripts/drive_check.py`: crear carpeta, subir un archivo de texto, listarlo, leerlo, papelera).

## Qué no entra

- Generar PDF (pieza b) y la herramienta de subir para el modelo (pieza c).
- Ver archivos que no ha creado Kompai.
- Compartir archivos, comentarios, unidades compartidas.
- Una cuenta de Google por usuaria: de momento **una sola cuenta y una sola carpeta** para todo Kompai (*decisión del asistente*: hoy solo prueba la desarrolladora; al pasar a la madre se cambia la cuenta. Si un día lo usan varias personas a la vez, subcarpeta por número de WhatsApp).
- Borrar definitivamente (solo papelera).

## Antiobjetivos (sería un fracaso aunque funcione)

- Que el token permita tocar algo fuera de lo que creó Kompai.
- Que se escriban en el log nombres o contenidos de archivos, o el token.
- Que el modelo maneje bytes de archivos.
- Que un fallo de Drive deje a la usuaria sin respuesta (la herramienta devuelve `ok: false` y el agente lo explica).

## Reglas y límites

- **La carpeta "Kompai" no se puede mandar a la papelera** (*decisión del asistente*): `drive_trash` la rechaza; romperla dejaría sin Drive hasta repetir `drive_login.py`.
- **Carpetas sin duplicados** (*decisión del asistente*): si ya hay una carpeta con ese nombre en el mismo sitio, `drive_create_folder` la devuelve en vez de crear otra (Drive permite nombres repetidos; la pieza c buscará "Diciembre" por nombre).
- **El script de prueba real trabaja en una subcarpeta propia** y la manda a la papelera al terminar (*decisión del asistente*).
- **Sin confirmación** para crear y mandar a la papelera, como en los cuadrantes. La papelera es recuperable y la herramienta dice qué ha borrado.
- **Si Google pide aprobación** (posible en `v1self` según su política): la herramienta devuelve `ok: false` con "Google pide confirmar esta acción; hazlo desde Drive".
- **Token revocado o caducado** (la persona quitó el permiso): error claro en el log y mensaje "He perdido el acceso a Drive; hay que volver a dar permiso". Arreglo: repetir `drive_login.py`.
- **Las herramientas devuelven nombres e ids, nunca enlaces internos con el token**; sí el `viewUrl` de Drive para abrir el archivo.
- **Coste:** 5 herramientas cortas ≈ +400 tokens por llamada (se suman a los +1.200 de los cuadrantes). Medir.

## Lo que comprobará la prueba real (la documentación no lo deja claro)

Si alguna falla, se rediseña la herramienta con MCP o se quita (ver "Todo por MCP").


- Que `create_file` crea carpetas con `contentMimeType = application/vnd.google-apps.folder`.
- Que `v1self` deja usar `trash_file` sin aprobación con `drive.file`.
- Que `search_files` con `'<raíz>' in ancestors` funciona con `drive.file`.

## Resultado de la prueba real (2026-12-12)

- `create_file` con `contentMimeType` = carpeta ✅; `in ancestors` ✅.
- `trash_file` **pide aprobación humana** también en `v1self` → rediseño con MCP (decisión de la usuaria): `drive_trash` mueve a la carpeta **`Kompai/Papelera`** con `update_file` (que no pide aprobación). Se recupera moviéndolo de vuelta; se vacía a mano.

## Dependencia nueva

- **`mcp`** (librería oficial de Python, v2.3): cliente y servidor MCP. Trae algunas dependencias propias (starlette, uvicorn, pyjwt…). Es lo que se quiere aprender, y la alternativa (escribir JSON-RPC a mano) no enseña el estándar.

## Lo que queda al constructor

- Abrir una sesión MCP por llamada o mantenerla abierta (empezar por una por llamada: más simple).
- Formato exacto de lo que devuelve cada herramienta al modelo (corto: nombre, id, tipo, fecha, enlace).
- Nombres internos de clases y módulos.
