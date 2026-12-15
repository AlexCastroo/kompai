# Transcripción con gpt-transcribe y nombres de la cuenta — Diseño

**Estado:** APROBADO por la usuaria (2026-12-15) · Rama: `refactor/agent-transcription`

## Intención

Las notas de voz de la madre se transcriben mal en los **nombres propios**: dice «Sierri» y sale «cierre». El transcriptor no sabe cómo se llaman sus empleadas ni sus edificios, así que escribe la palabra común más parecida; después el agente no encuentra a nadie con ese nombre o guarda mal.

Hoy (`app/ai/voice.py`) transcribe `gpt-audio-mini`, un modelo de **chat** con audio, guiado por instrucciones («transcribe literal, no respondas»). OpenAI recomienda ahora **`gpt-transcribe`**, un modelo de transcripción que acepta contexto: `prompt`, `keywords` (términos literales que se esperan oír) y `languages`. Los transcriptores anteriores (`gpt-4o-transcribe`, `gpt-4o-mini-transcribe`, `whisper-1`) se apagan el 26/02/2027.

## Objetivos / no objetivos / anti-objetivos

- **Objetivos:**
  - Los nombres de empleadas y edificios de la cuenta se transcriben bien.
  - Si aun así llega un nombre que no existe, el agente recibe los parecidos («¿Sierri?») en vez de solo un error.
- **No objetivos:**
  - Sinónimos de intención («horas extra» = «trabajo puntual»): va con el diseño de trabajos extra unificados.
  - Evals: siguiente paso, aparte.
  - Confirmación antes de guardar lo que llega por audio.
- **Anti-objetivos:**
  - Que un fallo al leer los nombres deje a la madre sin transcripción.
  - Que una petición se rechace entera por un nombre con caracteres prohibidos.
  - Registrar en el log la transcripción o los nombres.

## Enfoques

| Enfoque | Qué es | Veredicto |
|---|---|---|
| **A + C** | `gpt-transcribe` con los nombres de la cuenta como `keywords` (A) + nombres parecidos en el error de «no existe» (C) | **Elegido** (usuaria): A ataca la causa, C cubre lo que A no acierte |
| B | Seguir con `gpt-audio-mini` y meter los nombres en sus instrucciones | Descartado: modelo de chat haciendo de transcriptor |
| Solo C | Corregir después, sin tocar el transcriptor | Descartado como única medida: no evita el error |

## Diseño

### A. Transcriptor

- `config.py`: `openai_audio_model = "gpt-transcribe"` (ya cambiado por la usuaria).
- `voice.py`: `VoiceNotes.transcribe(media_id, account)` llama a **`client.audio.transcriptions.create`** en vez de `chat.completions.create`:
  - `file=("nota.wav", wav)`: se mantiene `to_wav`, que mide la duración y corta los audios de más de 5 minutos.
  - `prompt` (decisión de la usuaria): «Cuadrantes de limpieza de empleadas con sus edificios, importes, limpiezas, trabajos puntuales y horas extra». No es una orden: es contexto del tema (contextual biasing); los nombres van en `keywords`.
  - `extra_body={"languages": ["es"], "keywords": [...]}`.
  - Desaparecen `TRANSCRIBE_INSTRUCTIONS` y `TRANSCRIBE_ORDER`, y con ellos `modalities` y el wav en base64.
- **Nombres:** método nuevo `PostgresCleaningStore.names(user_id) -> list[str]` con las empleadas y los edificios de la cuenta. `VoiceNotes` lo recibe a través de un `Protocol` pequeño (`NameSource`) para que los tests usen un doble.
- **Limpieza de keywords:** se descartan los nombres con `<`, `>`, `\r` o `\n` (la API rechazaría toda la petición), se quitan duplicados y se pone un tope. *Mi decisión:* 100 nombres, sobra para una cuenta.
- **Si falla la lectura de nombres:** se transcribe sin `keywords` y se registra un aviso sin contenido. *Mi decisión:* mejor una transcripción peor que ninguna.
- **Cableado:** `get_listener` pasa el almacén de cuadrantes; `handle_message` llama a `listener.transcribe(media_id, message.account)` (se actualiza el `Protocol` `Listener`).

### C. Nombres parecidos

- Donde hoy se lanza «No existen: empleada «cierre»…» (`_check_names_exist` y `add_extra_work` en `cleaning_store.py`), se añaden los parecidos de entre los nombres ya guardados del mismo tipo: «No existe la empleada «cierre» (¿quizá Sierri?). Pregunta si hay que darla de alta o si se refería a otra.»
- Se compara con `difflib.get_close_matches` sobre `name_key` (sin tildes ni mayúsculas). *Mi decisión:* corte por defecto (0,6) y como mucho 3 parecidos. «cierre» frente a «sierri» da ~0,67.
- El modelo **no** sustituye el nombre solo: el prompt ya le pide preguntar, y ahora tiene con qué.

### Tests

- `tests/test_voice.py`: el doble imita `audio.transcriptions.create`. Casos: modelo, wav, `languages`, `keywords` con los nombres, nombres prohibidos filtrados, sin `keywords` si falla la lectura, transcripción vacía → `InvalidAudio`, nada del contenido en el log.
- `tests/test_handle_message.py`: el listener recibe la cuenta.
- `tests/test_cleaning_store.py`: `names()` por cuenta; el mensaje de «no existe» incluye el parecido y no incluye nombres de otra cuenta.

### Documentación

Actualizar `docs/hitos/12-notas-de-voz.md` (o un hito nuevo) y `docs/ESTADO.md`. Antes de fusionar, prueba real con `scripts/transcribe_audio.py`.

## Lo que queda al implementador

- La frase exacta del mensaje de parecidos.
- Si `scripts/transcribe_audio.py` necesita adaptarse a la nueva firma.
