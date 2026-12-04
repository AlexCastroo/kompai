# ORM: SQLAlchemy

## Qué es

Un **ORM** (*Object-Relational Mapper*) traduce entre **objetos de Python** y **filas de la base de datos**. En vez de escribir SQL, escribes Python y el ORM genera el SQL. **SQLAlchemy** es el ORM estándar de Python.

| Pieza | Qué es | En Kompai |
|-------|--------|-----------|
| **Motor** (*engine*) | Gestiona las conexiones con Postgres (un *pool* que se reutiliza) | `make_engine()`; uno por app |
| **Sesión** | Una unidad de trabajo: lees, cambias y confirmas (`commit`) | Una por operación del almacén |
| **Modelo de tabla** | Una clase Python que describe una tabla | `TaskRow` |

## Por qué lo necesitamos

- Evita escribir y mantener SQL a mano y convertir filas en objetos.
- Envía los valores **separados** del SQL: no hay inyección SQL.
- Alembic (las [migraciones](migraciones-alembic.md)) se apoya en él.

## Cómo funciona

```python
row = TaskRow(user_id=user_id, title="Ir al médico")
async with sessions() as session:
    session.add(row)          # → INSERT INTO tasks (user_id, title) VALUES ($1, $2)
    await session.commit()    # se aplica de verdad
    await session.refresh(row)  # lee lo que puso Postgres (id, done, created_at)
```

```python
select(TaskRow).where(TaskRow.user_id == user_id).order_by(TaskRow.due_date.asc().nulls_last())
# → SELECT ... FROM tasks WHERE user_id = $1 ORDER BY due_date ASC NULLS LAST
```

Para ver el SQL que genera: `create_async_engine(url, echo=True)`.

## Dónde está en Kompai

- `app/infrastructure/db.py`: `Base`, `TaskRow`, `make_engine`, `make_session_factory`.
- `app/infrastructure/task_store.py`: `PostgresTaskStore` usa sesiones y convierte `TaskRow` → `Task` con `_to_task()`.
- **`TaskRow` no sale de la infraestructura.** El agente y las herramientas solo ven `Task` (dominio). Así podrían cambiar la base de datos o el ORM sin tocar nada más (ver [capas](capas-arquitectura.md)).

## Errores típicos

- **Olvidar `commit`:** el cambio se descarta al cerrar la sesión.
- **Leer un atributo tras el commit con `expire_on_commit=True`** (el valor por defecto): en modo asíncrono provoca un error. Usamos `expire_on_commit=False`.
- **Devolver `TaskRow` fuera del almacén:** ata todo el código a SQLAlchemy.
- **Una sesión compartida entre peticiones:** las sesiones no son seguras entre tareas concurrentes. Una por operación.
