"""Errores de las notas de voz (Hito 12): los usa la aplicación para responder a la usuaria."""


class InvalidAudio(Exception):
    """No se pudo leer o entender el audio."""


class AudioTooLong(Exception):
    """El audio pasa del máximo permitido."""
