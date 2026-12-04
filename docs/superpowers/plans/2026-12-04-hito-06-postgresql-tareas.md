# Hito 6: PostgreSQL + tareas persistentes — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que las tareas se guarden en PostgreSQL (en Docker) y sobrevivan a cualquier reinicio, sin que el agente note el cambio.

**Architecture:** Un `Protocol` `TaskStore` asíncrono con dos implementaciones: `InMemoryTaskStore` (tests rápidos y scripts) y `PostgresTaskStore` (SQLAlchemy 2 async + asyncpg). La tabla `tasks` la crea una migración de Alembic. La app comprueba la conexión al arrancar y no arranca sin base de datos.

**Tech Stack:** Python 3.13, uv, FastAPI, SQLAlchemy 2 (`sqlalchemy[asyncio]`), `asyncpg`, Alembic (plantilla async), Docker Compose con `postgres:17`, pytest + anyio.

**Spec:** `docs/hitos/06-postgresql-tareas.md`

## Global Constraints

- Forma de trabajar (`docs/forma-de-trabajar.md`): test primero, comprobar que falla, código mínimo. Comentarios y textos en español, como el resto del código.
- Postgres solo en `127.0.0.1:5432`. Imagen `postgres:17`. Volumen `kompai-pgdata`. Bases: `kompai` (app) y `kompai_test` (tests).
- Un solo driver: `asyncpg`. URL con forma `postgresql+asyncpg://kompai:<contraseña>@127.0.0.1:5432/<base>`.
- `database_url` y `test_database_url` son `SecretStr`: nunca aparecen en logs.
- Las migraciones se aplican a mano (`uv run alembic upgrade head`), nunca al arrancar la app.
- `PostgresTaskStore` devuelve objetos `Task` del dominio, nunca filas de SQLAlchemy. Una sesión por operación, con `commit`.
- Nunca registrar argumentos de herramientas ni contenido de tareas en el log (datos personales).
- Windows: no usar `psycopg` async (no funciona con `ProactorEventLoop`).
- `.env` tiene secretos: no se lee ni se sube; solo se le **añaden** líneas.

## Review Focus

1. **Tarea de otra usuaria:** `update`/`complete` con un id que existe pero es de otra usuaria → `None` y la tarea no cambia (en Postgres, `WHERE id AND user_id`). Ya cubierto por los tests de contrato (Task 4).
2. **Postgres parado al arrancar:** la app no arranca y el error dice que se arranque Docker. Test en Task 5 (`test_check_database_fails_with_clear_message`).
3. **Postgres cae con la app en marcha:** la herramienta devuelve `{"ok": False, "error": "Error interno al ejecutar la herramienta"}`, no revienta el agente. Test en Task 2 (`test_store_exception_becomes_tool_error`, con un almacén falso que lanza).
4. **Textos con caracteres especiales** (tildes, emojis, comillas, `'; DROP TABLE`): se guardan y se leen idénticos. Test en Task 4 (`test_text_is_stored_exactly`).
5. **Fecha sin hora y hora sin fecha:** el orden `NULLS LAST` coincide con el de memoria. Test en Task 4 (`test_list_is_sorted_by_date_and_time_with_undated_last`, ampliado con una tarea con fecha y sin hora).

---

## Estructura de archivos

| Archivo | Responsabilidad |
|---------|-----------------|
| `docker-compose.yml` | Servicio `db` (Postgres 17), volumen, puerto local |
| `docker/init-test-db.sql` | `CREATE DATABASE kompai_test;` (solo la primera vez que se crea el volumen) |
| `app/domain/tasks.py` | `Task` + `Protocol` `TaskStore` |
| `app/infrastructure/db.py` | `Base`, `TaskRow`, `make_engine`, `make_session_factory`, `check_database`, `DatabaseUnavailableError` |
| `app/infrastructure/task_store.py` | `InMemoryTaskStore` (async) y `PostgresTaskStore` |
| `alembic.ini`, `migrations/env.py`, `migrations/versions/0001_create_tasks.py` | Migraciones |
| `tests/test_task_store.py` | Contrato, contra los dos almacenes |
| `tests/test_db.py` | Migración y comprobación de conexión |

---

### Task 1: Postgres en Docker

**Files:**
- Create: `docker-compose.yml`, `docker/init-test-db.sql`
- Modify: `.env.example`, `.env` (solo añadir líneas)

**Interfaces:**
- Produces: servicio `db` en `127.0.0.1:5432` con las bases `kompai` y `kompai_test`; variables `POSTGRES_USER=kompai`, `POSTGRES_PASSWORD`, `POSTGRES_DB=kompai`, `DATABASE_URL`, `TEST_DATABASE_URL`.

- [ ] **Step 1: Escribir `docker-compose.yml`**

Servicio `db`: imagen `postgres:17`, `env_file: .env` con `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`; puertos `"127.0.0.1:5432:5432"`; volúmenes `kompai-pgdata:/var/lib/postgresql/data` y `./docker/init-test-db.sql:/docker-entrypoint-initdb.d/init-test-db.sql:ro`; `healthcheck` con `pg_isready -U kompai`; `restart: unless-stopped`.

- [ ] **Step 2: Escribir `docker/init-test-db.sql`** con `CREATE DATABASE kompai_test;`

- [ ] **Step 3: Variables**

En `.env.example`, sección `# --- PostgreSQL (Hito 6) ---` con `POSTGRES_USER=kompai`, `POSTGRES_PASSWORD=cambia-esto`, `POSTGRES_DB=kompai`, `DATABASE_URL=postgresql+asyncpg://kompai:cambia-esto@127.0.0.1:5432/kompai`, `TEST_DATABASE_URL=postgresql+asyncpg://kompai:cambia-esto@127.0.0.1:5432/kompai_test`.
En `.env`: **añadir** (`>>`) las mismas líneas con una contraseña aleatoria de desarrollo (`python -c "import secrets; print(secrets.token_urlsafe(16))"`), sin leer ni mostrar el resto del fichero.

- [ ] **Step 4: Arrancar y comprobar**

Run: `docker compose up -d` y después `docker compose exec db psql -U kompai -c "\l"`
Expected: el contenedor `healthy` y en la lista aparecen `kompai` y `kompai_test`.

- [ ] **Step 5: Commit** — `docker-compose.yml`, `docker/init-test-db.sql`, `.env.example`. Mensaje: `Hito 6: Postgres 17 en Docker Compose (bases kompai y kompai_test)`.

---

### Task 2: Interfaz asíncrona del almacén (sin base de datos todavía)

Refactor puro: todo sigue en memoria, pero con `async`/`await`. Al acabar, los 74 tests siguen en verde.

**Files:**
- Modify: `app/domain/tasks.py`, `app/infrastructure/task_store.py`, `app/ai/tools.py:186-254`, `app/ai/agent.py:18,42,126`, `scripts/ask_ai.py`, `scripts/token_lab.py` (solo si llaman al almacén directamente)
- Test: `tests/test_task_store.py`, `tests/test_tools.py`, `tests/test_agent.py`

**Interfaces:**
- Produces, en `app/domain/tasks.py`:
  ```python
  class TaskStore(Protocol):
      async def add(self, user_id: str, title: str, due_date: date | None = None,
                    due_time: time | None = None, notes: str | None = None) -> Task: ...
      async def list(self, user_id: str, on_date: date | None = None,
                     include_done: bool = False) -> list[Task]: ...
      async def update(self, user_id: str, task_id: int, title: str | None = None,
                       due_date: date | None = None, due_time: time | None = None,
                       notes: str | None = None) -> Task | None: ...
      async def complete(self, user_id: str, task_id: int) -> Task | None: ...
  ```
- Produces: `async def execute_tool(name: str, arguments: str, user_id: str, store: TaskStore) -> dict` (los manejadores `_create_task`… también `async`). `Agent.__init__(..., store: TaskStore, ...)`.

- [ ] **Step 1: Pasar los tests a async**

En `test_task_store.py`, `test_tools.py` y los tests de herramientas de `test_agent.py`: cada test con `@pytest.mark.anyio`, `async def`, y `await` en cada llamada a `store.*` y a `execute_tool` (el helper `run` de `test_tools.py` pasa a `async def run(...)`). Cambiar `assert updated is task` por la comparación de valores (`updated.id == task.id` y los campos), porque Postgres devolverá un objeto nuevo.

Añadir en `test_tools.py`:
```python
@pytest.mark.anyio
async def test_store_exception_becomes_tool_error():
    class BrokenStore(InMemoryTaskStore):
        async def add(self, *args, **kwargs):
            raise ConnectionError("Postgres caído")

    result = await run(BrokenStore(), "create_task", {"title": "Ir a Correos"})

    assert result == {"ok": False, "error": "Error interno al ejecutar la herramienta"}
```

- [ ] **Step 2: Ejecutar y ver que fallan**

Run: `uv run pytest tests/test_task_store.py tests/test_tools.py -q`
Expected: FAIL (las llamadas devuelven `Task`/`dict`, no corrutinas, o "object is not awaitable").

- [ ] **Step 3: Implementar**

Añadir `TaskStore` a `app/domain/tasks.py`. Pasar a `async def` los cuatro métodos de `InMemoryTaskStore`, los cuatro manejadores y `execute_tool` (`return await handler(...)` dentro del `try` existente). En `agent.py`: `result = await execute_tool(...)` y tipos `TaskStore` en lugar de `InMemoryTaskStore`. Revisar `scripts/` con `grep -n "store\." scripts/` y añadir `await` donde haga falta.

- [ ] **Step 4: Toda la batería**

Run: `uv run pytest -q`
Expected: 75 passed (74 + el nuevo).

- [ ] **Step 5: Commit** — Mensaje: `Hito 6: almacén de tareas asíncrono (Protocol TaskStore)`.

---

### Task 3: SQLAlchemy, Alembic y la tabla `tasks`

**Files:**
- Modify: `pyproject.toml` (vía `uv add`), `app/config.py`, `tests/conftest.py`
- Create: `app/infrastructure/db.py`, `alembic.ini`, `migrations/` (`env.py`, `script.py.mako`, `versions/0001_create_tasks.py`)
- Test: `tests/test_db.py`, `tests/test_config.py`

**Interfaces:**
- Consumes: `.env` con `DATABASE_URL` y `TEST_DATABASE_URL` (Task 1).
- Produces:
  - `Settings.database_url: SecretStr` (obligatorio) y `Settings.test_database_url: SecretStr | None = None`.
  - En `app/infrastructure/db.py`: `class Base(DeclarativeBase)`, `class TaskRow(Base)` (`__tablename__ = "tasks"`), `def make_engine(url: str) -> AsyncEngine` (`create_async_engine(url, pool_pre_ping=True)`), `def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]` (`expire_on_commit=False`).
  - En `tests/conftest.py`: fixture de sesión `pg_url() -> str` que migra `kompai_test` con Alembic (`command.upgrade(cfg, "head")` en una fixture **síncrona**, fuera del bucle de eventos) o hace `pytest.skip("Postgres no disponible: docker compose up -d")` si no hay `TEST_DATABASE_URL` o no conecta.

- [ ] **Step 1: Dependencias**

Run: `uv add "sqlalchemy[asyncio]" asyncpg alembic`
Expected: `pyproject.toml` y `uv.lock` actualizados.

- [ ] **Step 2: Tests que fallan**

En `conftest.py`, añadir `"DATABASE_URL": "postgresql+asyncpg://test:test@127.0.0.1:1/test"` al `os.environ.update` (valor falso; nunca se conecta).
En `test_config.py`: `test_database_url_is_secret` → `"test:test" not in repr(get_settings())`.
En `tests/test_db.py`:
```python
@pytest.mark.anyio
async def test_migration_creates_tasks_table(pg_url):
    engine = make_engine(pg_url)
    async with engine.connect() as conn:
        columns = await conn.run_sync(
            lambda c: {col["name"] for col in inspect(c).get_columns("tasks")})
    await engine.dispose()
    assert columns == {"id", "user_id", "title", "due_date", "due_time",
                       "notes", "done", "created_at"}
```

- [ ] **Step 3: Ver que fallan**

Run: `uv run pytest tests/test_db.py tests/test_config.py -q`
Expected: FAIL (`ImportError` de `app.infrastructure.db` / falta el campo).

- [ ] **Step 4: Implementar**

- `config.py`: los dos campos, en una sección `# --- PostgreSQL (Hito 6) ---`.
- `db.py`: `TaskRow` con las columnas del diseño (§3): `id` Integer PK autoincremental (Identity), `user_id` String not null, `title` String not null, `due_date` Date null, `due_time` Time null, `notes` Text null, `done` Boolean not null `server_default=false()`, `created_at` `DateTime(timezone=True)` not null `server_default=func.now()`; `Index("ix_tasks_user_id_done", "user_id", "done")`.
- `uv run alembic init -t async migrations`. En `migrations/env.py`: `target_metadata = Base.metadata`; la URL es `config.get_main_option("sqlalchemy.url")` si viene informada (tests) y si no `get_settings().database_url.get_secret_value()`. Quitar la URL de ejemplo de `alembic.ini`.
- `uv run alembic revision --autogenerate -m "create tasks"` contra la base `kompai`, **revisar** el fichero generado y renombrarlo a `versions/0001_create_tasks.py`. Debe tener `upgrade` (crear tabla + índice) y `downgrade` (borrarlos).
- Fixture `pg_url` en `conftest.py` según Interfaces.

- [ ] **Step 5: Ver que pasan y aplicar en desarrollo**

Run: `uv run pytest -q` → Expected: todo verde, `test_migration_creates_tasks_table` incluido.
Run: `uv run alembic upgrade head` y `docker compose exec db psql -U kompai -c "\d tasks"` → Expected: la tabla con sus 8 columnas y el índice.
Run: `uv run alembic downgrade base` y `upgrade head` otra vez → Expected: sin errores (el `downgrade` funciona).

- [ ] **Step 6: Commit** — Mensaje: `Hito 6: SQLAlchemy + Alembic, migración de la tabla tasks`.

---

### Task 4: `PostgresTaskStore` y tests de contrato

**Files:**
- Modify: `app/infrastructure/task_store.py`, `tests/test_task_store.py`

**Interfaces:**
- Consumes: `TaskStore` (Task 2), `TaskRow`, `make_engine`, `make_session_factory`, fixture `pg_url` (Task 3).
- Produces: `class PostgresTaskStore` con `__init__(self, sessions: async_sessionmaker[AsyncSession])` y los cuatro métodos de `TaskStore`.

- [ ] **Step 1: Convertir los tests en contrato**

En `test_task_store.py`, una fixture `store` parametrizada con `params=["memoria", "postgres"]`:
- `"memoria"` → `InMemoryTaskStore()`.
- `"postgres"` → pide `pg_url` (con `request.getfixturevalue`, para que el salto solo afecte a este caso), crea motor, hace `TRUNCATE tasks RESTART IDENTITY`, devuelve `PostgresTaskStore(make_session_factory(engine))` y al final `await engine.dispose()`.

Los tests existentes usan la fixture en lugar de crear `InMemoryTaskStore()`. Añadir:
```python
async def test_text_is_stored_exactly(store):
    text = "Llamar a la tía 👵 \"urgente\"'; DROP TABLE tasks; --"
    task = await store.add(ANA, text, notes="Ñandú — ½")
    [saved] = await store.list(ANA)
    assert (saved.title, saved.notes) == (text, "Ñandú — ½")

async def test_list_returns_tasks_saved_by_another_instance(...)  # solo postgres:
    # dos PostgresTaskStore sobre la misma base: lo que guarda uno lo ve el otro
```
Ampliar `test_list_is_sorted_by_date_and_time_with_undated_last` con una tarea `due_date=date(2026, 11, 25)` sin hora; orden esperado: `["Mañana temprano", "Tarde", "Fecha sin hora", "Sin fecha"]`.

- [ ] **Step 2: Ver que fallan**

Run: `uv run pytest tests/test_task_store.py -q`
Expected: los casos `[memoria]` pasan y los `[postgres]` fallan (`PostgresTaskStore` no existe).

- [ ] **Step 3: Implementar `PostgresTaskStore`**

Una sesión por método (`async with self._sessions() as session:` + `await session.commit()` cuando escribe). `list` con `select(TaskRow).where(TaskRow.user_id == user_id, ...)` y `.order_by(TaskRow.due_date.asc().nulls_last(), TaskRow.due_time.asc().nulls_last(), TaskRow.id)`. `update`/`complete`: buscar con `id` **y** `user_id`; si no hay fila → `None`; solo cambiar campos no `None`. Función privada `_to_task(row: TaskRow) -> Task`.

- [ ] **Step 4: Ver que pasan**

Run: `uv run pytest -q` con Docker en marcha → Expected: todo verde, cada test de contrato aparece dos veces (`[memoria]` y `[postgres]`).
Run: `docker compose stop db` y `uv run pytest -q -rs` → Expected: los `[postgres]` y `test_db.py` aparecen como `SKIPPED (Postgres no disponible: docker compose up -d)`, el resto verde. Después, `docker compose start db`.

- [ ] **Step 5: Commit** — Mensaje: `Hito 6: PostgresTaskStore con tests de contrato`.

---

### Task 5: La app usa Postgres

**Files:**
- Modify: `app/infrastructure/db.py`, `app/main.py:27-50`
- Test: `tests/test_db.py`

**Interfaces:**
- Consumes: `make_engine`, `make_session_factory`, `PostgresTaskStore`.
- Produces: `class DatabaseUnavailableError(RuntimeError)` y `async def check_database(engine: AsyncEngine) -> None` en `db.py`.

- [ ] **Step 1: Tests que fallan**

```python
@pytest.mark.anyio
async def test_check_database_fails_with_clear_message():
    engine = make_engine("postgresql+asyncpg://x:x@127.0.0.1:1/x")  # puerto cerrado
    with pytest.raises(DatabaseUnavailableError, match="docker compose up -d"):
        await check_database(engine)
    await engine.dispose()

@pytest.mark.anyio
async def test_check_database_passes_when_postgres_is_up(pg_url):
    engine = make_engine(pg_url)
    await check_database(engine)  # no lanza
    await engine.dispose()
```

- [ ] **Step 2: Ver que fallan** — Run: `uv run pytest tests/test_db.py -q` → Expected: FAIL (`ImportError`).

- [ ] **Step 3: Implementar**

`check_database`: `SELECT 1` dentro de `try`; ante cualquier excepción, `raise DatabaseUnavailableError("No se puede conectar con PostgreSQL. ¿Está Docker Desktop abierto y la base arrancada (docker compose up -d)?") from exc`. El mensaje **no** incluye la URL (lleva la contraseña).
En `main.py`, dentro del `lifespan`: `engine = make_engine(settings.database_url.get_secret_value())`, `await check_database(engine)`, `app.state.task_store = PostgresTaskStore(make_session_factory(engine))`, y `await engine.dispose()` al salir (en un `try/finally` alrededor del `yield`). Quitar el comentario "⚠️ Tareas en memoria".

- [ ] **Step 4: Ver que pasan** — Run: `uv run pytest -q` → Expected: todo verde.

- [ ] **Step 5: Probar el arranque a mano**

Run: `docker compose stop db` y luego `uv run uvicorn app.main:app --port 8000` (comprobar antes que el puerto 8000 está libre o es un proceso lanzado por nosotros).
Expected: no arranca; el log muestra `DatabaseUnavailableError: No se puede conectar con PostgreSQL...`. Después, `docker compose start db` y arrancar de nuevo → `Application startup complete`. Parar el servidor.

- [ ] **Step 6: Commit** — Mensaje: `Hito 6: la app guarda las tareas en PostgreSQL y comprueba la conexión al arrancar`.

---

### Task 6: Prueba real, fichas y documentación

**Files:**
- Create: `docs/conceptos/bases-de-datos-y-sql.md`, `docker-y-contenedores.md`, `orm-sqlalchemy.md`, `migraciones-alembic.md`, `async-y-base-de-datos.md`
- Modify: `docs/hitos/06-postgresql-tareas.md` (estado + diario), `docs/ESTADO.md`, `README.md`

- [ ] **Step 1: Prueba real** (verificación prevista en el diseño, puntos 4-6)

Servidor con `uv run uvicorn app.main:app --port 8000` en segundo plano.
1. `uv run python -m scripts.simulate_message <número> "Apúntame ir al médico el jueves a las 10"`.
2. Parar y volver a arrancar el servidor.
3. `simulate_message <número> "¿Qué tengo pendiente?"` → Expected: la respuesta incluye el médico.
4. `docker compose exec db psql -U kompai -c "SELECT id, title, due_date, due_time, done FROM tasks;"` → Expected: la fila.
5. `docker compose down` + `docker compose up -d` → repetir el punto 4 → la fila sigue.
Si el token de WhatsApp ha caducado (`401`), avisar a la usuaria; la parte de Postgres se comprueba igual en el log y con `psql`.

- [ ] **Step 2: Fichas de conceptos** — Las cinco, con el formato de `docs/forma-de-trabajar.md` (qué es → por qué lo necesitamos → cómo funciona → dónde está en Kompai → errores típicos). La de async explica por qué `psycopg` async no funcionaba en Windows.

- [ ] **Step 3: Documentación**

- Hito 6: estado `✅ Hecho (fecha)`, sección "Lo que pasó realmente (diario)" con lo construido, la verificación real y los problemas.
- `ESTADO.md`: tabla de hitos (6 hecho; 7, 8 y 9 pendientes), "Cómo arrancar" con `docker compose up -d` y `uv run alembic upgrade head` antes del servidor, y el número de tests.
- `README.md`: requisito Docker Desktop y los dos comandos.

- [ ] **Step 4: Commit** — Mensaje: `Hito 6: cierre (prueba real, fichas y documentación)`.
