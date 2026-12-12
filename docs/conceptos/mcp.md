# MCP (Model Context Protocol)

## Qué es

Un **protocolo estándar** para que una aplicación con IA use herramientas y datos de otros servicios. Igual que HTTP estandariza cómo pide una web a un servidor, MCP estandariza cómo un agente **descubre** y **llama** a herramientas externas.

- **Servidor MCP:** ofrece herramientas (`create_file`, `search_files`…). Ej.: el de Google Drive.
- **Cliente MCP:** se conecta, pregunta qué herramientas hay y las llama. En Kompai: `McpDrive`.

Antes de MCP, cada integración era una API distinta con su librería. Con MCP, todas se usan igual: `list_tools()` y `call_tool(nombre, argumentos)`.

## Cómo es una llamada

Por dentro son mensajes **JSON-RPC** (petición con `method` y `params`, respuesta con `result` o `error`):

```
cliente ──► {"method": "tools/call", "params": {"name": "create_file", "arguments": {"title": "Enero", ...}}}
        ◄── {"result": {"content": [{"type": "text", "text": "{\"id\": \"1Xv...\", ...}"}], "isError": false}}
```

Con la librería oficial de Python (`mcp`):

```python
async with Client(servidor) as client:
    result = await client.call_tool("search_files", {"query": "parentId = 'ROOT'"})
```

`result.content` trae bloques (texto, imagen…), `result.structured_content` un JSON si el servidor lo da, y `result.is_error` si la herramienta falló.

## Transporte

- **stdio:** el servidor es un programa local que se arranca como subproceso (típico en escritorio).
- **Streamable HTTP:** el servidor está en internet (`https://drivemcp.googleapis.com/mcp/v1self`). Es el que usa Kompai, con la cabecera `Authorization: Bearer <token>`.
- **En proceso (tests):** `Client(servidor_falso)` conecta directamente, sin red. Así se prueban cliente y protocolo de verdad.

## Elicitation: cuando el servidor pide permiso a una persona

Un servidor puede pedir al cliente que pregunte algo a la persona antes de seguir ("¿seguro que quieres mandar esto a la papelera?"). El cliente responde *accept*, *decline* o *cancel*.

Google lo usa para acciones sensibles. Tiene dos versiones del servidor:
- **`v1`:** para clientes que pueden mostrar esa pregunta (Claude, Gemini…).
- **`v1self`:** para programas sin pantalla. Aun así, la prueba real mostró que `trash_file` **sigue pidiendo aprobación**. Kompai responde *decline* y usa su propia Papelera (mover con `update_file`).

Aprobar automáticamente sería posible técnicamente, pero se saltaría la protección que Google pone para que decida una persona.

## Por qué Kompai no da las herramientas de Google al modelo tal cual

Kompai **envuelve** las de Google en 5 herramientas propias (`drive_list`, `drive_create_folder`…):
- El modelo no maneja bytes (subir un PDF en base64 desde el modelo sería inviable).
- Menos tokens y menos parámetros con los que equivocarse.
- El código impone las reglas (raíz por defecto, sin duplicados, la raíz no se borra).

En Kompai: [`app/infrastructure/drive_mcp.py`](../../app/infrastructure/drive_mcp.py) · servidor falso: [`tests/fake_drive_server.py`](../../tests/fake_drive_server.py) · [hitos/15-drive-mcp.md](../hitos/15-drive-mcp.md).
