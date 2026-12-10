# Diseño: herramientas del agente para los cuadrantes (Hito 14)

> **Estado: APROBADO** por la usuaria el 2026-12-10.
> Se apoya en el Hito 13: [base de datos de los cuadrantes](2026-12-10-base-de-datos-cuadrantes-design.md).

## Para qué

Que la madre, **escribiendo por WhatsApp**, haga que Kompai guarde y consulte los cuadrantes: empleadas, edificios, limpiezas, cuotas y notas. Las fotos y los audios llegarán en hitos posteriores; aquí la entrada es texto.

## Objetivos

- Con frases normales ("María, asígnale Calle Juanito, todos los jueves, por 130 €/mes") Kompai guarda los datos **sin pedir confirmación** y responde con un resumen de lo guardado.
- Corregir es fácil: ver el mes, borrar lo que está mal y volver a añadir.
- Kompai responde a "¿cuánto cobra Ana en enero?" con los totales calculados por SQL, nunca sumando él.

## No objetivos

- Fotos, audios, PDF, Drive.
- Editar en el sitio (se corrige con borrar + añadir), cambiar el precio por defecto de un edificio, renombrar, dar de baja.
- Tabla de asignaciones: **la usuaria confirmó que asignación y limpiezas son lo mismo en la práctica**. Cada mes se apunta el cuadrante entero; no hay plantilla que se repita sola.
- Lista de empleadas y edificios en las instrucciones (decisión de la usuaria: ahorrar tokens).

## Anti-objetivos

- Que el modelo sume importes o calcule días de la semana de cabeza.
- Que un nombre escrito distinto ("Maria" / "María") cree una segunda empleada y parta sus cuentas en dos.
- Que los cuadrantes cambien el comportamiento de las tareas o encarezcan las llamadas de quien no los usa.

## Enfoques considerados (confirmación antes de guardar)

| Enfoque | Decisión |
|---|---|
| **A. Guardar directamente** y resumir lo guardado | ✅ Elegido por la usuaria |
| B. Confirmación por instrucciones ("resume y espera un sí") | ❌ Recomendado por el asistente; la usuaria prefirió A |
| C. Confirmación forzada por código (borrador + `confirmar`) | ❌ Más piezas |

Consecuencia de A: **borrar y consultar entran ya en este hito** (sin ellas, un error no se podría corregir). **Única excepción** a guardar directamente: antes de dar de alta una empleada o un edificio **nuevos**, Kompai pregunta (salvo que la usuaria ya lo haya dicho claramente: "ha entrado Marta").

## Herramientas (7)

| Herramienta (código) | Nombre en la conversación | Qué hace |
|---|---|---|
| `add_employee` | alta_empleada | Nueva empleada |
| `add_building` | alta_edificio | Nuevo edificio: forma de pago y precio por defecto, periodicidad (texto) |
| `add_cleanings` | añadir_limpiezas | **Una o muchas** limpiezas de un mismo mes, por nombres; lo que falte sale del edificio. Devuelve avisos (p. ej. cuota que falta) |
| `set_monthly_fee` | poner_cuota | Cuota mensual de una empleada en un edificio; **si ya existe, la sustituye** (cambio respecto al Hito 13, donde daba error) |
| `add_note` | añadir_nota | Observación o ajuste (+/−) de un mes |
| `get_month` | ver_mes | Limpiezas, cuotas, notas (con sus **ids** y nombres) y **totales** de un mes |
| `delete_entry` | borrar | Borra una limpieza, cuota o nota por id |

Ejemplo: "María, asígnale Calle Juanito, todos los jueves, por 130 €/mes" →
1. `add_building` (si es nuevo, tras preguntar) · 2. `set_monthly_fee` (mes actual, 130) · 3. `add_cleanings` (los jueves del mes, copiados del calendario) → "Hecho: María lleva Calle Juanito, 5 jueves de diciembre, 130 €/mes."

Si no se dice el mes, se usa el actual y se dice en la respuesta.

## Contexto que recibe el modelo

- **Reglas de los cuadrantes** en las instrucciones: guardar directamente y resumir; preguntar antes de altas nuevas; no sumar nunca (usar `get_month`); corregir con `get_month` + `delete_entry` + añadir.
- **Calendario compacto** del mes actual y el siguiente, al final de las instrucciones (~150 tokens), para copiar los días de la semana sin calcularlos:
  `Diciembre 2026 — lunes: 7, 14, 21, 28 · … · jueves: 3, 10, 17, 24, 31 · …`
- Reglas y calendario **solo cuando las herramientas de cuadrantes están activas** (la app); los scripts y tests de tareas no cambian.

## Nombres

Se comparan ignorando **mayúsculas, espacios al principio/final y tildes** ("Maria", "MARÍA" y "maría " son la misma). Sigue siendo una sola regla en Python (`_key`).

## Arreglos de la revisión del Hito 13 que entran aquí

- Nombres vacíos rechazados en las altas.
- `default_price` no negativo (`CHECK` + mensaje).
- Mensaje propio para una forma de pago inválida del edificio; altas simultáneas con el mismo nombre → mensaje claro, no error en bruto.
- El test de privacidad del log captura todos los niveles.
- "No existen" sin repetir nombres que solo difieren en mayúsculas o tildes.

## Lo que decide el plan

Nombres exactos de los argumentos y sus esquemas JSON, formato del mes (`AAAA-MM`), cómo se convierten los importes (sin pasar por `float`), forma de conectar el almacén de cuadrantes con el agente.
