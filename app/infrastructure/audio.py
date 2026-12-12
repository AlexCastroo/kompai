"""Conversión de notas de voz a wav (Hito 12).

WhatsApp envía las notas de voz en ogg/Opus, pero los modelos de audio de OpenAI
solo aceptan mp3 o wav. PyAV (ffmpeg) las convierte a wav mono 16 kHz, que basta
para la voz y no necesita codificador de mp3.
"""

import io
from itertools import chain

import av

from app.domain.voice import AudioTooLong, InvalidAudio

RATE = 16_000
MAX_SECONDS = 5 * 60  # una nota de voz de más de 5 minutos no es un encargo normal


def to_wav(data: bytes, max_seconds: float = MAX_SECONDS) -> tuple[bytes, float]:
    """Convierte un audio (ogg, mp3...) en wav mono 16 kHz. Devuelve (wav, segundos)."""
    output = io.BytesIO()
    samples = 0
    try:
        with av.open(io.BytesIO(data)) as source:
            if not source.streams.audio:
                raise InvalidAudio("El archivo no tiene audio")
            resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            with av.open(output, "w", format="wav") as target:
                stream = target.add_stream("pcm_s16le", rate=RATE, layout="mono")
                # Al final, resample(None) vacía lo que el conversor tenga pendiente.
                # Frame a frame (sin cargar todo en memoria): el tope corta en cuanto se pasa.
                decoded = (f for frame in source.decode(source.streams.audio[0]) for f in resampler.resample(frame))
                for frame in chain(decoded, resampler.resample(None)):
                    samples += frame.samples
                    if samples > max_seconds * RATE:
                        raise AudioTooLong(f"El audio dura más de {max_seconds:.0f} segundos")
                    target.mux(stream.encode(frame))
                target.mux(stream.encode(None))
    except av.FFmpegError as exc:
        raise InvalidAudio("No se pudo leer el audio") from exc
    return output.getvalue(), samples / RATE
