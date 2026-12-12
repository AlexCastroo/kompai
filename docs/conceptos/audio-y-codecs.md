# Audio: contenedores, códecs y muestreo

## Qué es

Un archivo de audio tiene dos capas:

- **Contenedor:** la "caja". Ordena los datos y guarda información como la duración. Ejemplos: `ogg`, `mp4`, `wav`.
- **Códec:** cómo se **comprime** el sonido que va dentro. Ejemplos: `Opus`, `MP3`, `AAC`, `PCM` (sin comprimir).

Las notas de voz de WhatsApp son **`ogg` con `Opus` dentro**. Opus está pensado para la voz y comprime mucho: un minuto ocupa unos 100–200 KB.

## Muestreo: frecuencia y canales

El sonido digital es una lista de números: cada uno mide la presión del aire en un instante.

- **Frecuencia de muestreo:** cuántos números por segundo. 48 kHz = 48.000 por segundo (calidad de música); **16 kHz basta para la voz** y es lo que usan los sistemas de reconocimiento.
- **Canales:** mono (1) o estéreo (2). Para voz, **mono**.
- **Tamaño de cada muestra:** 16 bits (`s16`) es lo normal.

Cuánto ocupa un wav sin comprimir: `16.000 muestras/s × 2 bytes × 1 canal = 32 KB/s` → **≈ 2 MB por minuto**.

## Por qué lo necesitamos (Hito 12)

Los modelos de audio de OpenAI (`gpt-audio-mini`) solo aceptan `mp3` o `wav`. WhatsApp manda `ogg/Opus`. Hay que **convertir**:

```
ogg/Opus 48 kHz  ──decodificar──►  muestras  ──remuestrear──►  16 kHz mono  ──►  wav (PCM)
```

Elegimos wav y no mp3 porque wav es PCM sin comprimir: no hace falta un codificador de mp3, solo escribir los números.

## Herramientas: ffmpeg y PyAV

- **ffmpeg** es el programa estándar para leer y convertir casi cualquier formato de audio y vídeo.
- **PyAV** (`av`) es su versión para Python. Su rueda (wheel) **trae ffmpeg dentro**, así que no hay que instalar nada en el sistema ni en la imagen Docker.

```python
with av.open(io.BytesIO(data)) as source:                       # abrir el ogg desde memoria
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16_000)
    for frame in source.decode(source.streams.audio[0]):         # trozos de sonido
        for f in resampler.resample(frame):                      # a 16 kHz mono
            ...                                                  # se escriben en el wav
```

Se procesa **frame a frame** (trozos de unos milisegundos): así se puede cortar en cuanto el audio pasa de 5 minutos, sin cargarlo entero.

En Kompai: [`app/infrastructure/audio.py`](../../app/infrastructure/audio.py).
