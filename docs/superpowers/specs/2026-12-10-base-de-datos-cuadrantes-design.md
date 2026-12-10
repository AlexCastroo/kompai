# Diseño: base de datos de los cuadrantes de limpieza (versión 1)

> **Estado: APROBADO** por la usuaria el 2026-12-10.
> Es la versión 1: se irá cambiando con migraciones de Alembic según aparezcan casos reales.

## Para qué

La madre organiza cada mes el trabajo de **varias empleadas de limpieza**: qué edificios limpia cada una, cuándo y cuánto cobra. Hoy lo hace a mano en cuadrantes.

Kompai debe guardar esos datos de forma **estructurada** (para que las cuentas sean exactas y se puedan consultar) pero **flexible** (hay muchas excepciones: precios distintos según la empleada, pluses, días que faltan, edificios compartidos…).

## Objetivos

- Una **única fuente de verdad**: PostgreSQL (el que ya usa Kompai desde el Hito 6).
- Totales por empleada y mes **calculados por código/SQL**, nunca por el modelo.
- Todo **editable** desde WhatsApp ("quítale el 14 a Lucía").
- El histórico **no cambia** cuando cambia un precio.
- Responder preguntas tipo "¿cuánto cobró Lucía en marzo?" con consultas SQL.

## No objetivos

- Reglas rígidas de tarifas: cada excepción nueva obligaría a cambiar el esquema.
- Hacer cumplir la periodicidad (es informativa).
- Hoja de cálculo (Google Sheets) como segunda copia editable: obligaría a sincronizar dos fuentes de verdad.
- Documentos Word.

## Anti-objetivos (sería un fracaso aunque funcione)

- Que el modelo sume importes.
- Que cambiar un precio hoy altere lo que cobró alguien hace meses.
- Que una excepción real no se pueda registrar sin tocar el código.

## Arquitectura de datos

```
foto / audio / texto ──► Kompai ──► PostgreSQL  ← ÚNICA verdad (datos + cálculos)
                                        │ cada vez que cambia algo
                                        ▼
                                   PDF (plantilla) ──► Drive (vía MCP) + WhatsApp
```

- **Datos** (quién, dónde, cuándo, cuánto): solo en PostgreSQL.
- **Documentos** (PDF): una "foto" de los datos para verlos o enviarlos; se regeneran tras cada cambio. No son una segunda base de datos.
- **Drive**: solo archivador de PDFs.

## Enfoques considerados

| Enfoque | Resumen | Decisión |
|---|---|---|
| A. Reglas estrictas | Tablas de tarifas por edificio/empleada/tipo | ❌ Cada excepción nueva cambia el esquema |
| B. Acuerdo mensual + ajustes | `acuerdos` (empleada × edificio × mes) para todo tipo de pago | ❌ Más abstracto de lo necesario para pagos por horas o por limpieza |
| C. Todo libre (JSON) | Cada cuadrante, un bloque que rellena el modelo | ❌ Totales y consultas dependerían del modelo |
| D. Esquema de la usuaria + `PreciosEdificio` | Precio mensual en una tabla con historial (`desde_fecha`) | ❌ No resolvía edificios compartidos por varias empleadas |
| E. Repartir la cuota mensual entre las limpiezas | 130 €/mes ÷ 4 limpiezas = 32,50 € por fila | ❌ Si falta un día o hay una limpieza extra, habría que recalcular todas las filas del mes |
| **F. Esquema de la usuaria + cuotas mensuales** | Ver abajo | ✅ **Elegido** |

## Esquema (5 tablas)

```
Empleados         id, nombre
Edificios         id, nombre (normalmente la dirección: "Calle Martín Belda 32"),
                  periodicidad? (texto libre: "4 veces/mes"),
                  forma_pago_defecto (hora | cerrado | mes), precio_defecto?
Limpiezas         id, fecha, edificio →, empleado →,
                  forma_pago (hora | cerrado | mes),
                  horas?, precio_hora?,      ← si forma_pago = hora
                  importe?,                  ← si forma_pago = cerrado
                  nota?
CuotasMensuales   id, mes, edificio →, empleado →, importe
Notas             id, empleado →, mes, observación, importe?
```

### Reglas

1. **Cada fila de Limpiezas = UNA empleada en UNA limpieza.** Si van dos a la misma limpieza, son dos filas (misma fecha y edificio, distinta empleada), cada una con su forma de pago y su importe. No hay reglas de reparto: Kompai propone uno (p. ej. a partes iguales) y la madre lo corrige.
2. **Tres formas de pago:**
   - `hora`: cobra `horas × precio_hora` por esa limpieza.
   - `cerrado`: cobra `importe` por esa limpieza.
   - `mes`: la limpieza solo **registra el día**; el dinero está en **CuotasMensuales** (una fila por empleada × edificio × mes). Si dos empleadas comparten un edificio mensual, cada una tiene su cuota (p. ej. 80 € y 50 €).
3. **Coherencia garantizada por la base de datos** (restricciones `CHECK`):
   - `hora` → `horas` y `precio_hora` obligatorios, `importe` vacío.
   - `cerrado` → `importe` obligatorio, `horas`/`precio_hora` vacíos.
   - `mes` → `horas`, `precio_hora` e `importe` vacíos.
4. **Los valores del edificio son solo por defecto** (`forma_pago_defecto`, `precio_defecto`): sirven para rellenar filas nuevas. Lo que cuenta es lo guardado en cada limpieza o cuota, así cambiar el precio del edificio **no altera el pasado**.
5. **Notas**: con `importe` es un **ajuste** que suma o resta ("Cristales extra +20", "Faltó un día −40"); sin importe, solo una observación.

### Total de una empleada en un mes

```
total = Σ (horas × precio_hora)   de sus limpiezas "hora"    del mes
      + Σ importe                 de sus limpiezas "cerrado" del mes
      + Σ importe                 de sus CuotasMensuales     del mes
      + Σ importe                 de sus Notas               del mes
```

Lo calcula el código (SQL, con tests), nunca el modelo.

## Ejemplo (enero)

- **Martín Belda 32**: Lucía, 4 veces/mes, **130 €/mes**.
- **Calle Sol 4**: Ana, 3 veces/mes, **por horas** a 12 €/h.

**Empleados**

| id | nombre |
|---|---|
| 1 | Lucía |
| 2 | Ana |

**Edificios**

| id | nombre | periodicidad | forma_pago_defecto | precio_defecto |
|---|---|---|---|---|
| 1 | Martín Belda 32 | 4 veces/mes | mes | 130 |
| 2 | Calle Sol 4 | 3 veces/mes | hora | 12 |

**Limpiezas**

| fecha | edificio | empleada | forma | horas | €/h | importe |
|---|---|---|---|---|---|---|
| 07/01 | Martín Belda 32 | Lucía | mes | | | |
| 14/01 | Martín Belda 32 | Lucía | mes | | | |
| 21/01 | Martín Belda 32 | Lucía | mes | | | |
| 28/01 | Martín Belda 32 | Lucía | mes | | | |
| 08/01 | Calle Sol 4 | Ana | hora | 3 | 12 | |
| 15/01 | Calle Sol 4 | Ana | hora | 3 | 12 | |
| 22/01 | Calle Sol 4 | Ana | hora | 2,5 | 12 | |

**CuotasMensuales**

| mes | edificio | empleada | importe |
|---|---|---|---|
| 2027-01 | Martín Belda 32 | Lucía | 130 |

**Notas**

| mes | empleada | observación | importe |
|---|---|---|---|
| 2027-01 | Ana | Cristales extra | +20 |
| 2027-01 | Lucía | Faltó el 14, sin descuento | |

**Total de enero**

| empleada | por horas | cerrado | cuotas | ajustes | **total** |
|---|---|---|---|---|---|
| Lucía | 0 | 0 | 130 | 0 | **130 €** |
| Ana | 102 (8,5 h × 12) | 0 | 0 | +20 | **122 €** |

## Cómo lo usa el modelo (añadido 2026-12-10)

Prioridad: **simplicidad**. Da igual cómo llegue la información (foto, audio o texto): el modelo la convierte en una lista y la guarda por **un solo camino**.

1. **Nombres, no ids.** El modelo escribe "Lucía" y "Martín Belda 32". Si un nombre no existe, el guardado falla diciendo cuál, Kompai pregunta a la madre ("¿Ana es una empleada nueva?") y la crea antes de reintentar.
2. **El edificio rellena lo que falte.** Si la fila no dice forma de pago ni precio, se usan `forma_pago_defecto` y `precio_defecto` del edificio.
3. **Guardado en bloque.** Un cuadrante entero (limpiezas, cuotas y notas de un mes) se guarda en **una llamada** y en una transacción: si una fila falla, no se guarda ninguna y el error (en español, con el número de fila) vuelve al modelo para corregirla.

Se descartó guardar en archivos JSON en vez de Postgres: funcionaría con este volumen, pero sería un segundo sistema de almacenamiento junto al que ya está desplegado y con copias de seguridad.

## Sobre la futura base de datos vectorial

Los embeddings **no** sirven para preguntas numéricas ("¿cuánto cobró Lucía en marzo?"): encuentran textos parecidos, no hacen cuentas. Para eso el modelo llamará a **herramientas que ejecutan consultas SQL** sobre estas tablas. Los vectores tendrán sentido más adelante para **texto libre**: observaciones de Notas y documentos de Drive.

## Pendiente de validar

- **Folio real de la madre** (foto, con nombres tapados): comprobar que el esquema cubre su caso. Si no, se ajusta con una migración.

## Lo que decide el plan del hito (no este documento)

- Tipos de columnas (importes en `Numeric(10, 2)`, nunca `float`), índices, nombres en inglés o español en el código, cómo se representa `mes` (p. ej. fecha del día 1).
- Borrado (qué pasa con las limpiezas si se borra una empleada).
- Migración de Alembic, repositorio de acceso a datos y tests del cálculo del total.

## Fuera de este documento (otros hitos)

- Herramientas del agente para crear, editar y consultar estos datos.
- Lectura de la foto del folio y de audios; confirmación por WhatsApp antes de escribir.
- Generación del PDF (plantilla HTML → PDF) y subida a Drive mediante MCP.
