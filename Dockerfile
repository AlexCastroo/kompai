# Imagen de Kompai para producción (Hito 10).
# Construir: docker compose -f deploy/compose.yml --env-file .env build
FROM python:3.13-slim-trixie

# uv copiado de su imagen oficial, con versión fija (la misma que en desarrollo).
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv

# PYTHONUNBUFFERED: los logs salen al momento (si no, Docker los ve con retraso).
# UV_COMPILE_BYTECODE: precompila .pyc al construir → arranque más rápido.
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# 1. Solo las dependencias: esta capa se reutiliza mientras uv.lock no cambie
#    (reconstruir tras cambiar código tarda segundos, no minutos).
#    --frozen: exactamente las versiones de uv.lock · --no-dev: sin pytest.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Chromium para convertir el cuadrante HTML → PDF (Hito 16). Con sus librerías del
# sistema (--with-deps) y en una ruta común, para que lo use el usuario sin privilegios.
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
# libatomic1: la necesita el Node que trae Playwright (no viene en la imagen slim).
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1     && uv run --no-sync playwright install --with-deps chromium     && rm -rf /var/lib/apt/lists/*

# 2. El código.
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./
COPY scripts ./scripts
COPY templates ./templates

# Usuario sin privilegios: si alguien encontrara un fallo en la app, no sería root.
RUN useradd --create-home --uid 10001 kompai
USER kompai

EXPOSE 8000

# Docker comprueba cada 30 s que la app responde (docker ps muestra "healthy").
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]

# --workers 1: el candado por usuaria vive en memoria (Hito 8 aplazado).
#              Con varios procesos, dos mensajes seguidos podrían procesarse a la vez.
# --no-access-log: la app ya registra lo importante; así no se apunta cada petición
#              (la verificación del webhook lleva el verify_token en la URL).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
