# Horas extra y otros trabajos en la base de datos — Diseño

**Estado:** APROBADO por la usuaria (2026-12-13)

## Intención

El cuadrante en PDF tiene las tablas «02 Otros trabajos» y «03 Horas extra», pero la base de datos no las cubre bien:
- los otros trabajos son hoy observaciones con importe, sin fecha;
- las horas extra no se guardan en ningún sitio.

La madre apunta los dos tipos igual: **fecha, edificio o motivo, e importe**. En las horas extra añade **las horas**. Nada se calcula: el importe lo dice ella.

## Objetivos / no objetivos / anti-objetivos

- **Objetivos:**
  - Se guardan con fecha.
  - El agente los apunta, consulta y borra.
  - Salen en su tabla del PDF.
  - Suman al «Total a cobrar este mes».
- **No objetivos:**
  - Calcular importes a partir de las horas.
  - Que el edificio tenga que estar dado de alta.
  - Leerlos de la foto del folio (eso es el Hito 17).
- **Anti-objetivos:**
  - Contar dos veces un importe.
  - Que las observaciones con importe que ya existen dejen de sumar.

## Enfoques

| Enfoque | |
|---|---|
| **A) Una tabla `extra_work` con tipo `other` u `overtime`** | ✅ Elegido por la usuaria. Una migración, un solo código de guardar, consultar y borrar |
| B) Dos tablas | Duplica código sin ganar nada |
| C) Reutilizar `cleanings` | Exige un edificio dado de alta y un modo de pago; no encaja con «motivo» libre ni con horas e importe juntos |

## Diseño

**Tabla `extra_work`** (migración `0006`):

| Columna | Tipo / restricción |
|---|---|
| `id` | |
| `user_id` | |
| `employee_id` | FK a `employees` |
| `day` | date |
| `kind` | `other` \| `overtime` |
| `description` | texto, no vacío: el edificio o el motivo |
| `hours` | numérico |
| `amount` | ≥ 0 |

- `hours` es obligatorio y > 0 si `kind = overtime`, y nulo si `kind = other` (CHECK en la base).
- No hay restricción de unicidad: el mismo día puede haber dos trabajos distintos.
- **Llamada repetida:** si el modelo repite una llamada, aparece una fila duplicada. El agente la ve con `get_month` y la borra.

**Agente:**
- **Herramienta nueva `add_extra_work`:**
  - Recibe el mes y una lista de elementos `{employee, day, kind, description, hours, amount}`.
  - Guarda todos o ninguno.
  - La empleada debe existir; si no, el error lo dice, como ya hacen las demás herramientas.
- **`get_month`:** devuelve también `extra_work`, con su `id`.
- **`delete_entry`:** acepta el tipo `extra`.
- **Reglas del prompt:** «horas extra» y «otros trabajos» van a `add_extra_work`; el importe lo dice la usuaria; si falta, se le pregunta.

**Totales:**
- `monthly_totals` suma los extra de cada empleada en una columna nueva, `extras`.
- `total = horas + precio cerrado + cuotas + ajustes + extras`.

**PDF:**
- **02 Otros trabajos:** primero los extra de tipo `other`, ordenados por fecha («dd/mm»). Después, las observaciones con importe, sin fecha, como hoy.
- **03 Horas extra:** 4 columnas (decisión de la usuaria, 2026-12-13): FECHA · MOTIVO / LIMPIEZA · HORAS (p. ej. «2,5 h») · IMPORTE. Si no hay ninguna, una fila vacía; si hay, una fila por cada hora extra, igual que en «Otros trabajos».
- **Altura:**
  - Cada fila de más, en cualquiera de las dos tablas, resta altura a la planificación.
  - **Mi decisión:** si en un mes no cabe todo, el PDF puede ocupar 2 páginas. No se corta nada.
- **Ejemplo para validar la plantilla:** también trae horas extra, para que comprobar una plantilla editada cubra las dos tablas.

**Plantilla ya guardada en producción:**
- Si en la base ya hay versiones editadas de la plantilla, no tendrán el bucle de horas extra.
- En el despliegue se comprueba si hay versiones. Si las hay, la nueva tabla se aplica como edición de esa plantilla y queda una versión nueva, que se puede deshacer.
- Así no se pierden los cambios de diseño.

## Riesgos

- Más filas reducen el espacio de los edificios. Con muchos extras, el PDF pasa a 2 páginas (decisión anterior).
- **Ajustes y otros trabajos se confunden:** una observación con importe y un otro trabajo se parecen. La regla del prompt es:
  - trabajo con fecha o edificio → `add_extra_work`;
  - ajuste del mes (positivo o negativo, sin fecha) → `add_note`.

## Lo que queda al constructor

- Nombres internos.
- Formato exacto de las horas.
- Cómo se aplica la plantilla a las versiones existentes.
