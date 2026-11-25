# Hito 5: Historial de conversación (memoria a corto plazo)

**Estado:** ✅ Hecho (2026-11-25) · verificado con OpenAI real y por WhatsApp

Decisiones ya tomadas en la conversación: historial **nuestro, en memoria** (opción A) · máximo **10 mensajes** · conversación nueva tras **6 h sin escribir** · **solo texto** · **cola por usuaria** para mensajes seguidos · el resumen de lo antiguo **no entra** (ver más abajo).

## Problema

Cada mensaje empieza de cero. Si Kompai pregunta "¿a qué hora?" y la usuaria contesta "a las 12", el modelo recibe solo "a las 12" y no sabe de qué se habla.
Tampoco funciona "¿y a qué hora era?" justo después de apuntar algo.

Queremos que Kompai vea **lo que se ha dicho hace poco**, sin disparar el coste de cada llamada.

## Conceptos que hay que entender antes

- [Contexto y memoria](../conceptos/contexto-y-memoria.md): el historial es la **memoria a corto plazo**. Toda memoria es nuestro código decidiendo qué entra en el contexto.
- [Concurrencia y candados](../conceptos/concurrencia-y-candados.md) (**ficha nueva**): por qué dos mensajes seguidos pueden pisarse y cómo lo evita un candado.
- [Resumen de contexto](../conceptos/resumen-de-contexto.md) (**ficha nueva**): la alternativa que hemos dejado para más adelante, con sus peligros.

## Alcance

**Dentro:**
- Guardar por usuaria los mensajes de la conversación (lo que dice ella y lo que contesta Kompai), con su hora.
- Enviarlos al modelo en cada llamada, recortados a 10 mensajes y reiniciados tras 6 h sin escribir.
- Procesar en orden los mensajes seguidos de una misma usuaria.
- Quitar del system prompt "No recuerdas los mensajes anteriores".
- Medir en el log cuánto historial entra y cuántas veces se llega al tope.

**Fuera (y por qué):**

| Fuera | Por qué | Cuándo |
|-------|---------|--------|
| Guardar en PostgreSQL | Igual que las tareas: primero el concepto, después la base de datos | Fase 4 |
| Resumir lo antiguo (opción C) | Con 10 mensajes / 6 h casi nunca se activaría. Primero medimos | Hito 5b si el log muestra que el tope se alcanza a menudo; si no, con la memoria a largo plazo (Fase 4) |
| Agrupar mensajes seguidos en una sola respuesta | +2 s por mensaje y bastante lógica | Hito propio, más adelante |
| Que OpenAI guarde la conversación (`previous_response_id`) | Rompe la privacidad (`store=False`), arrastra toda la conversación sin tope y nos ata a OpenAI | No previsto |
| Índice / búsqueda de herramientas | Con 3 herramientas cuesta más de lo que ahorra (una vuelta extra siempre) | Cuando haya ~15 herramientas o más |
| Mover la fecha y la hora al final del system prompt (para el *prompt caching*) | El caching solo actúa a partir de ~1.024 tokens; aún no llegamos | Cuando el contexto crezca |

⚠️ **Consecuencia de guardar en memoria:** al reiniciar el servidor se pierde el historial (igual que las tareas).

## Flujo propuesto

```
handle_message(mensaje de 34674154366: "¿y a qué hora era?")
   └─► async with candado(34674154366):          ← si hay otro mensaje suyo en curso, espera aquí
          agent.reply(user_id, texto)
             │  1. historial = conversation_store.recent(user_id, ahora)
             │       → [user: "Mañana a las 12 voy a la cooperativa", assistant: "Apuntado ✅ ..."]
             │  2. input = historial + [user: "¿y a qué hora era?"]
             │  3. bucle del agente (igual que en el Hito 4)
             │  4. si hay respuesta final: conversation_store.add(user_id, user, texto)
             │                             conversation_store.add(user_id, assistant, respuesta)
             ▼
          sender.send_text("A las 12 😊")        ← también dentro del candado: las respuestas salen en orden
```

## Decisiones

### 1. Qué se guarda: solo el texto

Se guarda **lo que dice la usuaria y la respuesta final de Kompai**. No se guardan las peticiones de herramientas, sus resultados ni el razonamiento cifrado:
- Son lo que más pesa.
- Las tareas ya están guardadas de forma exacta en el almacén: si el modelo las necesita, llama a `get_tasks`.

Coste estimado: ~20 tokens por mensaje de la usuaria y ~50 por respuesta → **10 mensajes ≈ +350 tokens por vuelta** (sobre ~540 actuales). Se comprobará con el log real.

### 2. El recorte: 10 mensajes y 6 h

| Regla | Detalle |
|-------|---------|
| Tope | Se envían como mucho los **10 últimos** mensajes (≈ 5 idas y vueltas) |
| Inactividad | Si el **último** mensaje guardado tiene más de **6 h**, la conversación empieza de cero (se borra el historial de esa usuaria) |
| Al guardar | El almacén no guarda más de 10 por usuaria: los más viejos se descartan (no crece sin límite) |

Los dos valores van en `Settings` (`.env`): `HISTORY_MAX_MESSAGES=10` y `HISTORY_IDLE_HOURS=6`.

La regla de inactividad mira el **hueco desde el último mensaje**, no la antigüedad de cada mensaje: así una conversación activa no pierde su principio a mitad.

### 3. Cuándo se guarda

> **Cambiado tras la prueba real:** se guarda cuando WhatsApp **acepta el envío** (`handle_message` → `Agent.remember`), no al tener la respuesta. Si el envío falla, no se guarda. Ver el diario.

- **Solo si hay respuesta final.** Si la IA falla (error, respuesta vacía, demasiadas vueltas), no se guarda nada: ni el mensaje ni la disculpa. Así el modelo no ve disculpas en su historial.
- Se guardan **los dos a la vez** (usuaria + Kompai), al final, para que el historial nunca quede a medias.
- Los mensajes que no son texto ("Por ahora solo entiendo mensajes de texto") tampoco se guardan.

### 4. Mensajes seguidos: un candado por usuaria

Cada mensaje se procesa en segundo plano. Sin control, dos mensajes seguidos de la misma usuaria se procesarían **a la vez**: el 2º leería el historial antes de que el 1º lo guarde, y las respuestas podrían salir desordenadas.

- `UserLocks` (en `app/application/`): un `asyncio.Lock` por usuaria, compartido por toda la app (`app.state`).
- `handle_message` hace `async with locks.for_user(remitente):` alrededor de **pensar la respuesta y enviarla**.
- Mensajes de **usuarias distintas** siguen yendo en paralelo.
- ⚠️ Solo funciona con **un único proceso** de servidor (es nuestro caso). Con varios procesos hará falta un candado compartido (p. ej. en PostgreSQL); se revisará en la Fase 4.

### 5. Dónde entra el historial en la llamada

Los mensajes del historial van al principio de `input`, en orden, con su `role` (`user` / `assistant`), y después el mensaje nuevo:

```python
input = [
    {"role": "user", "content": "Mañana a las 12 voy a la cooperativa"},
    {"role": "assistant", "content": "Apuntado ✅ Mañana a las 12: ir a la cooperativa"},
    {"role": "user", "content": "¿y a qué hora era?"},
    # ... + function_call / function_call_output de ESTA petición, como en el Hito 4
]
```

### 6. System prompt

- Se quita: "No recuerdas los mensajes anteriores de esta conversación."
- Se añade: "Ves los mensajes recientes de la conversación (de las últimas horas). Lo anterior no lo ves: para saber qué tiene pendiente, usa get_tasks."

### 7. Log (para medir)

Una línea por mensaje, **sin contenido ni número de teléfono**:
`Historial mensajes=4 tope=no` · `Historial mensajes=10 tope=sí` · `Historial reiniciado por inactividad`

(En el diseño había también `descartados=N`; se quitó al construir: `tope=sí` basta para decidir si hace falta el resumen.)

Con esto sabremos si el tope se alcanza a menudo (y si hace falta el Hito 5b de resumen).

## Archivos

| Archivo | Acción | Qué hará |
|---------|--------|----------|
| `app/domain/conversation.py` | Crear | `ChatMessage` (dataclass): role (`user`/`assistant`), text, at |
| `app/infrastructure/conversation_store.py` | Crear | `InMemoryConversationStore`: `recent(user_id, now)` (aplica 6 h y tope), `add(user_id, role, text, at)`. Separado por usuaria |
| `app/application/user_locks.py` | Crear | `UserLocks.for_user(user_id)` → `asyncio.Lock` |
| `app/application/handle_message.py` | Modificar | Recibe `locks`; candado alrededor de responder + enviar |
| `app/ai/agent.py` | Modificar | Recibe `conversations` (el almacén, que contiene los límites); carga el historial y lo pone en `input`. Guarda con `remember()` (ver decisión 3) |
| `app/ai/prompts.py` | Modificar | Cambios del system prompt (decisión 6) |
| `app/config.py` | Modificar | `history_max_messages: int = 10`, `history_idle_hours: float = 6` |
| `app/main.py` | Modificar | Crear el `InMemoryConversationStore` y `UserLocks` en el `lifespan` |
| `app/api/whatsapp_webhook.py` | Modificar (mínimo) | Pasar el store al agente y los candados a `handle_message` |
| `scripts/ask_ai.py` | Modificar | En modo conversación, el agente ya recuerda; mostrar cuántos mensajes hay en el historial |
| `tests/test_conversation_store.py` | Crear | Añadir y leer en orden, tope de 10, reinicio tras 6 h, aislamiento entre usuarias |
| `tests/test_agent.py` | Modificar | El historial llega en `input` antes del mensaje nuevo; se guarda tras responder; no se guarda si falla; no se guardan herramientas |
| `tests/test_handle_message.py` | Modificar | Dos mensajes seguidos de la misma usuaria se procesan en orden; usuarias distintas no se esperan |
| `tests/test_prompts.py` | Modificar | El prompt ya no dice que no recuerda |
| `docs/conceptos/concurrencia-y-candados.md` | Crear | Ficha nueva |
| `docs/conceptos/resumen-de-contexto.md` | Crear | Ficha nueva (ya escrita junto a este diseño) |
| `docs/conceptos/contexto-y-memoria.md` | Modificar | Marcar el historial como hecho (Hito 5) |

## Verificación prevista

1. `uv run pytest` en verde (sin servicios reales).
2. `ask_ai` (modo conversación): "Mañana a las 12 voy a la cooperativa" → "¿y a qué hora era?" → responde "a las 12" **sin** llamar a `get_tasks` (lo saca del historial).
3. Pregunta incompleta: "Apúntame ir al médico" → Kompai pregunta cuándo → "el jueves a las 10" → `create_task` con fecha y hora.
4. Por WhatsApp (`simulate_message`, servidor reiniciado): el mismo par de mensajes.
5. Mensajes seguidos: lanzar dos `simulate_message` casi a la vez → en el log se procesan uno detrás de otro y las respuestas llegan en orden.
6. Comparar `tokens_in` con y sin historial (antes ~540).

## Ampliación aprobada tras la prueba real: `update_task` (2026-11-25)

**Problema visto en real:** "Apúntame ir al médico" creó la tarea sin fecha y "el jueves a las 10" creó **otra**. Con historial, Kompai entiende que es la misma tarea, pero solo podía crear.

- **Herramienta `update_task`**: `task_id`, `title`, `due_date`, `due_time`, `notes`. **`null` = no cambiar** (opción A): el modelo envía solo lo que cambia y no puede borrar datos sin querer. No permite quitar una fecha (caso raro).
- **Almacén:** `store.update(user_id, task_id, title=None, due_date=None, due_time=None, notes=None) -> Task | None` (None si no existe o es de otra usuaria).
- **Validación:** igual que `create_task` (fecha real, título no vacío). Si no se cambia nada → error al modelo.
- **System prompt:** "Si la usuaria añade o cambia datos de una tarea que ya existe, usa update_task; no crees otra."
- El historial no guarda ids → el modelo hará `get_tasks` → `update_task` → texto (3 vueltas), como con `complete_task`.
- **Coste:** una herramienta más ≈ +120 tokens por vuelta.
- **Verificación:** "Apúntame ir al médico" → "el jueves a las 10" deja **una sola** tarea, con fecha y hora.

## Preguntas abiertas (resueltas)

1. Si la IA falla, **no** se guarda ni el mensaje ni la disculpa (decisión 3) → aprobado.
2. El candado cubre también el **envío** → aprobado.

## Preguntas de comprobación (para después del hito)

1. ¿Dónde está guardado el historial: en el modelo, en OpenAI o en nuestro código? ¿Qué pasa al reiniciar?
2. ¿Por qué no guardamos las llamadas a herramientas en el historial?
3. Si escribes a las 9:00 y luego a las 16:00, ¿qué ve Kompai? ¿Y a las 9:00 y a las 14:00?
4. ¿Qué pasaría sin el candado si mandas dos mensajes seguidos?
5. ¿Por qué el candado no serviría con varios procesos de servidor?
6. ¿Cuánto cuesta el historial en tokens y en qué parte del log lo ves?

---

## Lo que pasó realmente (diario)

### Construido (de abajo arriba, siempre con el test primero)

| Paso | Archivos | Tests |
|------|----------|-------|
| 1. Almacén del historial | `app/domain/conversation.py`, `app/infrastructure/conversation_store.py` | `test_conversation_store.py` (8) |
| 2. Candado por usuaria | `app/application/user_locks.py`, `handle_message.py` | 3 nuevos en `test_handle_message.py` |
| 3. El agente usa el historial | `app/ai/agent.py`, `app/ai/prompts.py` | 5 en `test_agent.py`, 1 en `test_prompts.py` |
| 4. Conexión | `config.py`, `main.py`, webhook, `ask_ai.py` | fixture del webhook adaptado |
| Revisión de código | hueco de 6 h en UTC; `HISTORY_*` validados (≥1 y >0) | `test_config.py` (4) + 1 de cambio de hora |
| Guardar tras enviar | `Agent.remember()`; `handle_message` lo llama si Meta aceptó el envío | 4 en `test_handle_message.py`, 2 en `test_agent.py` |
| `update_task` (ampliación) | `tools.py`, `task_store.py`, `prompts.py` | 8 |
| Laboratorio de tokens | `scripts/token_lab.py` | — (herramienta de medida) |

Total: **74 tests** en verde. Plan de construcción: [plan del Hito 5](../superpowers/plans/2026-11-25-hito-5-historial.md).

### Verificación con OpenAI real y WhatsApp

- **"¿y a qué hora era?"** tras apuntar la cooperativa → *"Era a las 12:00."* con `tools=-`: lo sacó del historial.
- **Servidor real + WhatsApp:** 4 mensajes entregados en el móvil, en orden.
- **Mensajes seguidos:** dos `simulate_message` llegaron con **7 ms** (y en otra prueba **18 ms**) de diferencia. El 2º esperó al 1º y empezó viendo ya su historial (`Historial mensajes=6`).
- **`update_task`:** "Apúntame ir al médico" → "el jueves a las 10" → "mejor a las 11" → **una sola tarea**, actualizada (`get_tasks` → `update_task` → texto).

### Medición de tokens (`scripts/token_lab.py`)

El desglose se calcula con `responses.input_tokens.count` (cuenta sin generar respuesta, gratis) y cuadra con lo facturado (331 + 422 + 0 + 13 = 766).

| Parte de cada vuelta | Tokens |
|----------------------|--------|
| Instrucciones (system prompt) | 331 |
| Definiciones de las 4 herramientas | 422 (~105 cada una) |
| Historial | 0 → ~180-260 al llegar al tope (mensaje 6) y **se estabiliza** |
| Mensaje de la usuaria | 10-30 |
| Cada herramienta usada (razonamiento + `function_call` + resultado) | ~100 en la vuelta siguiente |

| Tipo de mensaje | Vueltas | Tokens de entrada |
|-----------------|---------|-------------------|
| Charla / pregunta respondida con el historial | 1 | ~950 |
| Crear o consultar | 2 | ~2.000 |
| Editar o completar (`get_tasks` → acción → texto) | 3 | ~3.300-3.700 |

Flujo largo (16 mensajes): **31.334** tokens de entrada, ~2.000 por mensaje. **Caché: 0** en todas las llamadas (casi nunca pasamos de 1.024 tokens).

**Conclusión:** el historial cuesta ~20 % de una vuelta; lo que multiplica el coste son **las vueltas** (cada una reenvía los ~750 fijos). Idea para reducirlas: tareas en el contexto (ver ideas).

### Problemas y cómo se resolvieron

1. **Respuestas no entregadas en el historial.** En la primera prueba el token de WhatsApp había caducado (`401`): nada llegó al móvil, pero el historial guardaba las respuestas como entregadas. → Ahora se guarda **después** de que Meta acepte el envío (`Agent.remember`; decisión 3 cambiada).
2. **Tareas duplicadas.** "Apúntame ir al médico" + "el jueves a las 10" creaba dos tareas: con historial, Kompai entendía que era la misma, pero solo podía crear. → Herramienta `update_task` (ampliación aprobada).
3. **Revisión de código** (independiente, 0 graves): con `HISTORY_MAX_MESSAGES=0` el recorte no recortaba (historial sin tope); y la noche del cambio de hora el hueco de 6 h salía 1 h mal (Python resta la hora del reloj si las dos fechas tienen la misma zona horaria). → Configuración validada y resta en UTC.
4. **Tests que pasaban sin código.** 3 tests de `update_task` pasaban antes de implementarla porque "herramienta desconocida" también devuelve `ok: false`. → Se afinaron para comprobar el motivo exacto del error.
5. **Proceso ajeno parado por error.** Durante una prueba, el asistente apagó el `fastapi dev` de la usuaria al liberar el puerto 8000 sin mirar de quién era. → Lección: comprobar el dueño de un proceso antes de pararlo.

### Ideas para más adelante

- **Tareas en el contexto** (propuesto como Hito 6): Python añade las tareas pendientes con su id al contexto → editar pasa de 3 a 2 vueltas y "¿qué tengo mañana?" de 2 a 1. Con muchas tareas, elegir cuáles (próximos 7 días; ahí podría encajar la búsqueda por significado). Medir con `token_lab` antes y después.
- **Resumen de contexto** (Hito 5b): solo si el log muestra `tope=sí` a menudo. Ver [ficha](../conceptos/resumen-de-contexto.md).
- **Prompt caching:** mover la fecha y la hora al final del prompt cuando las peticiones pasen de ~1.024 tokens.
