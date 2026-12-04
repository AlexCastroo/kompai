# Hito 6: PostgreSQL y tareas persistentes (Fase 4, paso 1)

**Estado:** ✅ Hecho (2026-12-04) · verificado con OpenAI real y Postgres en Docker (WhatsApp: token caducado, ver diario) · 94 tests

Decisiones ya tomadas en la conversación: **Fase 4 antes** que "tareas en el contexto" · Postgres en **Docker** · **SQLAlchemy + Alembic** (opción B) · la Fase 4 se hace en **tres hitos pequeños** (este es el primero).

## Problema

Las tareas viven en un diccionario de Python, en la RAM del servidor. Si el servidor se reinicia (cambio de código, caída, despliegue), **todas las tareas desaparecen**.
No se puede probar Kompai "de verdad" ni ponerlo en producción así.

Queremos que las tareas **sobrevivan a cualquier reinicio**, sin que el agente ni las herramientas noten el cambio.

## La Fase 4 en tres hitos

| Hito | Qué | Por qué en este orden |
|------|-----|------------------------|
| **6. PostgreSQL + tareas** (este) | Montar Postgres, Alembic y el almacén de tareas | Es lo que más duele perder, y monta toda la base |
| 7. Historial en PostgreSQL | El historial de 10 mensajes / 6 h en una tabla | Reutiliza lo montado en el 6 |
| 8. Candado compartido | El candado por usuaria en Postgres (*advisory lock*) | Solo hace falta con varios procesos; lo último |

"Tareas en el contexto" (antes "Hito 6 propuesto") pasa a ser el **Hito 9**, encima de la base de datos.

## Conceptos que hay que entender antes

Fichas nuevas (se escriben en este hito, en `docs/conceptos/`):
- **Bases de datos y SQL:** tabla, fila, columna, clave primaria, índice, `SELECT`/`INSERT`/`UPDATE`.
- **Docker y contenedores:** imagen, contenedor, volumen (dónde viven los datos), `docker compose`.
- **ORM (SQLAlchemy):** motor (*engine*), sesión, modelo de tabla; cómo se traduce Python a SQL.
- **Migraciones (Alembic):** por qué los cambios de tablas se versionan como el código.
- **Síncrono vs asíncrono con base de datos:** por qué los almacenes pasan a `async def`.

## Alcance

**Dentro:**
- Postgres en Docker con `docker-compose.yml` (base `kompai` y base de pruebas `kompai_test`).
- Alembic configurado y una primera migración que crea la tabla `tasks`.
- `PostgresTaskStore`: mismos métodos que `InMemoryTaskStore` (`add`, `list`, `update`, `complete`).
- Los almacenes pasan a ser asíncronos (los dos, para que sean intercambiables).
- La app usa Postgres al arrancar; si no puede conectar, **no arranca** y lo dice claramente.
- Tests del almacén contra Postgres real.

**Fuera (y por qué):**
- Historial y candado → Hitos 7 y 8 (pasos pequeños).
- Tabla de usuarias (nombre, preferencias) → con la memoria a largo plazo; hoy `user_id` es el número de WhatsApp y basta.
- pgvector → cuando haya búsqueda por significado. Usamos la imagen oficial `postgres:17`; cambiar de imagen más adelante no pierde datos.
- Copias de seguridad y Postgres en producción → cuando desplieguemos.

## Flujo propuesto

```
Usuaria ─► WhatsApp ─► webhook ─► agente ─► herramienta create_task
                                               │  await store.add(...)
                                               ▼
                                    PostgresTaskStore (SQLAlchemy)
                                               │  INSERT INTO tasks ...
                                               ▼
                         ┌──────────── Docker ────────────┐
                         │  Postgres 17  ·  puerto 5432   │
                         │  volumen kompai-pgdata (datos) │
                         └────────────────────────────────┘
```

Lo único que cambia para el resto del código: `store.add(...)` pasa a ser `await store.add(...)`.

## Decisiones

### 1. Postgres en Docker Compose

- Imagen `postgres:17`. Puerto publicado **solo en `127.0.0.1:5432`** (no visible desde la red).
- Los datos viven en un **volumen** (`kompai-pgdata`): borrar el contenedor no borra los datos. Borrar el volumen sí.
- Usuario y contraseña de desarrollo en `.env` (`POSTGRES_USER`, `POSTGRES_PASSWORD`); el compose los lee de ahí.
- Un script de arranque (`docker/init-test-db.sql`) crea la segunda base, `kompai_test`, para los tests. Así los tests nunca tocan tus tareas.

```powershell
docker compose up -d      # arrancar Postgres (Docker Desktop abierto)
docker compose ps         # ¿está en marcha?
docker compose down       # pararlo (los datos se quedan en el volumen)
```

### 2. Driver: `asyncpg`

El driver es la librería que habla con Postgres. Usamos **asyncpg**, asíncrono, y Alembic con su plantilla asíncrona, así que hay **un solo driver**.
URL: `postgresql+asyncpg://usuario:contraseña@127.0.0.1:5432/kompai`.

> **Cambiado al planificar (2026-12-04):** se había elegido `psycopg` 3, pero su modo asíncrono no funciona en Windows con el bucle de eventos por defecto (`ProactorEventLoop`), que es el que usan uvicorn y los tests. `asyncpg` sí funciona.

Dependencias nuevas: `sqlalchemy[asyncio]`, `asyncpg`, `alembic`.

### 3. La tabla `tasks`

| Columna | Tipo | Notas |
|---------|------|-------|
| `id` | entero, autoincremental | Clave primaria. Es el id que ve el modelo |
| `user_id` | texto, obligatorio | Número de WhatsApp. Separa las tareas de cada usuaria |
| `title` | texto, obligatorio | |
| `due_date` | fecha, opcional | |
| `due_time` | hora, opcional | |
| `notes` | texto, opcional | |
| `done` | booleano, por defecto `false` | |
| `created_at` | fecha y hora con zona, por defecto `now()` | La pone Postgres |

Índice en `(user_id, done)`: la consulta más frecuente es "pendientes de esta usuaria".

### 4. Migraciones con Alembic

- Carpeta `migrations/` en la raíz. La primera migración crea `tasks`.
- Se aplican **a mano**: `uv run alembic upgrade head`. No al arrancar la app: con varios procesos, varios intentarían migrar a la vez, y un cambio de tablas debe ser un paso consciente.
- Las migraciones se **escriben** con ayuda de `alembic revision --autogenerate` y **se revisan siempre** antes de aplicarlas (la autogeneración se equivoca a veces).

### 5. El almacén: misma interfaz, ahora asíncrona

- Un `Protocol` `TaskStore` en `app/domain/tasks.py` describe los cuatro métodos. El agente y las herramientas dependen de él, no de una clase concreta.
- `InMemoryTaskStore` y `PostgresTaskStore` lo cumplen. El de memoria se queda para los tests rápidos del agente y las herramientas.
- `execute_tool` y los manejadores de herramientas pasan a `async`; el agente hace `await execute_tool(...)`.
- `PostgresTaskStore` abre **una sesión por operación** y hace `commit` al acabar. Devuelve objetos `Task` del dominio, nunca filas de SQLAlchemy (el resto del código no sabe que existe una base de datos).
- Mismo orden que hoy en `list`: fecha, hora (sin fecha u hora al final) e id → `ORDER BY due_date NULLS LAST, due_time NULLS LAST, id`.
- `update` y `complete` siguen comprobando que la tarea es **de esa usuaria** (`WHERE id = ... AND user_id = ...`).

### 6. Configuración

- `DATABASE_URL` en `.env`, como `SecretStr` (lleva la contraseña): no aparece en logs.
- `.env.example` documenta `DATABASE_URL`, `POSTGRES_USER` y `POSTGRES_PASSWORD`.

### 7. Arranque y errores

- Al arrancar, la app hace un `SELECT 1`. Si falla, **no arranca** y el error dice "¿Está Docker/Postgres en marcha?". Mejor fallar al arrancar que al primer mensaje de una usuaria.
- Si Postgres se cae con la app en marcha, la herramienta devuelve `{"ok": False, "error": "Error interno..."}` (ya existe) y el modelo se disculpa. Se registra la excepción en el log.
- Al apagar, se cierra el motor (`engine.dispose()`) en el `lifespan`.

### 8. Tests

- **Tests de contrato:** los tests de `test_task_store.py` se ejecutan contra **los dos almacenes** (memoria y Postgres). Si pasan los dos, son intercambiables de verdad.
- Postgres de pruebas: base `kompai_test`, migrada con Alembic al empezar la sesión de tests (así se prueba también la migración) y vaciada (`TRUNCATE`) antes de cada test.
- Si Postgres no está en marcha, los tests de Postgres se **saltan** con un aviso visible ("Postgres no disponible: docker compose up -d"). El resto de la batería sigue funcionando sin Docker.
- Tests asíncronos con `@pytest.mark.anyio`, como ya hacen `test_agent.py` y otros. Sin dependencias de test nuevas.

## Archivos

| Archivo | Acción | Qué |
|---------|--------|-----|
| `docker-compose.yml` | Nuevo | Postgres 17, volumen, puerto local |
| `docker/init-test-db.sql` | Nuevo | Crea `kompai_test` |
| `alembic.ini`, `migrations/` | Nuevo | Configuración y primera migración (`tasks`) |
| `app/infrastructure/db.py` | Nuevo | Motor, fábrica de sesiones, modelo `TaskRow` |
| `app/infrastructure/task_store.py` | Modificar | `InMemoryTaskStore` async + nuevo `PostgresTaskStore` |
| `app/domain/tasks.py` | Modificar | `Protocol` `TaskStore` |
| `app/ai/tools.py`, `app/ai/agent.py` | Modificar | `async`/`await` al usar el almacén |
| `app/config.py` | Modificar | `database_url` |
| `.env.example` | Modificar | Variables de Postgres |
| `app/main.py` | Modificar | Crear motor, comprobar conexión, `PostgresTaskStore`, cerrar al apagar |
| `tests/test_task_store.py` | Modificar | Contrato para los dos almacenes |
| `tests/conftest.py` | Modificar | Fixture de Postgres de pruebas |
| `tests/test_tools.py`, `tests/test_agent.py` | Modificar | `await` |
| `README.md`, `docs/ESTADO.md` | Modificar | Cómo arrancar Postgres y migrar |
| `docs/conceptos/*.md` | Nuevo | Las cinco fichas |

## Verificación prevista

1. `uv run pytest`: todo verde, incluidos los tests de Postgres (con Docker en marcha).
2. `uv run pytest` con Postgres parado: los tests de Postgres aparecen como saltados, el resto verde.
3. Arrancar la app con Postgres parado: no arranca y el mensaje lo explica.
4. Prueba real: `simulate_message` "apúntame ir al médico el jueves a las 10" → **reiniciar el servidor** → "¿qué tengo pendiente?" → la tarea sigue ahí.
5. Ver la fila directamente en Postgres: `docker compose exec db psql -U kompai -c "SELECT * FROM tasks;"`.
6. `docker compose down` y `up -d` → la tarea sigue (vive en el volumen).

## Preguntas de comprobación (para después del hito)

1. ¿Dónde están físicamente tus tareas ahora? ¿Qué las borraría y qué no?
2. ¿Qué diferencia hay entre el contenedor y el volumen?
3. ¿Qué hace `alembic upgrade head` y por qué no lo ejecuta la app al arrancar?
4. ¿Por qué `PostgresTaskStore` devuelve `Task` y no `TaskRow`?
5. ¿Por qué los almacenes pasaron a `async def`? ¿Qué pasaría con una consulta lenta si fueran síncronos?
6. ¿Por qué los tests usan otra base (`kompai_test`) y la vacían antes de cada test?

---

## Lo que pasó realmente (diario)

### Construido (rama `hito-06-postgresql`, siempre con el test primero)

1. **Postgres en Docker** (`docker-compose.yml`, `docker/init-test-db.sql`): bases `kompai` y `kompai_test`, contenedor `healthy`.
2. **Almacén asíncrono**: `Protocol` `TaskStore`; `InMemoryTaskStore`, herramientas y agente con `async`/`await`. Test nuevo: si el almacén lanza una excepción, la herramienta devuelve `{"ok": False, "error": "Error interno..."}`.
3. **SQLAlchemy + Alembic**: `TaskRow`, plantilla async de Alembic, migración `0001_create_tasks` (revisada a mano; `downgrade` probado).
4. **`PostgresTaskStore`** con **tests de contrato**: 11 tests × 2 almacenes, más uno de "reinicio" (lo que guarda un almacén lo lee otro nuevo). Tests nuevos de textos raros (`'; DROP TABLE tasks; --`, emojis, tildes) y de "fecha sin hora".
5. **La app usa Postgres**: `check_database()` al arrancar; sin base, la app no arranca y lo explica.

Tests: 74 → **94** (13 de ellos necesitan Postgres; sin Docker se saltan con aviso).

### Verificación real

| Prueba | Resultado |
|--------|-----------|
| `pytest` con Postgres | 94 passed |
| `pytest` con Postgres parado | 77 passed, 13 skipped (antes de los arreglos de la revisión) ("Postgres no disponible: docker compose up -d") |
| Arrancar la app con Postgres parado | No arranca: `DatabaseUnavailableError: No se puede conectar con PostgreSQL...`. La contraseña no aparece en el log |
| "Apúntame ir al médico el jueves a las 10" (OpenAI real) | `create_task ok=True` → fila en `tasks` con `2026-12-10 10:00` |
| Reiniciar el servidor + "¿Qué tengo pendiente?" | `get_tasks ok=True`; el almacén devuelve la tarea |
| `docker compose down` + `up -d` | La fila sigue (vive en el volumen) |

⚠️ **No comprobado en el móvil:** el token de WhatsApp había caducado (`401`) y la prueba se hizo con un número ficticio. La respuesta del modelo no llegó a ningún móvil; la persistencia sí se comprobó (log + `psql` + almacén).

### Problemas y cómo se resolvieron

1. **psycopg asíncrono no funciona en Windows** (bucle `ProactorEventLoop`). Detectado al planificar → **asyncpg** + plantilla async de Alembic. Sigue habiendo un solo driver.
2. **`env_file: .env` pasaba todos los secretos al contenedor** (OpenAI, WhatsApp). → `environment:` solo con las tres variables `POSTGRES_*`. Comprobado: el contenedor no ve ninguna variable de OpenAI ni de WhatsApp.
3. **Alembic apagaba los loggers de la app** al migrar desde los tests (`fileConfig` por defecto desactiva los existentes). → `disable_existing_loggers=False`.
4. **`await store.list(ANA)[0]`** indexaba la corrutina, no la lista. → `(await store.list(ANA))[0]`.
5. **Tests que miraban el objeto mutado** (`assert updated is task`): Postgres devuelve un objeto nuevo. → los tests de contrato comparan valores o releen del almacén.

### Revisión final (revisor independiente)

6. **Fuga de datos personales en el log:** si una consulta fallaba (p. ej. un título con el carácter nulo ` `, que Postgres rechaza), SQLAlchemy metía los **valores** (número y título) en el mensaje de error y `execute_tool` lo registraba. → `hide_parameters=True` en el motor. Test: `test_database_errors_do_not_log_personal_data`.
7. **La app arrancaba sin las migraciones aplicadas**, y cada tarea fallaba con "Error interno". → `check_database` compara la migración aplicada (`alembic_version`) con la última existente; si no coinciden, no arranca y dice `uv run alembic upgrade head`.

Menores apuntados (sin arreglar): `%` sin duplicar en la URL de los tests · el mismo mensaje "¿Está Docker…?" para contraseña incorrecta · `created_at` con zona en Postgres y sin zona en memoria (no se usa hoy).

### Ideas para más adelante

- **Hito 7:** historial en Postgres (misma base, nueva migración).
- **Hito 8:** candado compartido (*advisory lock* de Postgres).
- **Hito 9:** tareas pendientes en el contexto (consulta "próximos 7 días").
