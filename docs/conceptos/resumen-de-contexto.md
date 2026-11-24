# Resumen de contexto

*Estado en Kompai: **no implementado**. Decidido en el diseño del [Hito 5](../hitos/05-historial.md): primero medimos cuántas veces se llena el historial.*

## Qué es

Cuando el historial de la conversación supera el tope, los mensajes que sobran **no se tiran**: se le pide al modelo que los resuma en pocas líneas, y ese resumen entra en el contexto **en lugar de** los mensajes originales.

```
Sin resumen:                        Con resumen:
┌──────────────────────────┐        ┌─────────────────────────────────────┐
│ mensajes 1-4: ✂ se tiran  │        │ RESUMEN (~60 tokens):               │
│ mensajes 5-14: entran     │        │ "Ha apuntado cooperativa y Correos  │
│                           │        │  para mañana. Prefiere ir a las 12." │
└──────────────────────────┘        ├─────────────────────────────────────┤
                                    │ mensajes 5-14: entran                │
                                    └─────────────────────────────────────┘
```

## Por qué lo necesitaríamos

Para que una conversación **larga** no pierda lo importante del principio, sin que el coste crezca con cada mensaje.
Con un tope de 10 mensajes y una ventana de 6 h, en Kompai casi nunca pasaría: por eso aún no está.

## Cómo funciona (resumen que se va actualizando)

1. Llega un mensaje y el historial pasa del tope.
2. **Llamada aparte** al modelo con el resumen anterior + los mensajes que sobran:
   *"Actualiza este resumen con estos mensajes. Máximo 3 frases. Solo hechos útiles."*
3. Se guarda el nuevo resumen y se borran esos mensajes.
4. En la llamada normal entran: el resumen (en las instrucciones) + los últimos N mensajes.

El resumen **sustituye** al anterior, no se acumula: el coste se mantiene plano por larga que sea la conversación.

| | Coste |
|---|---|
| Llamada de resumen | ~300-500 tokens, **solo cuando se pasa del tope** |
| A cambio | ~60 tokens de resumen en cada llamada en vez de cientos de mensajes viejos |
| Latencia | +1-2 s si se hace dentro del mensaje; 0 si se hace **después** de responder, en segundo plano |

### Variante: resumir al terminar la conversación

En vez de resumir cuando el historial se llena, se resume **cuando la conversación termina** (p. ej. tras 6 h sin escribir), y se guardan los hechos que merecen recordarse.
Eso ya es **memoria a largo plazo** ("Mi hija se llama Lucía"): ver [contexto y memoria](contexto-y-memoria.md). En Kompai, Fase 4.

## Dónde está en Kompai

Todavía en ningún sitio. Si se hace, sería un **Hito 5b**: una función de resumen en `app/ai/`, el resumen guardado junto al historial, y una línea más en el log.
La decisión depende del log del Hito 5: `Historial mensajes=10 tope=sí` aparece a menudo → merece la pena.

## Errores típicos (los peligros)

1. **Se pierden detalles.** El modelo decide qué es importante. Si resume "4 garrafas de lejía" como "recados", el "¿cuántas eran?" ya no tiene respuesta.
2. **Deriva.** Es un resumen de un resumen de un resumen: cada actualización puede deformar algo, y el error se queda para siempre.
3. **Invención.** Puede escribir en el resumen algo que nunca se dijo. Y, a diferencia de una tarea, ninguna herramienta lo comprueba.
4. **Privacidad.** El resumen es un dato personal más que hay que guardar y proteger.
5. **Resumir lo que ya está guardado.** Las tareas viven en el almacén de forma exacta; meterlas también en el resumen es duplicar (y arriesgarse a que no coincidan).
