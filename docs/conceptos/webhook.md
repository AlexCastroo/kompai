# Webhook

## Qué es

Una **URL de nuestro servidor a la que otro servicio llama cuando ocurre algo**.

Hay dos formas de enterarse de que ha llegado un mensaje:

| Polling (preguntar) | Webhook (que te avisen) |
|---------------------|-------------------------|
| "¿Hay mensajes nuevos?" cada X segundos | Meta llama a nuestra URL cuando llega uno |
| La mayoría de las veces la respuesta es "no" y es trabajo perdido | Solo hay tráfico cuando pasa algo |
| Siempre hay un retraso de hasta X segundos | Inmediato |

WhatsApp Cloud API funciona **solo con webhooks**.

## Por qué lo necesitamos

Sin webhook, Kompai no podría enterarse de que alguien le ha escrito.

## Cómo funciona

La misma URL (`/webhook/whatsapp`) atiende dos tipos de petición:

### GET: verificación (una sola vez, al configurar el webhook en Meta)

```
Meta   ── GET ?hub.mode=subscribe&hub.verify_token=XYZ&hub.challenge=8842101 ──►  Kompai
Kompai    ¿XYZ coincide con WHATSAPP_VERIFY_TOKEN?
Kompai ── sí: responde "8842101"  /  no: responde 403 ──────────────────────────►  Meta
```

Devolver el `challenge` demuestra que el servidor está vivo **y** que conoce el token acordado.

### POST: eventos (cada vez que pasa algo)

Meta envía un JSON. Un mismo `POST` puede traer varios eventos agrupados:

```
payload
└── entry[]                 (una por cuenta de WhatsApp Business)
    └── changes[]           (cada cambio)
        ├── field           "messages", "message_template_quality_update"…
        └── value
            ├── messages[]  ← mensajes nuevos (lo que nos interesa)
            └── statuses[]  ← avisos: enviado / entregado / leído
```

Qué hace Kompai con cada `POST` (en este orden):

1. **Verificar la firma**: ¿viene de verdad de Meta? (ver [firma HMAC](firma-hmac.md)). Si no, responde 403.
2. **Parsear** el JSON con Pydantic.
3. **Filtrar**: quedarse con `messages[]` e ignorar los avisos de estado.
4. **Traducir** cada mensaje a nuestro formato (`IncomingMessage`).
5. **Programar** el procesamiento en segundo plano (ver [tareas en segundo plano](tareas-segundo-plano.md)).
6. **Responder 200 enseguida.**

El webhook **no decide qué contestar**. Solo hace de puerta de entrada: seguridad, traducción y reparto.

## Dónde está en Kompai

`app/api/whatsapp_webhook.py`: funciones `verify` (GET) y `receive` (POST).

## Errores típicos

- **No suscribirse al campo `messages`** en el panel de Meta: el webhook queda verificado, pero no llegan mensajes.
- **App de Meta sin publicar:** Meta solo envía los webhooks de prueba del panel, no los mensajes reales.
- **Responder lento o con error:** Meta reintenta el envío y llegan mensajes duplicados.
- **El botón "Test" del campo `messages`** envía un aviso de estado, no un texto, así que no provoca respuesta.
