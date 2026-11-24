# Agent loop y herramientas (function calling)

## Qué es

**Function calling** (o *tool calling*): le describimos al modelo unas **herramientas** (nombre, para qué sirven y qué datos necesitan) y el modelo, en lugar de responder con texto, puede **pedir** que se ejecute una.

**Agent loop** (bucle del agente): el código que repite *"preguntar al modelo → ejecutar lo que pide → devolverle el resultado"* hasta que el modelo da una respuesta final.

## Por qué lo necesitamos

Un LLM solo genera texto: no puede guardar nada, ni consultar nada, ni actuar.
Las herramientas son sus **manos**, y Python decide qué manos tiene y qué puede tocar con ellas.

## Cómo funciona

### 1. Describimos las herramientas (JSON Schema)

```json
{
  "type": "function",
  "name": "create_task",
  "description": "Guarda una tarea pendiente de la usuaria.",
  "parameters": {
    "type": "object",
    "properties": {
      "title":    { "type": "string", "description": "Qué hay que hacer, breve" },
      "due_date": { "type": ["string", "null"], "description": "Fecha AAAA-MM-DD, o null" },
      "due_time": { "type": ["string", "null"], "description": "Hora HH:MM, o null" },
      "notes":    { "type": ["string", "null"] }
    },
    "required": ["title", "due_date", "due_time", "notes"],
    "additionalProperties": false
  },
  "strict": true
}
```

La **descripción importa mucho**: el modelo la lee para decidir cuándo usar la herramienta y cómo rellenarla.

### 2. El bucle

```
           ┌─────────────────────────────────────────────────────────────┐
           ▼                                                             │
  ┌──────────────────┐   ¿qué devuelve?                                  │
  │ Llamar al modelo │ ─────────────────┐                                │
  │ (con tools=[...])│                  │                                │
  └──────────────────┘                  ▼                                │
                          ┌─────────────────────────┐                    │
                          │ function_call(s)        │──► Python:         │
                          │ "create_task({...})"    │    1. ¿existe?     │
                          └─────────────────────────┘    2. validar args │
                                        │                3. ejecutar     │
                                        │                4. resultado ───┘
                                        │                   (function_call_output)
                          ┌─────────────────────────┐
                          │ mensaje de texto final  │──► FIN: se envía a la usuaria
                          └─────────────────────────┘
```

Un ejemplo real:

```
Usuaria: "Mañana tengo que limpiar el baño, ir a Correos y comprar comida"

Vuelta 1 → el modelo responde con TRES function_call (puede pedir varias a la vez):
   create_task(title="Limpiar el baño",  due_date="2026-11-26", ...)
   create_task(title="Ir a Correos",     due_date="2026-11-26", ...)
   create_task(title="Comprar comida",   due_date="2026-11-26", ...)
   Python las valida, las ejecuta y devuelve: {"ok": true, "id": 1}, {"ok": true, "id": 2}, ...

Vuelta 2 → el modelo ya tiene los resultados y responde con texto:
   "Apuntado ✅ Mañana: limpiar el baño, ir a Correos y comprar comida."
```

Ahora "Apuntado" **es verdad**, porque Python lo ha guardado.

### 3. Seguridad: el modelo propone, Python decide

| Riesgo | Protección |
|--------|------------|
| El modelo inventa una herramienta | Solo se ejecutan las del registro; si no existe → error devuelto al modelo |
| Argumentos inválidos (fecha "el finde") | Validación con Pydantic → error devuelto al modelo para que lo corrija |
| Tocar los datos de **otra** persona | El modelo **nunca** elige el usuario: Python inyecta el número del remitente |
| Bucle infinito (pide herramientas sin parar) | Límite de vueltas (por ejemplo, 5) → respuesta de disculpa |
| Una herramienta lanza una excepción | Se captura y se devuelve como error, sin tumbar el servidor |

## Dónde estará en Kompai

Ver el [diseño del Hito 4](../hitos/04-agent-loop.md).

## Errores típicos

- Descripciones vagas → el modelo no usa la herramienta, o la usa cuando no toca.
- Confiar en los argumentos del modelo sin validarlos.
- Olvidar devolver el resultado al modelo: entonces no sabe si funcionó y puede inventárselo.
- Fechas relativas ("mañana") sin decirle al modelo qué día es hoy (ya lo hacemos en el system prompt).
