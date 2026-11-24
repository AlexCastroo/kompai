# Inyección de dependencias

## Qué es

Una función **recibe** las cosas que necesita (sus *dependencias*) en vez de **crearlas** ella misma.

```python
# ❌ Sin inyección: la función crea su propio cliente
async def handle_message(message):
    client = WhatsAppClient(token="...", ...)   # atado a WhatsApp real
    await client.send_text(...)

# ✅ Con inyección: alguien le pasa el cliente
async def handle_message(message, sender):
    await sender.send_text(...)                 # le da igual quién sea "sender"
```

## Por qué lo necesitamos

1. **Tests:** podemos pasar un cliente falso que no llama a Meta (ver [tests y dobles](tests-y-dobles.md)).
2. **Flexibilidad:** mañana `sender` puede ser Telegram o un simulador, sin cambiar `handle_message`.
3. **Claridad:** viendo la firma de la función sabes exactamente de qué depende.

## Cómo funciona en FastAPI

FastAPI tiene un sistema propio: `Depends(...)`.
Antes de ejecutar el endpoint, FastAPI llama a las funciones de dependencia y le pasa sus resultados:

```python
@router.post("")
async def receive(
    settings: Annotated[Settings, Depends(get_settings)],
    whatsapp: Annotated[WhatsAppClient, Depends(get_whatsapp_client)],
):
```

En los tests, sustituimos una dependencia por otra:

```python
app.dependency_overrides[get_whatsapp_client] = lambda: FakeWhatsAppClient()
```

## `Protocol`: describir "algo que sabe hacer X"

`handle_message` no pide un `WhatsAppClient`: pide un `MessageSender`.

```python
class MessageSender(Protocol):
    async def send_text(self, to: str, body: str) -> None: ...
```

Un `Protocol` dice "me vale cualquier objeto que tenga un método `send_text` con esta forma".
El cliente real y el falso lo cumplen sin heredar de nada (se conoce como *duck typing*: "si camina como un pato…").

## Dónde está en Kompai

- `app/api/health.py` y `app/api/whatsapp_webhook.py`: `Depends(get_settings)` y `Depends(get_whatsapp_client)`.
- `app/application/handle_message.py`: el `Protocol` `MessageSender`.
- `tests/test_health.py` y `tests/test_whatsapp_webhook.py`: `dependency_overrides`.

## Errores típicos

- Olvidar `app.dependency_overrides.clear()` tras un test: la sustitución "contamina" los tests siguientes.
