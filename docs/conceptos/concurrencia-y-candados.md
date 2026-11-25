# Concurrencia y candados

## Qué es

- **Concurrencia:** el servidor atiende **varias cosas a la vez**. Mientras un mensaje espera a OpenAI (`await`), Python aprovecha para avanzar con otro.
- **Candado** (*lock*): un "turno". Quien lo tiene trabaja; quien llega después **espera** a que se libere.

## Por qué lo necesitamos

En WhatsApp es normal escribir dos mensajes seguidos:

```
09:00:00  "Mañana voy a Correos"
09:00:02  "y a las 12 al médico"
```

Cada mensaje se procesa [en segundo plano](tareas-segundo-plano.md), y el 2º llega mientras el 1º aún espera a OpenAI. **Sin candado**, pasa esto:

```
mensaje 1: lee historial (vacío) ── espera a OpenAI (3 s) ─────────────── guarda ── envía R1
mensaje 2:        lee historial (¡vacío todavía!) ── espera a OpenAI (2 s) ── guarda ── envía R2
                                                                          ▲
                                         R2 puede llegar ANTES que R1, y sin saber nada del mensaje 1
```

- El 2º no ve el 1º en su historial: el modelo no sabe que "y a las 12" sigue a "Correos".
- Las respuestas pueden llegar **desordenadas**.
- El historial puede guardarse intercalado.

## Cómo funciona

**Con candado por usuaria**, el 2º mensaje espera su turno:

```
mensaje 1: [🔒 lee historial ── OpenAI ── envía R1 ── guarda 🔓]
mensaje 2:  espera ............................................ [🔒 lee historial (con el 1) ── OpenAI ── envía R2 ── guarda 🔓]
```

```python
async with locks.for_user(message.sender):   # coge el turno (o espera)
    reply = await responder.reply(...)
    await sender.send_text(...)
    responder.remember(...)                  # solo si el envío fue bien
# al salir del bloque el turno se libera, AUNQUE haya habido un error
```

- `asyncio.Lock`: el candado de `asyncio`. Esperar el turno **no bloquea el servidor**: mientras tanto atiende otras cosas.
- **Uno por usuaria** (`UserLocks`): los mensajes de Ana no esperan a los de Bea.
- `async with` garantiza que el candado se suelta incluso si OpenAI falla. Si no, un error dejaría a esa usuaria bloqueada para siempre.

## Dónde está en Kompai

| Pieza | Archivo |
|-------|---------|
| `UserLocks` (un `asyncio.Lock` por usuaria) | `app/application/user_locks.py` |
| El candado alrededor de pensar + enviar | `app/application/handle_message.py` |
| Uno para toda la app (en `app.state`) | `app/main.py` → `lifespan` |
| Tests: orden, usuarias en paralelo, liberar tras un error | `tests/test_handle_message.py` |

## Errores típicos

- **Candado global** (uno para todas): funciona, pero cada usuaria espera a las demás. Con muchas usuarias, todo va lento.
- **Crear el candado dentro de la petición**: cada mensaje tendría el suyo y no protegería nada. Tiene que ser **compartido** (por eso vive en `app.state`).
- **Olvidar liberarlo**: con `lock.acquire()` sin `try/finally`, un error deja el candado cogido. `async with` lo evita.
- **Varios procesos de servidor**: cada proceso tiene su memoria y sus propios candados, así que no se ven entre sí. Con varios procesos hace falta un candado **compartido** (p. ej. en la base de datos). Kompai usa un solo proceso; se revisará en la Fase 4.
- **"En orden" = en el orden en que llegan al servidor.** Normalmente coincide con el orden en que se escribieron, pero si Meta entregara los webhooks desordenados, se procesarían en ese orden. Ordenar por la hora de Meta queda fuera de este hito.
- **Esperas largas**: si OpenAI tarda 30 s, el 2º mensaje espera esos 30 s. Es el precio de responder en orden.
