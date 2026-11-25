# Documentación de Kompai

Esta carpeta explica **qué** construimos, **por qué** y **cómo funciona**.
El objetivo es poder entender (y explicar) cada pieza del proyecto, no solo que funcione.

> **¿Retomando el trabajo?** Lee primero [ESTADO.md](ESTADO.md): dónde lo dejamos y próximos pasos.

## Cómo leerla

1. Empieza por [forma-de-trabajar.md](forma-de-trabajar.md): el ciclo que seguimos en cada hito.
2. Lee el [flujo de un mensaje de WhatsApp](flujos/mensaje-whatsapp.md) para ver el sistema completo de un vistazo.
3. Recorre los hitos en orden. Cada uno enlaza a los conceptos que introduce.
4. Consulta las fichas de conceptos cuando aparezca un término que no tengas claro.

## Hitos

| # | Hito | Estado |
|---|------|--------|
| 1 | [Esqueleto del backend](hitos/01-esqueleto-backend.md) | ✅ Hecho |
| 2 | [Webhook de WhatsApp con eco](hitos/02-webhook-whatsapp.md) | ✅ Hecho |
| 3 | [Respuestas con OpenAI](hitos/03-openai.md) | ✅ Hecho |
| 4 | [Agent loop + herramientas de tareas](hitos/04-agent-loop.md) | ✅ Hecho |
| 5 | [Historial de conversación](hitos/05-historial.md) | ✅ Hecho |

## Conceptos

| Concepto | En una frase |
|----------|--------------|
| [Capas de la arquitectura](conceptos/capas-arquitectura.md) | Cada carpeta de `app/` tiene una responsabilidad distinta |
| [Configuración y secretos](conceptos/configuracion-y-secretos.md) | Los valores que cambian según el entorno viven en `.env`, nunca en el código |
| [Inyección de dependencias](conceptos/inyeccion-de-dependencias.md) | Las funciones reciben lo que necesitan en vez de crearlo ellas mismas |
| [Webhook](conceptos/webhook.md) | Una URL nuestra a la que otro servicio llama cuando pasa algo |
| [Firma HMAC](conceptos/firma-hmac.md) | Cómo sabemos que un webhook viene de verdad de Meta |
| [Tareas en segundo plano](conceptos/tareas-segundo-plano.md) | Responder rápido a Meta y hacer el trabajo lento después |
| [Túnel (ngrok)](conceptos/tunel-ngrok.md) | Cómo Meta llega a un servidor que corre en tu PC |
| [Tests y dobles](conceptos/tests-y-dobles.md) | Probar el código sin llamar a servicios reales |
| [Modelos de lenguaje (LLM)](conceptos/modelos-de-lenguaje.md) | Qué es y cómo se usa un modelo como los de OpenAI |
| [Llamada a la API de OpenAI](conceptos/llamada-api-openai.md) | Qué se envía a OpenAI, qué devuelve y cómo se gestionan los errores |
| [Agent loop y herramientas](conceptos/agent-loop-y-herramientas.md) | El modelo pide acciones; Python las valida y ejecuta |
| [Contexto y memoria](conceptos/contexto-y-memoria.md) | Qué entra en cada llamada y los distintos tipos de "memoria" |
| [Concurrencia y candados](conceptos/concurrencia-y-candados.md) | Por qué dos mensajes seguidos pueden pisarse y cómo lo evita un candado por usuaria |
| [Resumen de contexto](conceptos/resumen-de-contexto.md) | Resumir lo antiguo para no pagarlo en cada llamada (y sus peligros) — *no implementado* |
| [Tareas programadas](conceptos/tareas-programadas.md) | Cómo Kompai actúa a una hora concreta (resumen de las 8:00) — *Fase 5* |

## Otras carpetas

- `decisions/`: decisiones de arquitectura (ADR). Explican por qué elegimos una opción frente a otras.
