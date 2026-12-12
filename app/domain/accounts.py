"""Cuentas (Hito 11): una persona = uno o varios móviles, sus datos y su Drive.

Los datos se guardan con el NOMBRE de la cuenta ("madre"), no con el número:
así sus dos móviles comparten tareas, cuadrantes y conversación. La respuesta
va siempre al móvil que escribió.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Account:
    name: str
    phones: tuple[str, ...]
    has_drive: bool


class AccountDirectory:
    """Número de WhatsApp → cuenta. Un número que no está en ninguna no se atiende."""

    def __init__(self, accounts: list[Account], open_dev: bool = False) -> None:
        self._by_phone = {phone: a for a in accounts for phone in a.phones}
        self._names = [a.name for a in accounts]
        # Desarrollo sin cuentas: cada número es su propia cuenta (simulate_message sigue igual).
        self._open_dev = open_dev

    @classmethod
    def from_settings(cls, settings) -> "AccountDirectory":
        accounts = [
            Account(name, tuple(config.phones), config.has_drive)
            for name, config in settings.kompai_accounts.items()
        ]
        open_dev = settings.environment != "production" and not accounts
        return cls(accounts, open_dev)

    def for_phone(self, phone: str) -> Account | None:
        if self._open_dev:
            return Account(phone, (phone,), False)
        return self._by_phone.get(phone)

    def names(self) -> list[str]:
        return list(self._names)
