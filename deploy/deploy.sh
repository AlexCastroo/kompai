#!/usr/bin/env bash
# Actualiza Kompai en el VPS: descarga el código, construye, migra y reinicia.
# Uso (desde cualquier carpeta):  /opt/kompai/deploy/deploy.sh
set -euo pipefail   # parar en el primer error, variable sin definir o fallo en una tubería

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="${KOMPAI_ENV_FILE:-$ROOT/.env}"
cd "$ROOT"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "ERROR: no existe $ENV_FILE (cópialo de .env.example y rellénalo)" >&2
  exit 1
fi
if [[ "$(stat -c %a "$ENV_FILE")" != "600" ]]; then
  echo "AVISO: $ENV_FILE tiene secretos; ciérralo con: chmod 600 $ENV_FILE" >&2
fi

compose() { docker compose -f deploy/compose.yml --env-file "$ENV_FILE" "$@"; }

echo "==> 1/5 Código: git pull"
git pull --ff-only

echo "==> 2/5 Imagen: construir"
compose build app

echo "==> 3/5 Base de datos: arrancar y aplicar migraciones"
compose up -d db
compose run --rm app alembic upgrade head

echo "==> 4/5 App: arrancar la versión nueva"
compose up -d app

echo "==> 5/5 Comprobar que responde"
for _ in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8010/health > /dev/null; then
    echo "OK: Kompai responde en http://127.0.0.1:8010/health"
    compose ps
    # Borra las imágenes viejas sin etiqueta (cada deploy deja una): el disco no se llena.
    docker image prune -f > /dev/null
    exit 0
  fi
  sleep 2
done
echo "ERROR: Kompai no responde. Mira el log con:" >&2
echo "  docker compose -f deploy/compose.yml --env-file .env logs --tail 50 app" >&2
exit 1
