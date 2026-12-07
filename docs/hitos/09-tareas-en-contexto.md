# Hito 9: Tareas pendientes en el contexto

**Estado:** ✅ Diseño aprobado (2026-12-07) · en construcción

Decisiones ya tomadas en la conversación: Hito 8 aplazado al despliegue (una sola usuaria) · Hito 9 antes que la memoria a largo plazo · la base de datos sigue siendo la fuente de verdad: el contexto es una **copia** que se construye en cada llamada.

## Problema

El modelo no sabe qué tareas hay hasta que las pide con `get_tasks`. Eso cuesta una **vuelta entera** (reenviar todo el contexto):

| Mensaje | Vueltas hoy | Tokens de entrada (Hito 5) |
|---------|-------------|----------------------------|
| "¿Qué tengo mañana?" | 2 (`get_tasks` → texto) | ~2.000 |
| "Cámbialo a las 11" | 3 (`get_tasks` → `update_task` → texto) | ~3.300-3.700 |

En la prueba del Hito 7, el modelo llamó a `get_tasks` incluso teniendo la respuesta en el historial.

## Conceptos

- [Contexto y memoria](../conceptos/contexto-y-memoria.md): este hito añade una pieza al contexto ("datos estructurados inyectados"). Se amplía la ficha.
- **Prompt caching** (ya apuntado como idea): lo que cambia en cada llamada va **al final** del prompt, para que algún día la parte fija se pueda reutilizar.

## Alcance

**Dentro:**
- Una sección "Tareas pendientes ahora" al final del system prompt, con las pendientes de la usuaria (id, título, fecha con día de la semana, hora, notas).
- Tope de **30** (las más próximas, el orden de `list()`); si hay más, una línea "hay N más; usa get_tasks".
- La lista se lee de Postgres **en cada vuelta** del agente: siempre al día, también tras crear o editar en la vuelta anterior.
- Prompt: usar los ids de la lista para `update_task`/`complete_task`; `get_tasks` solo para tareas hechas o búsquedas que no estén en la lista.
- Log: cuántas tareas entran (`Tareas en contexto=N`), nunca su contenido.
- Medición **antes y después** con `token_lab` (flujos `editar` y `largo`).

**Fuera:**
- Elegir tareas por significado (embeddings): solo con cientos de tareas.
- Recordatorios.
- Quitar `get_tasks`: sigue haciendo falta para las hechas.

## Decisiones

1. **Todas las pendientes, con tope 30.** Con una usuaria caben todas. El tope evita que, si se acumulan, cada "hola" cueste miles de tokens.
2. **Al final del system prompt.** Es la parte que cambia; la fija queda delante (prompt caching futuro).
3. **En cada vuelta.** Una consulta de milisegundos a cambio de que el modelo nunca vea una lista vieja.
4. **Formato** (una línea por tarea, sin tablas):
   ```
   Tareas pendientes ahora (3):
   - #3 Ir a la cooperativa · martes 2026-12-08 · 12:00
   - #1 Ir al médico · jueves 2026-12-10 · 10:00 · notas: llevar la tarjeta
   - #5 Llamar al fontanero · sin fecha
   ```
   Sin tareas: `Tareas pendientes ahora: ninguna.`
5. **Coste asumido:** ~15-25 tokens por tarea en **todas** las llamadas. Compensa si ahorra vueltas; lo decide la medición.

## Archivos

| Archivo | Acción | Qué |
|---------|--------|-----|
| `app/ai/prompts.py` | Modificar | `build_instructions(moment, pending)`, sección de tareas, reglas nuevas |
| `app/ai/agent.py` | Modificar | Leer pendientes en cada vuelta; log del número |
| `scripts/ask_ai.py` | Modificar | Llamada a `build_instructions` |
| `tests/test_prompts.py`, `tests/test_agent.py` | Modificar | Formato, tope, frescura por vuelta, log |
| `docs/conceptos/contexto-y-memoria.md`, `docs/ESTADO.md` | Modificar | |

## Verificación prevista

1. `uv run pytest`: verde.
2. `token_lab --flujo editar` y `--flujo largo` **antes** (en `main`) y **después**: comparar vueltas y tokens por mensaje.
3. Prueba real (script con OpenAI + Postgres, o WhatsApp si hay token): "¿qué tengo pendiente?" → 1 vuelta, `tools=-`; "cámbialo a las 11" → 2 vueltas (`update_task` → texto).

## Preguntas de comprobación (para después del hito)

1. ¿De dónde sale la lista de tareas que ve el modelo y cuándo se lee?
2. ¿Por qué va al final del system prompt?
3. ¿Por qué se vuelve a leer en cada vuelta y no una sola vez por mensaje?
4. ¿Qué cuesta este hito en un simple "hola" y qué ahorra en "cámbialo a las 11"?
5. ¿Para qué sigue sirviendo `get_tasks`?
