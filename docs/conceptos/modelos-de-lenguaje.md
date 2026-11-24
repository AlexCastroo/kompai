# Modelos de lenguaje (LLM)

## Qué es

Un **LLM** (*Large Language Model*) es un modelo entrenado con enormes cantidades de texto que, dado un texto de entrada, **genera el texto que más probablemente debería venir después**.
OpenAI ofrece varios (de distintos tamaños, velocidades y precios) a través de una API HTTP.

## Por qué lo necesitamos

Es el "cerebro" de Kompai: entiende el lenguaje natural ("mañana tengo que ir a Correos y comprar comida") y genera respuestas.
Más adelante (Hito 4) también **decidirá qué herramienta usar** (crear tarea, buscar en la memoria…).

## Cómo funciona

### Una llamada a la API

```
Kompai ──► OpenAI:   modelo        = "gpt-…"
                     instrucciones = "Eres Kompai, un asistente… Hoy es lunes 24/11…"   (system prompt)
                     entrada       = "¿Qué me recomiendas cenar?"                      (mensaje de la usuaria)
                     máx. tokens   = 500
OpenAI ──► Kompai:   texto generado = "Algo ligero: una tortilla francesa con…"
```

### Conceptos clave

| Concepto | Qué significa | Por qué importa |
|----------|---------------|-----------------|
| **Token** | Trozo de texto (aprox. ¾ de palabra) | Se paga por token, de entrada y de salida |
| **System prompt / instrucciones** | Texto que define quién es el asistente y cómo debe comportarse | Define la personalidad y las reglas de Kompai |
| **Sin estado (*stateless*)** | El modelo **no recuerda nada** entre llamadas | Para que "recuerde", hay que enviarle el historial en cada llamada (Fase 4) |
| **Ventana de contexto** | Máximo de tokens que admite una llamada | Limita cuánto historial o cuántos documentos podemos enviarle |
| **Alucinación** | El modelo inventa datos con total seguridad | Nunca confiar en él para datos que no le hemos dado |
| **Latencia** | Tarda de 1 a 10 s en responder | Por eso respondemos en [segundo plano](tareas-segundo-plano.md) |

### Lo que el modelo NO sabe por sí mismo

- **La fecha de hoy:** hay que decírsela en las instrucciones.
- **Quién es la usuaria** y qué tareas tiene: hay que dárselo (memoria, Fase 4) o dejar que lo consulte (herramientas, Hito 4).
- **Lo que se dijo en el mensaje anterior:** cada llamada empieza de cero.

## Dónde está en Kompai

Se incorporará en el Hito 3 (`app/ai/`). Ver [el diseño del Hito 3](../hitos/03-openai.md).

## Errores típicos

- Esperar que recuerde la conversación sin enviarle el historial.
- No limitar la longitud de las respuestas (coste y mensajes de WhatsApp enormes).
- Meter secretos o datos sensibles innecesarios en el prompt: todo lo que se envía sale hacia OpenAI.
