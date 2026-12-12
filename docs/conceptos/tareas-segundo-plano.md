# Tareas en segundo plano

## Qué es

Ejecutar un trabajo **después** de haber respondido a la petición HTTP, en lugar de hacer esperar a quien llamó.

## Por qué lo necesitamos

Meta espera un `200` **en pocos segundos**. Si tardamos más, considera que el aviso se perdió y **lo reenvía**: la usuaria recibiría la respuesta dos o tres veces.

Hoy contestar es rápido (eco), pero desde el Hito 3 cada respuesta implica llamar a OpenAI, que puede tardar varios segundos.

## Cómo funciona

```
SIN segundo plano:
Meta ──POST──► Kompai ── OpenAI (5 s) ── envía WhatsApp ──► 200   ❌ Meta ya se cansó y reintenta

CON segundo plano:
Meta ──POST──► Kompai ──► 200 (en milisegundos) ✅
                 └──► después: OpenAI (5 s) → envía WhatsApp
```

FastAPI incluye `BackgroundTasks`: se añade una función a la lista y FastAPI la ejecuta justo después de enviar la respuesta.

```python
background_tasks.add_task(handle_message, incoming, whatsapp)
return {"status": "ok"}   # esto se envía primero
```

Como nadie espera el resultado, **si la tarea falla no hay a quién devolverle el error**.
Por eso `handle_message` captura las excepciones y las registra en el log (`logger.exception`).

## Limitaciones (y cuándo cambiarlo)

`BackgroundTasks` se ejecuta **dentro del mismo proceso** del servidor:
- Si el servidor se reinicia a mitad de una tarea, esa tarea se pierde.
- No hay reintentos automáticos.

Para el MVP es suficiente. Cuando necesitemos tareas programadas (recordatorios, resumen diario) o garantías de que nada se pierde, usaremos **Celery + Redis** (Fase 5).

## Dónde está en Kompai

- `app/api/whatsapp_webhook.py`: `background_tasks.add_task(...)`.
- `app/application/handle_message.py`: el `try/except` con `logger.exception`.

## Trabajo que usa CPU: `asyncio.to_thread` (Hito 12)

`BackgroundTasks` y `async` sirven mientras el trabajo es **esperar** (a OpenAI, a la base de datos, a Meta): durante la espera, el servidor atiende a otras usuarias.

Pero convertir un audio de ogg a wav no espera: **calcula**. Si se hace directamente dentro de una función `async`, bloquea el bucle de eventos y **todo Kompai se para** hasta que acaba.

```python
wav, seconds = await asyncio.to_thread(to_wav, data)   # se ejecuta en otro hilo
```

`asyncio.to_thread` manda la función a un hilo aparte y espera su resultado sin bloquear: mientras se convierte el audio, los demás mensajes se siguen atendiendo.

Regla: **esperar → `await`; calcular mucho → `to_thread`**.

En Kompai: [`app/ai/voice.py`](../../app/ai/voice.py).
