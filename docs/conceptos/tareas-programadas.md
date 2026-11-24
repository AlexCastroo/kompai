# Tareas programadas (resumen diario, recordatorios)

> Ficha anticipada: se implementará en la **Fase 5**. Recoge el diseño conceptual acordado.

## Qué es

Código que se ejecuta **a una hora concreta** o **cada cierto tiempo**, sin que nadie haga una petición.
Ejemplo: "todos los días a las 08:00, envía el resumen de lo pendiente".

## La idea clave: el agente no se despierta solo

Un LLM es **reactivo**: solo funciona cuando alguien lo llama. No tiene reloj ni puede "esperar a las 8".

Por eso **quien se despierta es nuestro código**: un **planificador** (*scheduler*) que ejecuta una función a la hora indicada.
El reparto de responsabilidades es:

| Pieza | Responsabilidad |
|-------|-----------------|
| Planificador (Python) | **Cuándo**: a las 08:00 Europe/Madrid |
| Trabajo `resumen_diario` (Python) | **Qué datos**: consulta la base de datos con las tareas de hoy |
| LLM | **Cómo decirlo**: redacta un mensaje amable con esos datos |
| `WhatsAppClient` | **Entregarlo** |

El modelo nunca decide por su cuenta cuándo actuar ni accede directamente a la base de datos.

## Cómo funcionará

```
 PLANIFICADOR ── 08:00 Europe/Madrid ──► resumen_diario()
                                            │ 1. ¿Ya se envió hoy? → sí: salir (no duplicar)
                                            │ 2. Tareas pendientes de hoy (BD)
                                            │ 3. ¿Ninguna? → no enviar (o "¡día libre!")
                                            │ 4. LLM redacta el resumen con esas tareas
                                            │ 5. Enviar por WhatsApp (texto o plantilla, ver abajo)
                                            │ 6. Marcar "resumen de hoy enviado"
                                            ▼
                                          Móvil: "Buenos días ☀️ Hoy tienes: ir a Correos y limpiar el baño.
                                                  Recuerda que mañana viene el fontanero."
```

## Requisitos previos

| Necesitamos | Porque | Fase |
|-------------|--------|------|
| Base de datos con tareas y fechas | Si no, no hay nada que resumir | 4 |
| Herramienta `create_task` (function calling) | Para que "mañana voy a Correos" quede guardado | 4-5 |
| Planificador | El despertador | 5 |

## Opciones de planificador (decidir en la Fase 5)

| Opción | Ventajas | Inconvenientes |
|--------|----------|----------------|
| **APScheduler** (dentro del servidor) | Sencillo, sin infraestructura extra | Si el servidor está caído a las 8, no se ejecuta; un solo proceso |
| **Celery Beat + Redis** (proceso aparte) | Robusto, reintentos, escala | Más piezas que montar y vigilar |

## ⚠️ Restricción de WhatsApp: la ventana de 24 horas

- Si la usuaria escribió **en las últimas 24 h**, se puede enviar **texto libre**.
- Si han pasado **más de 24 h**, solo se pueden enviar **plantillas aprobadas por Meta** (*message templates*), por ejemplo:
  `"Buenos días, este es tu resumen de hoy: {{1}}"`.
- Las variables de las plantillas tienen límites (por ejemplo, no admiten saltos de línea).

Consecuencia: el resumen diario **necesita una plantilla aprobada**, o se rechazará los días en que la usuaria no haya escrito desde el día anterior.

## Problemas que el diseño debe resolver

- **Horario de verano:** las 08:00 de Madrid son las 06:00 o las 07:00 UTC según la época del año. Hay que programar en `Europe/Madrid`, nunca con una hora UTC fija.
- **Duplicados:** si el servidor se reinicia justo a las 8, no se debe enviar dos veces. Hay que guardar la fecha del último resumen enviado.
- **Servidor apagado a las 8:** ¿se envía al arrancar ("tarde") o se omite? Hay que decidirlo.
- **Hora configurable por la usuaria:** "mejor mándamelo a las 9".
- **Recordatorios puntuales** ("avísame a las 17:30"): mismo mecanismo, pero con una hora concreta guardada en la base de datos en lugar de una hora fija diaria.
