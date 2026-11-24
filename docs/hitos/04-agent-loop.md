# Hito 4: Agent loop + herramientas de tareas

**Estado:** ✅ Hecho (2026-11-24) · verificado con OpenAI real y por WhatsApp

Decisiones aprobadas: tareas **en memoria** (PostgreSQL en la Fase 4) · 3 herramientas (`create_task`, `get_tasks`, `complete_task`) con título, fecha, hora y notas · historial de la conversación en un Hito 5 aparte.

## Problema

Kompai entiende perfectamente "mañana tengo que ir a la cooperativa a las 12", pero **no puede hacer nada** con ello.
Queremos que pueda **guardar y consultar tareas** de verdad, y que solo diga "apuntado" cuando lo esté.

## Conceptos que hay que entender antes

- [Agent loop y herramientas](../conceptos/agent-loop-y-herramientas.md): **el concepto central del hito**.
- [Contexto y memoria](../conceptos/contexto-y-memoria.md): qué entra en cada llamada y por qué las tareas no son "memoria del modelo".

## Alcance

**Dentro:**
- El agent loop propio sobre la Responses API.
- Tres herramientas: `create_task`, `get_tasks` y `complete_task`.
- Tareas guardadas **en memoria** (una estructura de Python), separadas por usuaria.

**Fuera (y por qué):**

| Fuera | Por qué | Cuándo |
|-------|---------|--------|
| PostgreSQL | Separar dos aprendizajes: primero el agente, después la base de datos | Fase 4 |
| Historial de la conversación | Es otro concepto (memoria a corto plazo); mejor verlo aislado | Hito 5 (propuesto) |
| Recordatorios / resumen de las 8:00 | Necesitan un planificador | Fase 5 |
| `update_task`, tareas recurrentes | Primero lo básico | Más adelante |

⚠️ **Consecuencia de guardar en memoria:** si se reinicia el servidor, **se pierden las tareas**.
Es aceptable para aprender el bucle. Se arregla en la Fase 4 cambiando solo el almacén (`TaskStore`).

## Flujo propuesto

```
handle_message(mensaje de 34674154366)
   └─► agent.reply(user_id="34674154366", text="Mañana tengo que ir a Correos y comprar comida")
          │
          │  vuelta 1: modelo(instrucciones, herramientas, mensaje)
          │     ◄── 2 × function_call create_task
          │  Python: validar → store.add(user_id, ...) → resultados
          │
          │  vuelta 2: modelo(... + function_call_output × 2)
          │     ◄── texto: "Apuntado ✅ Mañana: ir a Correos y comprar comida"
          ▼
   sender.send_text(...)
```

## Decisiones (para aprobar)

### 1. Dónde guardar las tareas en este hito

| Opción | Ventajas | Inconvenientes |
|--------|----------|----------------|
| **A. En memoria (dict de Python)** (recomendada) | Nada que instalar; el foco está en el agente | Se pierden al reiniciar |
| B. Fichero JSON | Sobreviven al reinicio | Código de ficheros que tiraremos en la Fase 4 |
| C. PostgreSQL ya | Definitivo | Dos conceptos grandes a la vez (agente + BD) |

El almacén tendrá una interfaz pequeña (`add`, `list`, `complete`).
En la Fase 4 solo se cambiará la implementación; el agente no se entera.

### 2. Herramientas y sus datos

| Herramienta | Argumentos (los rellena el modelo) | Devuelve |
|-------------|------------------------------------|----------|
| `create_task` | `title`, `due_date` (AAAA-MM-DD o null), `due_time` (HH:MM o null), `notes` (o null) | `{ok, task}` |
| `get_tasks` | `date` (AAAA-MM-DD o null = todas), `include_done` (bool) | lista de tareas |
| `complete_task` | `task_id` | `{ok, task}` o error si no existe |

- **El modelo convierte "mañana" en una fecha**: ya sabe qué día es por el system prompt. **Python valida** que sea una fecha real.
- **`user_id` NO es un argumento**: lo pone Python a partir del remitente. Así el modelo no puede tocar las tareas de otra persona.
- Para completar "la de Correos", el modelo primero llamará a `get_tasks` para averiguar el `task_id`.

### 3. El bucle

- **Límite de 5 vueltas.** Si se supera → disculpa y log.
- **Errores de herramienta** (validación o tarea inexistente) → se devuelven al modelo como `{ok: false, error: "..."}` para que lo corrija o se lo explique a la usuaria.
- **Varias herramientas en una vuelta**: se ejecutan todas (el ejemplo de las tres tareas).
- Log por vuelta: qué herramientas se llamaron y si fueron bien. **Sin el contenido** de las tareas.

### 4. Detalle técnico: `store=False` y el razonamiento

Con `store=False`, OpenAI no recuerda la vuelta anterior, así que **reenviamos nosotros** lo que el modelo generó (sus `function_call`) junto con los resultados.
Como `gpt-5.4-mini` razona, hay que pedir `include=["reasoning.encrypted_content"]` y reenviar también su razonamiento (cifrado; no podemos leerlo).
Así el modelo mantiene el hilo entre vueltas sin que OpenAI guarde nada. (Comprobado en el SDK: el parámetro existe.)

### 5. System prompt

Se quita "no puedes guardar tareas" y se añade:
- Usa las herramientas para guardar y consultar tareas; **nunca digas "apuntado" si la herramienta no confirmó `ok`**.
- Convierte las fechas relativas ("mañana", "el viernes") a AAAA-MM-DD usando la fecha de hoy.
- Si falta información imprescindible, pregunta (aunque, sin historial, la respuesta llegará como un mensaje nuevo: limitación conocida hasta el Hito 5).
- Sigue sin poder **avisar** más tarde: los recordatorios llegarán en la Fase 5.

## Archivos

| Archivo | Acción | Qué hará |
|---------|--------|----------|
| `app/domain/tasks.py` | Crear | `Task` (dataclass): id, user_id, title, due_date, due_time, notes, done, created_at |
| `app/infrastructure/task_store.py` | Crear | `InMemoryTaskStore`: `add`, `list`, `complete`, separado por `user_id` |
| `app/ai/tools.py` | Crear | Definición de las 3 herramientas (JSON Schema), validación con Pydantic y ejecución contra el store |
| `app/ai/agent.py` | Crear | `Agent.reply(user_id, text)`: el bucle |
| `app/ai/responder.py` | Sustituido (borrado) | Su papel lo hacen ahora `agent.py` (el bucle) y `prompts.py` (system prompt y fecha) |
| `app/application/handle_message.py` | Modificar | `responder.reply(text)` → `agent.reply(user_id, text)` |
| `app/api/whatsapp_webhook.py` | Modificar (mínimo) | Inyectar el agente; el store vive en `app.state` (uno para toda la app) |
| `app/main.py` | Modificar | Crear el `InMemoryTaskStore` en el `lifespan` |
| `scripts/ask_ai.py` | Modificar | Probar el agente desde la terminal, viendo qué herramientas usa |
| `tests/test_task_store.py` | Crear | Añadir, listar por fecha, completar, aislamiento entre usuarias |
| `tests/test_tools.py` | Crear | Validación: fecha inválida, herramienta inexistente, `task_id` de otra usuaria |
| `tests/test_agent.py` | Crear | Con un **OpenAI falso con guion**: vuelta 1 pide herramientas → vuelta 2 texto; límite de vueltas; errores |

## Verificación prevista

1. `uv run pytest` en verde (sin OpenAI real).
2. `ask_ai`: "Mañana tengo que limpiar el baño, ir a Correos y comprar comida" → 3 `create_task`.
3. `ask_ai`: "¿Qué tengo mañana?" → `get_tasks` → las 3 tareas.
   (Desde `ask_ai`, cada ejecución es un proceso nuevo, así que el store en memoria empieza vacío. Habrá que hacer las dos preguntas en una misma sesión: el script tendrá un modo interactivo.)
4. Por WhatsApp (`simulate_message`, con el servidor encendido): crear tareas y consultarlas en dos mensajes distintos.
5. "Ya fui a Correos" → `get_tasks` + `complete_task`.

## Preguntas abiertas para ti

1. ¿Tareas **en memoria** en este hito (opción A) y PostgreSQL en la Fase 4?
2. ¿Te parecen bien las 3 herramientas y sus datos? ¿Falta algo imprescindible (por ejemplo, prioridad)?
3. ¿De acuerdo con dejar el **historial de la conversación** para un Hito 5 separado?

## Preguntas de comprobación (para después del hito)

1. ¿Quién guarda realmente la tarea: el modelo o Python? ¿Qué pasaría si el modelo dijera "apuntado" sin llamar a la herramienta?
2. ¿Por qué `user_id` no es un argumento de las herramientas?
3. ¿Qué pasa si el modelo envía `due_date="el finde"`?
4. ¿Por qué hay un límite de vueltas?
5. Si reinicias el servidor, ¿qué pasa con las tareas? ¿Qué habrá que cambiar en la Fase 4?

---

## Lo que pasó realmente (diario)

### Construido (de abajo arriba, siempre con el test primero)

| Paso | Archivos | Tests |
|------|----------|-------|
| 1. Tarea y almacén | `app/domain/tasks.py`, `app/infrastructure/task_store.py` | `test_task_store.py` (7) |
| 2. Herramientas | `app/ai/tools.py`: definiciones, validación Pydantic, registro, `execute_tool` | `test_tools.py` (10) |
| 3. Agent loop | `app/ai/agent.py`, `app/ai/prompts.py` (system prompt separado) | `test_agent.py` (6, con un OpenAI falso con guion), `test_prompts.py` (3) |
| 4. Conexión | `handle_message` pasa `user_id`; `get_agent` en el webhook; el store en el `lifespan` | Tests existentes adaptados |

- `app/ai/responder.py` se **sustituyó** por `agent.py` + `prompts.py`.
- `scripts/ask_ai.py` usa el agente y tiene **modo conversación** (las tareas se mantienen durante la sesión).
- Total: **40 tests** en verde.

### Verificación con OpenAI real (`ask_ai`)

**"Mañana tengo que limpiar el baño, ir a Correos y comprar comida"**
```
vuelta=1 tokens_in=547 tokens_out=165 time=4.3s tools=['create_task', 'create_task', 'create_task']
vuelta=2 tokens_in=892 tokens_out=15  time=0.7s tools=-
KOMPAI: Listo, te lo he apuntado para mañana 😊      ← verdad: 3 tareas con fecha 2026-11-25
```

**Sesión: crear → consultar → completar**
```
"Mañana a las 12 … cooperativa … y también ir a Correos"   → 2 × create_task (una con hora 12:00)
"¿Qué tengo mañana?"                                        → get_tasks → las lista
"Ya fui a Correos"   → vuelta 1: get_tasks (buscar el id)
                       vuelta 2: complete_task(2)
                       vuelta 3: "Perfecto, ya la he marcado como hecha 👍"
```

El modelo **encadenó herramientas él solo** (buscar el id → completar) solo a partir de las descripciones.

### Observaciones

- **Coste del contexto:** un mensaje sin herramientas pasaba de ~150 tokens de entrada (Hito 3) a ~540, porque **las definiciones de herramientas viajan en cada llamada**.
  Y cada vuelta reenvía todo lo anterior (547 → 892). Es el precio de las herramientas; ver [contexto y memoria](../conceptos/contexto-y-memoria.md).
- **Latencia:** 2 o 3 vueltas ≈ 2-5 s. Sigue siendo razonable gracias a que respondemos en segundo plano.
- `store=False` + reenviar el razonamiento cifrado (`include=["reasoning.encrypted_content"]`) **funciona**: la vuelta 2 acepta los elementos reenviados.

### Verificación por WhatsApp

Con el servidor reiniciado y `simulate_message`, en mensajes **separados** (cada uno es una petición distinta al webhook):

1. "Mañana a las 12 tengo que ir a la cooperativa y llevar 4 garrafas de lejía" → `create_task`
2. "¿Qué tengo mañana?" → `get_tasks` → la lista
3. "Ya llevé la lejía" → `get_tasks` + `complete_task`

Las respuestas llegaron al móvil. Las tareas sobreviven **entre mensajes** porque el almacén vive en `app.state` (uno para toda la app), no dentro de cada petición.

### Qué cambió respecto al Hito 3

| Antes | Ahora |
|-------|-------|
| `OpenAIResponder` (`app/ai/responder.py`): 1 llamada a OpenAI → texto | `Agent` (`app/ai/agent.py`): bucle de hasta 5 vueltas con herramientas |
| `responder.reply(text)` | `responder.reply(user_id, text)`: el remitente decide **de quién** son las tareas |
| `get_responder` en el webhook | `get_agent`, que recibe además el `task_store` |
| Log `OpenAI model=… tokens_in=…` | Log `Agente vuelta=N … tools=[…]` + `Herramienta X ok=True/False` |

En `handle_message` el **contrato** se sigue llamando `Responder`: no sabe si detrás hay un agente o una sola llamada.

### Limitaciones conocidas (a propósito)

- Las tareas se pierden al reiniciar el servidor → Fase 4 (PostgreSQL).
- Sin historial: "¿y a qué hora era?" no funciona, porque cada mensaje empieza de cero → Hito 5.
- Kompai no puede avisar más tarde → Fase 5.
