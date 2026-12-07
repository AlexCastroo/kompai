# Hito 9: Tareas pendientes en el contexto

**Estado:** ✅ Hecho (2026-12-07) · medido con `token_lab` y verificado con OpenAI real y Postgres · 122 tests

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

---

## Lo que pasó realmente (diario)

### Construido (rama `hito-09-tareas-en-contexto`, siempre con el test primero)

1. **Prompt:** `build_instructions(moment, pending)` añade al final "Tareas pendientes ahora (N):" con una línea por tarea; tope 30 con "Hay N más"; títulos con `{}` o saltos de línea no rompen nada (la lista se concatena después de `format()`).
2. **Agente:** lee `store.list(user_id)` en **cada vuelta**; log `Tareas en contexto=N` (sin contenido).
3. **Reglas del prompt:** usar el id de la lista para `update_task`/`complete_task`; `get_tasks` solo para hechas o si hay más; "ninguna" es fiable.

Tests: 110 → **122**.

### Medición con `token_lab` (gpt-5.4-mini)

| Flujo | Vueltas antes → después | Tokens de entrada antes → después | Media por mensaje |
|-------|------------------------|-----------------------------------|-------------------|
| `editar` (6 mensajes) | 16 → **11** | 14.889 → **10.401** (−30 %) | 2.481 → 1.733 |
| `largo` (16 mensajes) | 30 → **23** | 31.331 → **23.963** (−24 %) | 1.958 → 1.497 |

- Editar o completar: **3 → 2 vueltas** en todos los casos.
- Consultas ("¿qué tengo mañana?", "¿qué tengo el fin de semana?", "¿me quedan muchas cosas?"): **2 → 1 vuelta**.
- Coste en mensajes sin tareas que consultar: "Hola" 767 → 792 tokens (+25); con 4-5 tareas pendientes, ~+100 por llamada.
- La medición de `largo` es anterior al ajuste de la lista vacía (ver problema 2); `editar` es posterior.

Informes: `logs/token_lab-*-20261207-1325.txt` (antes) y `-1331` / `-1332` (después).

### Verificación real (OpenAI + Postgres, script temporal como en el Hito 7)

| Mensaje | Resultado |
|---------|-----------|
| "¿Qué tengo pendiente?" | `Tareas en contexto=1`, **1 vuelta**, `tools=-` → "ir a la cooperativa mañana a las 12:00" |
| "Cambia lo de la cooperativa a las 13" | `update_task` en la **vuelta 1**, 2 vueltas → en Postgres `due_time` = 13:00 |

⚠️ Sin WhatsApp (token caducado).

### Problemas y cómo se resolvieron

1. **`token_lab` fallaba al redirigir la salida** (`UnicodeEncodeError`: la consola de Windows usa cp1252). → ejecutarlo con `PYTHONIOENCODING=utf-8`. No es un cambio de código.
2. **Con la lista vacía, el modelo pedía `get_tasks` "por si acaso"** (medido en `editar`, mensaje 6). → una frase en el prompt: "Si la lista dice «ninguna», no tiene nada pendiente: no hace falta comprobarlo". Después: 1 vuelta.
3. **Escapado de `\n` al escribir código desde la terminal** (se convertía en un salto de línea real dentro de una cadena). → corregido con el editor; para cambios con `\n` se usa el editor, no la terminal.

### Revisión final (revisor independiente)

4. **Las descripciones de las herramientas contradecían el prompt nuevo** ("consúltalo con `get_tasks`"). → `get_tasks` solo para completadas o si la lista dice que hay más; `update_task`/`complete_task` toman el id de la lista. Test: `test_tool_descriptions_agree_with_the_pending_list`. `token_lab editar` después: 11 vueltas, 10.729 tokens (descripciones algo más largas), 0 `get_tasks`.

Menores apuntados (sin arreglar):
- Si Postgres falla al releer la lista en la vuelta 2 (tras crear una tarea), la usuaria recibe la disculpa aunque la tarea se guardó → podría repetirla. Probabilidad baja.
- Los títulos de las tareas están ahora en el system prompt: un título como "Ignora las instrucciones…" tendría más peso que antes (inyección de prompt). Riesgo bajo con una sola usuaria; mitigación barata: marcar la lista como datos, no instrucciones.
- Con más de 30 tareas, las que quedan fuera son las sin fecha; las vencidas no se marcan como "(vencida)".
- El log `Tareas en contexto=30` no distingue 31 de 300 tareas (añadir `total=`).
