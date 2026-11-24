# Hito 2: Webhook de WhatsApp con respuesta de eco

**Estado:** ✅ Hecho · commits `54cdf46`, `159e52c`

## Problema

Kompai tiene que **enterarse** de que alguien le escribe por WhatsApp y **contestar**.
Para probar la conexión sin añadir todavía IA, la respuesta es un eco: `"Eco: <lo que escribiste>"`.

## Conceptos introducidos

- [Webhook](../conceptos/webhook.md)
- [Firma HMAC](../conceptos/firma-hmac.md)
- [Tareas en segundo plano](../conceptos/tareas-segundo-plano.md)
- [Túnel (ngrok)](../conceptos/tunel-ngrok.md)
- [Capas de la arquitectura](../conceptos/capas-arquitectura.md)

Flujo completo: [mensaje de WhatsApp](../flujos/mensaje-whatsapp.md).

## Decisiones

| Decisión | Alternativa descartada | Motivo |
|----------|------------------------|--------|
| Verificar la firma HMAC de cada POST | Confiar en cualquier petición | La URL es pública: sin firma, cualquiera podría suplantar a Meta |
| `BackgroundTasks` de FastAPI | Responder dentro del webhook / Celery | Meta exige un 200 rápido. Celery es excesivo para el MVP |
| `httpx` como cliente HTTP, compartido en el `lifespan` | Crear un cliente por petición | Reutiliza conexiones y se cierra limpiamente al apagar |
| Separar en `api/` → `application/` → `infrastructure/` | Todo en el webhook | En el Hito 3 solo cambia `application/` |
| ngrok con dominio fijo | cloudflared (URL distinta en cada arranque) | No hay que reconfigurar Meta cada vez |
| Responder 200 aunque el JSON sea raro | Responder 4xx | Con un error, Meta reintenta el mismo payload sin fin |

## Qué se construyó

| Archivo | Qué hace |
|---------|----------|
| `app/api/whatsapp_webhook.py` | `GET` (verificación) y `POST` (recepción) |
| `app/application/handle_message.py` | `IncomingMessage` (nuestro formato) y `handle_message` (decide la respuesta) |
| `app/infrastructure/whatsapp_client.py` | `WhatsAppClient.send_text()`: llama a la Graph API |
| `app/main.py` | Añade el `lifespan` con el cliente HTTP compartido y la configuración de logs |
| `scripts/simulate_message.py` | Simula un mensaje entrante firmado, como lo haría Meta |
| `tests/` | 8 tests nuevos, con `FakeWhatsAppClient` y `MockTransport` |

**Privacidad:** los logs registran el `id` y el `type` del mensaje, **nunca el texto**.

## Configuración en Meta (resumen)

1. Crear la app → caso de uso "Conectar con los clientes a través de WhatsApp".
2. **Paso 1. Probar:** número de prueba, Phone Number ID, token temporal (24 h), destinatario verificado.
3. **Configuración de la app → Básica:** App Secret (32 caracteres hexadecimales; **no** el App ID).
4. **Paso 2. Configuración de producción → Configurar Webhooks:** URL de devolución de llamada, token de verificación y suscripción a `messages`.

## Problemas encontrados

| Problema | Causa | Solución |
|----------|-------|----------|
| El POST devolvía 404 aunque los tests pasaban | Un proceso huérfano del servidor del Hito 1 seguía ocupando el puerto | Matar el proceso; al parar `fastapi dev`, comprobar que no quedan procesos `python` |
| ngrok: `ERR_NGROK_8012` | ngrok intentaba IPv6 (`::1`) y el servidor escucha en IPv4 | `ngrok http 127.0.0.1:8000` |
| App Secret de 17 dígitos | Se había copiado el App ID | Copiar la "Clave secreta de la app" |
| Los "Hola" reales no llegaban | App de Meta **sin publicar**: Meta solo entrega los webhooks de prueba del panel | Probar con `simulate_message`. Publicar la app más adelante |
| El botón "Test" de `messages` no provocaba el eco | Envía un aviso de estado (`statuses`), no un texto | Comportamiento correcto: se ignora |
| `scripts/simulate_message.py` no encontraba `app` | Python busca los módulos en la carpeta del script | Ejecutarlo como módulo: `python -m scripts.simulate_message` |

## Verificación

- `uv run pytest` → 10 tests en verde.
- Meta verificó el webhook (GET de `facebookplatform`, 200).
- Los eventos de prueba de Meta llegaron con firma válida (POST, 200) y se ignoraron correctamente.
- Mensaje simulado → **"Eco: Hola" recibido en el móvil real**.
- ⏳ Pendiente: recibir mensajes reales del móvil (requiere publicar la app de Meta).

## Preguntas de comprobación

1. ¿Qué diferencia hay entre el `WHATSAPP_VERIFY_TOKEN` y el `WHATSAPP_APP_SECRET`? ¿Cuándo se usa cada uno?
2. Si alguien descubre la URL de tu webhook y le envía un JSON falso, ¿qué pasa? ¿En qué línea se decide?
3. ¿Por qué el webhook responde 200 **antes** de enviar el eco? ¿Qué pasaría si no?
4. Para que Kompai responda con OpenAI en lugar de con eco, ¿qué archivo hay que cambiar? ¿Por qué solo ese?
5. Cuando usas `simulate_message`, ¿qué parte del flujo es simulada y cuál es real?
