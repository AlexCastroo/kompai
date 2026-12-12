# Modelos multimodales

## Qué es

Un modelo **multimodal** recibe (o genera) algo más que texto: **audio, imágenes, vídeo**. Por dentro convierte cada cosa en "tokens", igual que el texto, y razona sobre todo junto.

- `gpt-5.4-mini`: texto (y también imágenes).
- `gpt-audio-mini`: entiende **audio** y puede responder con texto o con voz.

## Cómo se envía un audio o una imagen

No se manda un archivo: los bytes van **dentro del JSON**, codificados en **base64** (texto que representa bytes; ocupa ~33 % más).

```python
{"role": "user", "content": [
    {"type": "input_audio", "input_audio": {"data": "<base64 del wav>", "format": "wav"}}
]}
```

`modalities=["text"]` le dice que responda con texto, no con voz.

## Tres formas de meter audio en un agente (lo que comparamos en el Hito 12)

| Forma | Cómo | Pros | Contras |
|---|---|---|---|
| **A. Modelo de transcripción** | Un modelo dedicado pasa el audio a texto; el agente sigue igual | Barato, literal, acepta `ogg` | Un modelo que solo transcribe |
| **B1. Modelo de audio como agente** | El modelo escucha y actúa directamente | Un solo paso | No hay transcripción fiable que enseñar; agente distinto según el canal |
| **B2. Modelo de audio solo "escucha"** ✅ | `gpt-audio-mini` devuelve el texto literal; el agente de siempre actúa | El agente no cambia; texto visible | Hay que convertir a wav; algo más caro |

**Idea clave:** si un modelo actúa directamente sobre el audio (B1), lo que "dice que ha oído" es una reconstrucción suya. Si entendió "17" en vez de "7", probablemente escriba "17" **y** guarde el 17: el error no se nota. Separar **escuchar** de **actuar** permite enseñar lo transcrito (🎤 «…») antes de que importe.

## Pedirle que transcriba, no que responda

Un modelo de audio es un modelo conversacional: si oye una pregunta, tiende a contestarla. Por eso las instrucciones insisten: *"escribe de forma literal… no respondas, no resumas"*. Aun así puede fallar ("[inaudible]"); por eso la transcripción se enseña siempre a la usuaria.

## Lo que viene

La **foto del folio** (Hito 17) es lo mismo con imágenes: `{"type": "input_image", ...}`. Las mismas preguntas valen: ¿el modelo extrae y enseñamos lo extraído, o actúa directamente?

En Kompai: [`app/ai/voice.py`](../../app/ai/voice.py) · comparación completa en [hitos/12-notas-de-voz.md](../hitos/12-notas-de-voz.md).
