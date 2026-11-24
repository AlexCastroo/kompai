import asyncio


class UserLocks:
    """Un candado (asyncio.Lock) por usuaria: sus mensajes se procesan de uno en uno.

    Sin él, dos mensajes seguidos de la misma usuaria se procesarían a la vez:
    el 2º leería el historial antes de que el 1º lo guarde, y las respuestas
    podrían llegar desordenadas. Usuarias distintas NO se esperan entre sí.

    ⚠️ Solo funciona dentro de UN proceso de servidor (es nuestro caso).
    Con varios procesos, cada uno tendría sus propios candados; hará falta
    un candado compartido (p. ej. en PostgreSQL). Se revisará en la Fase 4.

    Ver docs/conceptos/concurrencia-y-candados.md
    """

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}

    def for_user(self, user_id: str) -> asyncio.Lock:
        """Siempre el mismo candado para la misma usuaria (se crea la primera vez)."""
        return self._locks.setdefault(user_id, asyncio.Lock())
