# Flujo: un mensaje de WhatsApp de principio a fin

Estado: **Hito 2** (respuesta de eco). Se actualizará en cada hito.

## Vista general

```
 ┌──────────┐   1. "Hola"    ┌─────────────┐  2. POST firmado   ┌───────┐   ┌──────────────────────────┐
 │  Móvil   │ ─────────────► │ Servidores  │ ─────────────────► │ ngrok │ ─►│ Kompai (tu PC :8000)      │
 │ usuaria  │                │  de Meta    │ ◄───────────────── │       │ ◄─│ api/whatsapp_webhook.py   │
 └──────────┘                └─────────────┘  3. 200 inmediato  └───────┘   └────────────┬─────────────┘
      ▲                             ▲                                                     │ 4. segundo plano
      │                             │                                                     ▼
      │                             │                                        ┌──────────────────────────┐
      │                             │                                        │ application/              │
      │                             │                                        │ handle_message.py         │
      │                             │                                        │ decide: "Eco: Hola"       │
      │                             │                                        └────────────┬─────────────┘
      │                             │      5. POST /v25.0/{phone_id}/messages             │
      │                             │         Authorization: Bearer <token>               ▼
      │                             └──────────────────────────────────────── ┌──────────────────────────┐
      │      6. "Eco: Hola"                                                    │ infrastructure/           │
      └─────────────────────────────────────────────────────────────────────── │ whatsapp_client.py        │
                                                                               └──────────────────────────┘
```

## Paso a paso

| # | Quién | Qué pasa | Código |
|---|-------|----------|--------|
| 1 | Usuaria | Escribe al número de Kompai | — |
| 2 | Meta | Envía un `POST` con el mensaje en JSON y la cabecera `X-Hub-Signature-256` | — |
| 2a | Kompai | Comprueba la firma con el App Secret. Si falla → 403 | `is_valid_signature()` |
| 2b | Kompai | Parsea el JSON con los modelos Pydantic | `WebhookPayload` |
| 2c | Kompai | Recorre `entry → changes → messages` e ignora los avisos de estado | `receive()` |
| 2d | Kompai | Traduce a `IncomingMessage` (nuestro formato) | `receive()` |
| 3 | Kompai | Responde `200 {"status":"ok"}` a Meta **antes** de procesar | `receive()` |
| 4 | Kompai | En segundo plano decide la respuesta | `handle_message()` |
| 5 | Kompai | Llama a la Graph API de Meta con el token para enviar el texto | `WhatsAppClient.send_text()` |
| 6 | Meta | Entrega el mensaje al móvil desde el número de Kompai | — |

## Los tres secretos y para qué sirve cada uno

| Secreto | Lo genera | Dirección | Para qué |
|---------|-----------|-----------|----------|
| `WHATSAPP_VERIFY_TOKEN` | Nosotros | Meta → Kompai (solo una vez) | Demostrar que la URL del webhook es nuestra |
| `WHATSAPP_APP_SECRET` | Meta | Meta → Kompai (cada POST) | Comprobar que cada aviso viene de Meta |
| `WHATSAPP_ACCESS_TOKEN` | Meta | Kompai → Meta | Autorizar a Kompai a enviar mensajes |

## Variante de desarrollo: mensaje simulado

Mientras la app de Meta no está publicada, Meta no entrega los mensajes reales (pasos 1-2).
`scripts/simulate_message.py` **sustituye a Meta en el paso 2**: construye el mismo JSON y lo firma con el App Secret.
Del paso 2a en adelante, todo es real: incluido el envío a tu móvil.
