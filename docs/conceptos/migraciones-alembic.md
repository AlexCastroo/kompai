# Migraciones con Alembic

## Qué es

Una **migración** es un fichero que describe **un cambio en las tablas** (crear la tabla `tasks`, añadir una columna…) y cómo deshacerlo. **Alembic** las guarda numeradas y sabe cuáles se han aplicado en cada base.

## Por qué lo necesitamos

El código se versiona con git, pero la **estructura de la base** también cambia con el tiempo (Hito 7: tabla de historial; más adelante: pgvector). Sin migraciones, cada base (tu PC, los tests, producción) acabaría distinta y nadie sabría en qué estado está cada una.

## Cómo funciona

```
migrations/versions/
  0001_create_tasks.py      upgrade(): crea tasks + índice   downgrade(): los borra
  0002_...                  (Hito 7)
```

Alembic guarda en la propia base una tabla `alembic_version` con la última migración aplicada.

```powershell
uv run alembic upgrade head                              # aplicar las pendientes
uv run alembic downgrade -1                              # deshacer la última
uv run alembic current                                   # ¿en qué versión está la base?
uv run alembic revision --autogenerate -m "descripción"  # crear una nueva comparando TaskRow con la base
```

## Dónde está en Kompai

- `alembic.ini` y `migrations/`. La URL **no** está en `alembic.ini` (llevaría la contraseña al repositorio): `migrations/env.py` la lee del `.env`.
- Los tests migran la base `kompai_test` al empezar (fixture `pg_url`): así se prueba también la migración.

## Errores típicos

- **Fiarse de `--autogenerate` sin revisar:** no detecta renombrados (los ve como borrar + crear, ¡y se pierden datos!) ni algunos cambios de tipo. **Siempre se revisa** el fichero antes de aplicarlo.
- **Migrar al arrancar la app:** con varios procesos, varios intentarían migrar a la vez; y un cambio de tablas debe ser un paso consciente. En Kompai se migra a mano.
- **Editar una migración ya aplicada:** Alembic no la vuelve a ejecutar. Se crea una nueva.
- **Olvidar `upgrade head` tras bajar cambios:** la app falla con "relation ... does not exist".
