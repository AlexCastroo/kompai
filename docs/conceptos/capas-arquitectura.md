# Capas de la arquitectura

## Qué es

Kompai es un **monolito modular**: un solo programa (un solo servidor que se despliega de una vez), pero organizado en carpetas con responsabilidades separadas.

## Por qué lo necesitamos

Si todo el código estuviera en un único archivo, cambiar una cosa (por ejemplo, pasar de WhatsApp a Telegram) obligaría a tocar todo.
Separar responsabilidades permite cambiar una pieza sin romper las demás y probar cada pieza por separado.

## Cómo funciona

Cada capa solo "conoce" a las capas que tiene debajo:

```
┌───────────────────────────────────────────────────────┐
│ api/             Entrada HTTP: webhooks y endpoints    │  ← habla con el exterior
│                  Traduce peticiones a nuestro formato  │
├───────────────────────────────────────────────────────┤
│ application/     Casos de uso: QUÉ hacer               │  ← la lógica de la app
│                  "llega un mensaje → decido respuesta" │
├───────────────────────────────────────────────────────┤
│ ai/       (Hito 3)  Hablar con el modelo de lenguaje   │
│ domain/   (futuro)  Entidades: Tarea, Recordatorio…    │
├───────────────────────────────────────────────────────┤
│ infrastructure/  CÓMO se habla con servicios externos  │  ← detalles técnicos
│                  WhatsApp Graph API, base de datos…    │
└───────────────────────────────────────────────────────┘
```

**La regla clave:** `application/` no sabe que existe WhatsApp.
Sabe que hay "algo que puede enviar un texto" (un `MessageSender`). Quién es ese algo lo decide quien lo llama.

## Dónde está en Kompai

| Carpeta | Contenido actual |
|---------|------------------|
| `app/api/` | `health.py` (comprobación de vida), `whatsapp_webhook.py` (entrada de WhatsApp) |
| `app/application/` | `handle_message.py`: decide qué responder |
| `app/infrastructure/` | `whatsapp_client.py`: envía mensajes por la API de Meta |
| `app/main.py` | Une todas las piezas al arrancar |
| `app/config.py` | Configuración compartida |

Las carpetas se crean **solo cuando hay código real que poner en ellas** (principio: no adelantar abstracciones).

## Errores típicos

- Meter lógica de negocio en el webhook ("si el texto contiene X, crea una tarea…"). El webhook solo traduce y reparte.
- Que `application/` importe cosas de `infrastructure/` directamente. Debe recibirlas (ver [inyección de dependencias](inyeccion-de-dependencias.md)).
