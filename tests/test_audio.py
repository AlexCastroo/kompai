"""Conversión de notas de voz (ogg/Opus de WhatsApp) a wav para el modelo de audio."""

import io

import av
import pytest

from app.domain.voice import AudioTooLong, InvalidAudio
from app.infrastructure.audio import to_wav


def test_ogg_becomes_mono_16k_wav(make_ogg):
    wav, seconds = to_wav(make_ogg(2.0))

    assert wav[:4] == b"RIFF"
    assert seconds == pytest.approx(2.0, abs=0.1)
    with av.open(io.BytesIO(wav)) as container:
        stream = container.streams.audio[0]
        assert stream.rate == 16000
        assert stream.channels == 1


def test_garbage_is_invalid_audio():
    with pytest.raises(InvalidAudio):
        to_wav(b"esto no es un audio")


def test_too_long_audio_is_refused(make_ogg):
    with pytest.raises(AudioTooLong):
        to_wav(make_ogg(2.0), max_seconds=1)
