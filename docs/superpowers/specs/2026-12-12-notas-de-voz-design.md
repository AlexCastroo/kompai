# Diseño: notas de voz entrantes (Hito 12)

> **Estado: APROBADO** por la usuaria (2026-12-10/12). Diseño corto.

## Para qué

Que la madre pueda **dictar** en vez de escribir: una nota de voz de WhatsApp se convierte en texto y Kompai actúa igual que con un mensaje escrito (tareas y cuadrantes).

## Decisiones de la usuaria

- **Mostrar lo entendido:** la respuesta empieza con `🎤 «transcripción»`. Como los cuadrantes se guardan sin confirmar, es la forma de detectar un error de transcripción al momento.
- **Enfoque B2 ("mezclar modelos"):** un modelo de OpenAI que entiende audio (`gpt-audio-mini`) pasa la nota de voz a texto; el agente sigue siendo `gpt-5.4-mini`, sin cambios.
- **Aceptada la dependencia `av` (PyAV, ~35 MB):** los modelos de audio solo aceptan `mp3`/`wav` y WhatsApp envía `ogg` (Opus), así que hay que convertir.

## Enfoques considerados

| Enfoque | Decisión |
|---|---|
| A. Modelo de transcripción (acepta `ogg`, sin dependencias, más barato) | ❌ La usuaria prefirió B2 |
| B1. Un modelo de audio como agente completo para los audios | ❌ No da una transcripción fiable que mostrar; agente distinto según el canal |
| **B2. Modelo de audio solo para "escuchar" + agente de siempre** | ✅ Elegido |
| C. Transcribir como herramienta del agente | ❌ Una vuelta extra en cada audio para algo que se hace siempre |

## Flujo

```
webhook (type=audio, audio.id) → handle_message
  → VoiceTranscriber.transcribe(media_id):
      1. WhatsApp: GET /{media_id} → URL temporal → GET URL (con el token) → bytes ogg
      2. PyAV: ogg → wav mono 16 kHz
      3. OpenAI Chat Completions (gpt-audio-mini, input_audio wav) → texto literal
  → agente.reply(texto) → enviar "🎤 «texto»\n\n" + respuesta
  → historial: la transcripción como mensaje de la usuaria
```

## Decisiones del asistente (revisables)

- **wav mono 16 kHz** (no mp3): no necesita codificador mp3; 1 minuto ≈ 2 MB.
- **Chat Completions** para la transcripción (los modelos de audio están documentados ahí); el agente sigue en Responses.
- **Límites:** descarga máx. 16 MB (límite de WhatsApp para audio) y audio máx. 5 minutos; si se pasa → mensaje claro.
- **Si algo falla** (descarga, audio corrupto, transcripción vacía): "No he podido entender el audio. ¿Me lo escribes o lo grabas otra vez?". Nada se guarda.
- **Privacidad:** el audio no se guarda; el log solo registra la duración, nunca el contenido.
- **Configuración:** `OPENAI_AUDIO_MODEL=gpt-audio-mini` (cambiable en `.env`).

## Fuera

Responder con voz, imágenes, audios que no sean notas de voz (se tratan igual si son `ogg`/`mp3`; el resto → mensaje claro).
