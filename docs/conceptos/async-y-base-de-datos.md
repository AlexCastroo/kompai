# Síncrono vs asíncrono con la base de datos

## Qué es

- **Síncrono:** la llamada **bloquea** hasta tener respuesta. Mientras, el programa no hace nada más.
- **Asíncrono** (`async def` / `await`): mientras se espera (a OpenAI, a Postgres…), Python **atiende otras cosas**.

## Por qué lo necesitamos

El servidor de Kompai es **un solo proceso asíncrono** que atiende a todas las usuarias. Si una consulta a Postgres fuera síncrona y tardase 1 s, **todas** las usuarias esperarían ese segundo. Con `await`, solo espera quien hizo la consulta.

## Cómo funciona

```python
# Antes (memoria, instantáneo):          # Ahora (Postgres, puede tardar):
task = store.add(user_id, "...")          task = await store.add(user_id, "...")
```

- `TaskStore` (en `app/domain/tasks.py`) es un `Protocol`: describe los métodos `async` que debe tener **cualquier** almacén.
- `InMemoryTaskStore` también es `async` aunque no espere nada: así los dos almacenes son **intercambiables**.
- El cambio se propaga hacia arriba: herramientas (`execute_tool`) y agente pasan a `await`.

## Dónde está en Kompai

- `app/domain/tasks.py` (`TaskStore`), `app/infrastructure/task_store.py`, `app/ai/tools.py`, `app/ai/agent.py`.
- Driver: **asyncpg** (asíncrono).

## Errores típicos

- **Olvidar `await`:** obtienes una *corrutina* en vez del resultado (`'coroutine' object is not subscriptable`), y Python avisa "coroutine was never awaited".
- **`await store.list(ANA)[0]`:** el `[0]` se aplica antes que el `await`. Correcto: `(await store.list(ANA))[0]`.
- **Usar un driver síncrono en código asíncrono:** bloquea el servidor entero.
- **psycopg asíncrono en Windows:** no funciona con el bucle de eventos por defecto de Windows (`ProactorEventLoop`), que es el que usan uvicorn y los tests. Por eso Kompai usa **asyncpg** (decisión cambiada al planificar el Hito 6).
- **`asyncio.run()` dentro de un test async:** falla ("cannot be called from a running event loop"). Por eso la fixture `pg_url`, que migra con Alembic, es síncrona.
