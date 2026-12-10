# Hito 14: Herramientas del agente para los cuadrantes

**Estado:** ✅ Hecho (2026-12-10) · verificado con OpenAI real y Postgres (`ask_ai --cuadrantes`) · 187 tests

Diseño: [specs/2026-12-10-herramientas-cuadrantes-design.md](../superpowers/specs/2026-12-10-herramientas-cuadrantes-design.md) · plan: [plans/2026-12-10-hito-14-herramientas-cuadrantes.md](../superpowers/plans/2026-12-10-hito-14-herramientas-cuadrantes.md) · base de datos: [Hito 13](13-base-de-datos-cuadrantes.md)

## Problema

El Hito 13 dejó las tablas y el almacén, pero el modelo no podía usarlos. Ahora la madre, escribiendo por WhatsApp, tiene que poder dar de alta empleadas y edificios, apuntar limpiezas, cuotas y ajustes, preguntar cuánto cobra cada una y corregir errores.

## Conceptos

- [Agent loop y herramientas](../conceptos/agent-loop-y-herramientas.md): mismo patrón (esquema estricto + Pydantic + registro). Lo nuevo: **herramientas opcionales** (solo se ofrecen si el agente tiene su almacén) y **contexto de apoyo** (un calendario para que el modelo copie fechas en vez de calcularlas).
- **Coste fijo por llamada:** cada herramienta ofrecida viaja en TODAS las llamadas, se use o no.

## Alcance

**Dentro:** 7 herramientas (`app/ai/cleaning_tools.py`), reglas y calendario en las instrucciones, conexión en la app, `ask_ai --cuadrantes`, arreglos de la revisión del Hito 13 y migración `0004`.

**Fuera:** fotos, audios, PDF, Drive, editar en el sitio, renombrar, dar de baja, lista de nombres en el prompt (decisión de la usuaria).

## Decisiones

### 1. Guardar directamente (opción A, de la usuaria)

Sin confirmación previa; Kompai resume lo guardado. Por eso consultar (`get_month`) y borrar (`delete_entry`) entran ya: corregir = ver ids → borrar → volver a añadir. **Excepción:** preguntar antes de dar de alta empleadas o edificios nuevos, salvo que lo digan claramente.

### 2. Las 7 herramientas

| Herramienta | Qué hace |
|---|---|
| `add_employee` · `add_building` | Altas (por nombre; el edificio con forma de pago y precio por defecto) |
| `add_cleanings` | Una o muchas limpiezas de **un** mes (si mezcla meses: error, nada guardado) |
| `set_monthly_fee` | Cuota mensual; **la sustituye** si ya existía y devuelve la anterior |
| `add_note` | Observación o ajuste (+/−) |
| `get_month` | Limpiezas, cuotas, notas (con ids y nombres) y totales calculados por SQL |
| `delete_entry` | Borra una limpieza, cuota o nota por id (nunca de otra usuaria) |

Importes hacia el modelo como texto con dos decimales (`"130.00"`): exactos, y `json.dumps` no acepta `Decimal`. Desde el modelo llegan como número y Pydantic los convierte a `Decimal` sin pérdida (`12.35` → `Decimal("12.35")`, test `test_money_arguments_are_exact`).

### 3. Calendario en las instrucciones

Una línea por mes (actual y siguiente): `Diciembre 2026 — lunes: 7, 14, 21, 28 · … · jueves: 3, 10, 17, 24, 31 · …`. El modelo **copia** los jueves en vez de calcularlos. En la prueba real guardó exactamente los 5 jueves de diciembre.

### 4. Herramientas de cuadrantes solo con su almacén

`Agent(..., cleanings=None)`: sin almacén (scripts `ask_ai`/`token_lab`, tests de tareas), ni herramientas ni reglas ni calendario. Las mediciones anteriores siguen siendo comparables.

### 5. Nombres sin tildes

`_key` ignora mayúsculas, espacios y **tildes**: "Maria" encuentra a "María", y dar de alta "Maria" con "María" existente da "Ya existe". Evita que una falta de tilde parta las cuentas de una empleada en dos.

### 6. Decisiones del asistente (revisables)

| Decisión | Por qué |
|---|---|
| Nombres de herramientas en inglés | Como las de tareas; al modelo le da igual |
| Una llamada de `add_cleanings` por mes | `save_month` es por mes; mezclar meses daría errores confusos |
| Horas también como texto con 2 decimales | Coherencia con los importes |
| `ask_ai --cuadrantes` usa la base de desarrollo, usuaria `terminal` | Los cuadrantes viven solo en Postgres |

## Diario

**Prueba real 1 (gpt-5.4-mini):** "María, asígnale Calle Juanito, todos los jueves, por 130 €/mes" → solo llamó a `set_monthly_fee`; **no apuntó los jueves** pero respondió "queda asignada". Después, "quita la limpieza del día 10" → "no veo ninguna limpieza".
**Arreglo:** regla nueva en `CLEANING_RULES`: asignar con días son DOS cosas, cuota **y** `add_cleanings` (test `test_assigning_with_weekdays_saves_the_cleanings_too`).

**Prueba real 2:**

| Mensaje | Herramientas | Respuesta |
|---|---|---|
| Ha entrado María a trabajar | `add_employee` | He apuntado a María como nueva empleada |
| Hay un edificio nuevo, Calle Juanito, se paga por mes | `add_building` | Dado de alta con pago mensual |
| María, asígnale Calle Juanito, todos los jueves, por 130 €/mes | `set_monthly_fee` + `add_cleanings` | …cuota de 130 €/mes. También he guardado las 5 limpiezas del mes |
| ¿Cuánto cobra María este mes? | `get_month` | 130 € |
| Quita la limpieza del día 10 | `get_month` → `delete_entry` | Hecho, he quitado la limpieza del día 10 |
| ¿Cuánto cobra María este mes? | `get_month` | Sigue cobrando 130 € |

En la base: limpiezas los jueves 3, 17, 24 y 31 de diciembre (la del 10, borrada) y cuota de 130,00 €.

**Coste:** un "Hola" pasa de **~840 a ~2.040 tokens de entrada** por llamada (+1.200: las 7 definiciones, las reglas y el calendario). Lo pagan todos los mensajes, también los de tareas. Como el prompt ya supera los 1.024 tokens, OpenAI puede reutilizar la parte fija (*prompt caching*, más barata) si se mantiene igual al principio. Medirlo con `token_lab` en un hito posterior; si pesa, opciones: descripciones más cortas o activar los cuadrantes solo para ciertas usuarias.

**Revisión independiente:** lista para fusionar tras dos arreglos:
- **Límite de vueltas 5 → 8** (`Agent.max_turns`): una asignación completa (alta de empleada y de edificio, cuota, limpiezas y consulta) son 5 vueltas con herramientas + la respuesta. Con 5, todo quedaba guardado pero la usuaria recibía "lo siento"; al reenviar, una nota con importe se duplicaba (test `test_default_turns_allow_a_full_assignment`).
- **`delete_entry` dice qué ha borrado** ("limpieza del 2026-12-10 de María en Calle Juanito"): sin confirmación previa, es la única forma de notar si el modelo confundió una limpieza con una cuota del mismo id.

Pendientes menores: "ñ" también se iguala a "n" al comparar nombres ("Peña" = "Pena"; casi siempre deseable); la capa de IA usa el almacén concreto de Postgres en vez de un protocolo (solo tipos).

## Cómo probar

```powershell
docker compose up -d
uv run alembic upgrade head
uv run pytest -q
uv run python -m scripts.ask_ai --cuadrantes        # conversación con cuadrantes (base de desarrollo)
```

**En producción:** el despliegue aplica las migraciones `0003` y `0004` (las tablas empiezan vacías).
