# Kompai

Asistente personal de IA que funciona a través de WhatsApp: tareas, recordatorios, memoria y documentos.

## Requisitos

- Python 3.13
- [uv](https://docs.astral.sh/uv/)

## Puesta en marcha

```bash
uv sync                    # crea .venv e instala dependencias
cp .env.example .env       # configura variables locales
uv run fastapi dev         # servidor con recarga en http://127.0.0.1:8000
```

Comprobar: `curl http://127.0.0.1:8000/health` → `{"status":"ok","app":"Kompai"}`

Documentación interactiva: http://127.0.0.1:8000/docs

## Tests

```bash
uv run pytest
```

## Estructura

```
app/
  main.py        # crea la app FastAPI y registra routers
  config.py      # configuración validada con pydantic-settings
  api/           # endpoints y webhooks
tests/           # pytest
docs/decisions/  # decisiones de arquitectura (ADR)
```

Las capas `application/`, `domain/`, `infrastructure/`, `ai/` y `workers/` se crearán cuando se necesiten.
