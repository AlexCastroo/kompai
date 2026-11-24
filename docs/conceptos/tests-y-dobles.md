# Tests y dobles

## Qué es

Un **test** es código que comprueba automáticamente que otro código hace lo que debe.
Un **doble** (fake, mock, stub…) es un objeto que **sustituye** a una pieza real durante el test.

## Por qué lo necesitamos

- **Confianza al cambiar código:** si un cambio rompe algo, los tests lo detectan en segundos.
- **Los tests no deben llamar a servicios reales:** sería lento, costaría dinero (OpenAI), enviaría mensajes de verdad (WhatsApp) y fallaría si no hay internet.

## Cómo funciona

### TDD (Test-Driven Development)

```
1. ROJO     Escribir el test → ejecutarlo → falla (todavía no hay código)
2. VERDE    Escribir el código mínimo para que pase
3. LIMPIAR  Mejorar el código sin que los tests dejen de pasar
```

Ver el test fallar primero demuestra que el test comprueba algo de verdad.

### Los dobles que usamos

| Doble | Sustituye a | Cómo |
|-------|-------------|------|
| `FakeWhatsAppClient` | `WhatsAppClient` | Guarda en una lista lo que "enviaría" en vez de llamar a Meta |
| `httpx.MockTransport` | La red | `httpx` llama a una función nuestra en vez de salir a internet |
| `Settings(app_name="Kompai-Test")` | La configuración real | `dependency_overrides` |
| Variables de `conftest.py` | El `.env` real | Se fijan antes de importar la app |

### Estructura de un test (Preparar / Actuar / Comprobar)

```python
def test_text_message_is_echoed(client, fake_client):
    payload = text_message_payload(text="Hola Kompai")        # Preparar
    response = post_signed(client, payload)                   # Actuar
    assert fake_client.sent == [("34600...", "Eco: Hola Kompai")]  # Comprobar
```

## Dónde está en Kompai

- `tests/conftest.py`: configuración común (valores falsos).
- `tests/test_*.py`: un archivo por módulo.
- Se ejecutan con `uv run pytest`.

## Errores típicos

- Tests que pasan siempre (no comprueban nada). Por eso hay que verlos fallar primero.
- Dobles demasiado distintos del original: el test pasa, pero el código real falla. Por eso hacemos además una prueba real al final de cada hito.
