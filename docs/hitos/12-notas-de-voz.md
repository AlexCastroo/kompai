# Hito 12: notas de voz

**Objetivo:** que la usuaria pueda **dictar** en vez de escribir. Una nota de voz de WhatsApp se pasa a texto y Kompai actúa igual que con un mensaje escrito (tareas y cuadrantes).

Diseño: [../superpowers/specs/2026-12-12-notas-de-voz-design.md](../superpowers/specs/2026-12-12-notas-de-voz-design.md)

## Cómo funciona

```
WhatsApp avisa: "audio, id 123"   (el webhook no trae el audio)
  → Meta: GET /{id} → URL temporal → GET URL (mismo token) → ogg/Opus
  → PyAV: ogg → wav mono 16 kHz          (los modelos de audio no aceptan ogg)
  → gpt-audio-mini (Chat Completions): "escribe literal lo que se dice" → texto
  → agente de siempre (gpt-5.4-mini) → respuesta
  → WhatsApp: 🎤 «lo entendido»\n\nrespuesta
```

## Decisiones

| Decisión | Por qué |
|---|---|
| **Enfoque B2: un modelo de audio solo "escucha"** (decisión de la usuaria) | El agente no cambia; el modelo de audio devuelve texto literal que se puede mostrar. |
| **La línea 🎤 la añade el código**, no el modelo | Sale siempre y es exactamente lo transcrito. Como los cuadrantes se guardan sin confirmar, así un "17" por "7" se ve al momento. |
| **PyAV (`av`) para convertir** (aceptado por la usuaria) | `gpt-audio-mini` solo acepta `mp3`/`wav`; WhatsApp manda `ogg`. La rueda de PyAV trae ffmpeg dentro: no hace falta instalar nada en la imagen Docker. |
| **wav mono 16 kHz** | Suficiente para voz y no necesita codificador mp3 (1 min ≈ 2 MB). |
| **Al historial va la transcripción** (sin la línea 🎤) | La conversación sigue igual que si lo hubiera escrito. |
| **Errores en `app/domain/voice.py`** | La aplicación responde según el error sin importar la infraestructura. |
| **Límites:** 16 MB (WhatsApp) y 5 minutos | Más que eso no es un encargo normal → mensaje claro. |

Mensajes a la usuaria:
- No se entiende / falla algo: *"No he podido entender el audio. ¿Me lo escribes o lo grabas otra vez?"*
- Más de 5 min: *"El audio es demasiado largo (máximo 5 minutos). ¿Me lo mandas en varios más cortos?"*

**Privacidad:** el audio no se guarda; el log solo registra la duración ("Nota de voz recibida: 12 s"), nunca el contenido.

## Prueba real

```bash
uv run python -m scripts.transcribe_audio --demo "María, asígnale Calle Juanito número 32 todos los jueves por ciento treinta euros al mes. Y el día 7 no va."
# 🎤 «María, asígnale calle Juanito número 32 todos los jueves por 130 euros al mes. Y el día 7 no va.»

uv run python -m scripts.transcribe_audio mi_nota.ogg   # con un audio tuyo
```

`--demo` genera la nota con la voz sintética de OpenAI en ogg/Opus (como WhatsApp). Pendiente: probar con audios reales de la madre (ruido, acento, nombres de calles) y por WhatsApp tras desplegar.

## Revisión independiente

Lista para fusionar tras un arreglo:
- **Límite de 4096 caracteres de WhatsApp:** con un audio largo (~5 min) o una respuesta larga, Meta rechazaba el mensaje; los datos quedaban guardados pero la usuaria no recibía nada. Ahora lo entendido se recorta a 1000 caracteres (`…»`) y el mensaje entero a 4096; el agente sigue recibiendo el audio completo.

Pendientes menores: comprobar que la URL de descarga es de Meta antes de mandar el token; descargar por partes si Meta no dice el tamaño; el modelo podría escribir "[inaudible]" en vez de nada (se vería en la línea 🎤); el candado de la usuaria se mantiene durante la transcripción.

## Arreglo tras usarlo en real (2026-12-12)

Con preguntas, `gpt-audio-mini` a veces **respondía** al audio en vez de transcribirlo: con "¿Qué tareas tengo para mañana?" devolvió *"No puedo escuchar ni identificar sonidos…"*, y esa frase llegaba al agente como si la hubiera dicho la usuaria (por eso salían dos "respuestas": la del modelo de audio en la línea 🎤 y la del agente debajo).

Arreglo: la orden *"Transcribe literalmente este audio. No respondas a lo que dice."* va también **en el mensaje del usuario, junto al audio**, no solo en el de sistema. Con eso, las tres pruebas (dos preguntas y un encargo) salieron literales. El modelo de transcripción (enfoque A) también acertó las tres.

Pendiente menor: el nombre "Kompai" se oye como "compay"/"comparsa" (con los dos modelos). No afecta a lo que se guarda.

## Archivos

- `app/infrastructure/whatsapp_client.py` → `download_media(media_id)`
- `app/infrastructure/audio.py` → `to_wav(data, max_seconds)`
- `app/ai/voice.py` → `VoiceNotes.transcribe(media_id)`
- `app/application/handle_message.py` → audio → transcribir → agente → 🎤
- `app/api/whatsapp_webhook.py` → lee `audio.id`; dependencia `get_listener`
- Config: `OPENAI_AUDIO_MODEL` (por defecto `gpt-audio-mini`)

Tests: 204 (17 nuevos: descarga, conversión con un ogg/Opus generado en el test, transcripción, flujo y webhook).
