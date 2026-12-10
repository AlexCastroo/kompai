# Bases de datos y SQL

## Qué es

Una **base de datos** es un programa servidor que guarda datos en disco de forma ordenada y segura. **PostgreSQL** es una base de datos *relacional*: organiza los datos en **tablas**.

| Palabra | Qué es | En Kompai |
|---------|--------|-----------|
| **Tabla** | Una "hoja de cálculo" con columnas fijas | `tasks` |
| **Fila** | Un registro | Una tarea |
| **Columna** | Un dato de cada fila, con su tipo | `title` (texto), `due_date` (fecha)… |
| **Clave primaria** | Columna que identifica cada fila sin repetirse | `id` |
| **Índice** | Un "índice de libro" para buscar rápido sin leer toda la tabla | `(user_id, done)` |
| **SQL** | El idioma para hablar con la base | `SELECT`, `INSERT`, `UPDATE` |

## Por qué lo necesitamos

Hasta el Hito 5 las tareas vivían en un diccionario de Python, **en la RAM** del servidor: al reiniciar se perdían. Postgres las guarda **en disco** y además permite que varios procesos lean y escriban a la vez sin pisarse.

## Cómo funciona

```sql
INSERT INTO tasks (user_id, title) VALUES ('34600...', 'Ir al médico');     -- crear
SELECT * FROM tasks WHERE user_id = '34600...' AND done = false;            -- consultar
UPDATE tasks SET done = true WHERE id = 1 AND user_id = '34600...';         -- cambiar
```

- `WHERE` filtra filas; `ORDER BY ... NULLS LAST` ordena dejando los vacíos al final.
- **Transacción:** un grupo de cambios que se aplica **entero o no se aplica** (`COMMIT`; si algo falla, `ROLLBACK` deshace todo). Ejemplo en Kompai (Hito 7): `add_messages` guarda la pregunta y la respuesta en una sola transacción. Si el segundo `INSERT` fallara, el primero se deshace: el historial nunca queda con una pregunta sin respuesta (test `test_add_messages_is_all_or_nothing`).
- Kompai no escribe este SQL a mano: lo genera SQLAlchemy (ver [ORM](orm-sqlalchemy.md)).

## Dónde está en Kompai

- Las tablas: `tasks` (`0001_create_tasks.py`, `TaskRow`), `messages` (`0002_create_messages.py`, `MessageRow`) y las 5 de los cuadrantes (`0003_create_cleaning_tables.py`), en `migrations/versions/` y `app/infrastructure/db.py`.
- `CHECK`: una regla que la propia base hace cumplir. `messages.role` solo admite `user` o `assistant`.
- Verla con tus ojos: `docker compose exec db psql -U kompai -c "SELECT * FROM tasks;"`.

## Lo que añadió el Hito 13 (cuadrantes)

- **Clave ajena** (`ForeignKey`): una columna que apunta al `id` de otra tabla (`cleanings.employee_id` → `employees.id`). Postgres impide apuntar a algo que no existe y, por defecto, **borrar** una empleada que tenga limpiezas (test `test_cannot_delete_employee_with_cleanings`).
- **`CHECK` con varias columnas:** `ck_cleanings_pay_fields` obliga a que cada forma de pago lleve solo sus columnas de dinero. Es la red que protege los datos aunque el modelo se equivoque.
- **`UNIQUE`:** `uq_cleanings_day_building_employee` impide registrar dos veces la misma limpieza (por ejemplo, la misma foto procesada dos veces).
- **`Numeric` y no `float`:** en `float`, `0.1 + 0.2 = 0.30000000000000004`. Para dinero, `Numeric(10, 2)` en la base y `Decimal` en Python: exactos.
- **Guardado en bloque, todo o nada:** `save_month` guarda un mes entero en una transacción. Si la fila 3 falla, se deshacen también la 1 y la 2 (test `test_one_bad_row_saves_nothing`).
- **`LEFT JOIN` + `COALESCE`:** `monthly_totals` une las empleadas con sus sumas. Un `JOIN` normal haría desaparecer a quien no tiene nada ese mes; `LEFT JOIN` la mantiene con `NULL`, y `COALESCE(x, 0)` lo convierte en 0.

```sql
SELECT e.name, COALESCE(c.fixed, 0)
FROM employees e
LEFT JOIN (SELECT employee_id, SUM(amount) AS fixed FROM cleanings GROUP BY employee_id) c
  ON c.employee_id = e.id;
```

## Errores típicos

- **Olvidar filtrar por `user_id`:** una usuaria vería o cambiaría tareas de otra. Por eso `update`/`complete` buscan por `id` **y** `user_id`.
- **Construir SQL pegando texto** (`"... WHERE title = '" + titulo + "'"`): permite *inyección SQL*. SQLAlchemy envía los valores aparte; el test `test_text_is_stored_exactly` lo comprueba con `'; DROP TABLE tasks; --`.
- **Índices de más:** aceleran las lecturas pero frenan las escrituras. Solo los que usan las consultas frecuentes.
