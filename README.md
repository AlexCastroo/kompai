# Kompai

Asistente personal de IA que funciona a través de WhatsApp: tareas, recordatorios, memoria y documentos.

## Requisitos

- Python 3.13
- [uv](https://docs.astral.sh/uv/)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (PostgreSQL)

## Puesta en marcha

```bash
uv sync                    # crea .venv e instala dependencias
cp .env.example .env       # configura variables locales (incluida la contraseña de Postgres)
docker compose up -d       # arranca PostgreSQL (Docker Desktop abierto)
uv run alembic upgrade head  # crea/actualiza las tablas
uv run fastapi dev         # servidor con recarga en http://127.0.0.1:8000
```

Comprobar: `curl http://127.0.0.1:8000/health` → `{"status":"ok","app":"Kompai"}`

Documentación interactiva: http://127.0.0.1:8000/docs

## Tests

```bash
uv run pytest
```

Los tests de PostgreSQL usan la base `kompai_test` (`TEST_DATABASE_URL`). Si Postgres no está en marcha, se saltan con un aviso.

## Desarrollo con WhatsApp

Meta necesita una URL pública para enviar los webhooks. Usamos ngrok con un dominio fijo:

```bash
uv run fastapi dev                                   # terminal 1
ngrok http 127.0.0.1:8000 --url=<tu-dominio>.ngrok-free.dev   # terminal 2
```

- Webhook en Meta: `https://<tu-dominio>/webhook/whatsapp`, con el verify token de tu `.env`, suscrito al campo `messages`.
- Usa `127.0.0.1` y no `8000` a secas: ngrok intenta IPv6 (`::1`) y el servidor escucha en IPv4.
- Después de cambiar `.env` hay que reiniciar el servidor (la recarga solo vigila los `.py`).
- El token temporal de Meta caduca a las 24 h.
- Mientras la app de Meta no está publicada, Meta **no entrega** mensajes reales al webhook.

Para simular un mensaje entrante firmado (prueba el flujo completo, incluida la respuesta real):

```bash
uv run python -m scripts.simulate_message <tu_numero_sin_+> "Hola"
```

Inspector de peticiones de ngrok: http://127.0.0.1:4040

## Estructura

```
app/
  main.py          # crea la app FastAPI, registra routers y el cliente HTTP compartido
  config.py        # configuración validada con pydantic-settings
  api/             # endpoints y webhooks (entrada HTTP)
  application/     # casos de uso: qué hacer con cada mensaje
  infrastructure/  # integraciones externas (WhatsApp Graph API)
scripts/           # utilidades de desarrollo
tests/             # pytest
docs/decisions/    # decisiones de arquitectura (ADR)
```

Las capas `domain/`, `ai/` y `workers/` se crearán cuando se necesiten.
