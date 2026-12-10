# Hito 13: Base de datos de los cuadrantes de limpieza

**Estado:** ✅ Hecho (2026-12-10) · tablas, almacén y total mensual con tests contra Postgres · 153 tests · **todavía sin herramientas del agente** (siguiente hito)

Diseño aprobado: [specs/2026-12-10-base-de-datos-cuadrantes-design.md](../superpowers/specs/2026-12-10-base-de-datos-cuadrantes-design.md) · plan: [plans/2026-12-10-hito-13-base-de-datos-cuadrantes.md](../superpowers/plans/2026-12-10-hito-13-base-de-datos-cuadrantes.md)

## Problema

La madre organiza cada mes el trabajo de varias empleadas de limpieza: qué edificios limpia cada una, cuándo y cuánto cobra. Se paga de tres formas (por horas, precio cerrado por limpieza o cuota mensual) y hay muchas excepciones. Kompai necesita guardar esos datos con **estructura** (cuentas exactas) y **flexibilidad** (excepciones sin tocar el código), y que el modelo pueda guardarlos **sin complicaciones** a partir de una foto, un audio o un texto.

## Conceptos

- [Bases de datos y SQL](../conceptos/bases-de-datos-y-sql.md): ampliada con claves ajenas, `CHECK` y `UNIQUE`, `Numeric` frente a `float`, guardado en bloque "todo o nada" y `LEFT JOIN` + `COALESCE`.
- **Datos frente a documentos:** los datos viven en un solo sitio (Postgres); el PDF será una "foto" generada a partir de ellos, nunca una segunda copia editable.

## Alcance

**Dentro:**
- 5 tablas (migración `0003`): `employees`, `buildings`, `cleanings`, `monthly_fees`, `employee_notes`.
- `PostgresCleaningStore` (`app/infrastructure/cleaning_store.py`): `add_employee`, `add_building`, `save_month`, `cleanings`, `monthly_totals`.
- Entidades y entradas en `app/domain/cleanings.py`.

**Fuera (y por qué):**
- Herramientas del agente (`guardar_limpiezas`…) → siguiente hito, sobre `save_month` y `monthly_totals`.
- Editar y borrar → con las herramientas: hasta entonces, guardar dos veces lo mismo **falla** (no se sustituye).
- Foto, audio, PDF y Drive → hitos posteriores.

## Decisiones

### 1. Una fila de `cleanings` = una empleada en una limpieza

Si van dos al mismo edificio el mismo día, son dos filas, cada una con su forma de pago y su importe. No hay reglas de reparto.

### 2. Tres formas de pago, y la base de datos impide mezclarlas

| `pay_mode` | Columnas de dinero | Cobra |
|---|---|---|
| `hourly` | `hours` + `hourly_rate` | `ROUND(hours × hourly_rate, 2)` |
| `fixed` | `amount` | `amount` |
| `monthly` | ninguna | la cuota de `monthly_fees` (la limpieza solo registra el día) |

La restricción `ck_cleanings_pay_fields` rechaza cualquier otra combinación, aunque el código o el modelo se equivoquen.

### 3. Pensado para el modelo

- **Nombres, no ids**, sin distinguir mayúsculas ni espacios sobrantes. Si falta alguno, el error los lista todos para que Kompai pregunte y los dé de alta.
- **Valores por defecto del edificio** para lo que la fila no diga.
- **Un mes en una llamada** (`save_month`) y en una transacción. Los errores dicen dónde: `"Fila 3: ya hay una limpieza de esa empleada en ese edificio ese día."`.
- **Aviso, no error,** si alguien tiene limpiezas mensuales sin cuota.

### 4. El total lo calcula SQL

`monthly_totals` hace una sola consulta: suma limpiezas, cuotas y notas por empleada y las une a `employees` con `LEFT JOIN`, para que también salgan las empleadas sin nada ese mes (con 0).

### 5. Decisiones del asistente (revisables)

| Decisión | Por qué |
|---|---|
| `user_id` en todas las tablas | Como `tasks` y `messages`: los datos de cada usuaria separados. Añadirlo después costaría otra migración |
| Solo almacén de Postgres (sin versión en memoria) | El total es SQL; duplicarlo en Python no aporta |
| Redondeo a céntimos por limpieza | 2,5 h × 12,35 € = 30,875 → 30,88 en cada limpieza, antes de sumar |
| Nombres sin distinguir mayúsculas; **tildes sí** ("Lucia" ≠ "Lucía") | Lo resuelve el error + la confirmación con la madre; igualar tildes añade complejidad |
| Cuota que falta = aviso, no error | La cuota puede llegar en otro mensaje |
| Método `cleanings(user_id, month)` (no estaba en el plan) | Los tests necesitan leer lo guardado; lo usará también el hito de herramientas |

## Cómo probar

```powershell
docker compose up -d
uv run alembic upgrade head
uv run pytest tests/test_cleaning_db.py tests/test_cleaning_store.py tests/test_cleaning_totals.py -v
```

Ver las tablas: `docker compose exec db psql -U kompai -c "\d cleanings"`.

**En producción:** al desplegar esta versión hay que aplicar la migración `0003` (pasos de `deploy/README.md`). Las tablas nuevas empiezan vacías y no afectan a tareas ni historial.
