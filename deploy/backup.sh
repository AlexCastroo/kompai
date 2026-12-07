#!/usr/bin/env bash
# Copia de seguridad de la base de Kompai (pg_dump comprimido). Guarda 14 días.
# Uso manual:  /opt/kompai/deploy/backup.sh
# Con cron (todos los días a las 03:30), ver deploy/README.md.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="${KOMPAI_ENV_FILE:-$ROOT/.env}"
BACKUP_DIR="${KOMPAI_BACKUP_DIR:-$HOME/kompai-backups}"
KEEP_DAYS=14
cd "$ROOT"

umask 077   # las copias tienen datos personales: solo las lee tu usuario
mkdir -p "$BACKUP_DIR"
FILE="$BACKUP_DIR/kompai-$(date +%Y%m%d-%H%M).sql.gz"
# Si pg_dump falla, borrar la copia a medias (tiene datos personales).
trap 'rm -f "$FILE.part"' EXIT

# pg_dump se ejecuta DENTRO del contenedor de Postgres (allí están usuario y base).
# Se escribe primero en .part: si algo falla, no queda una copia a medias con nombre bueno.
docker compose -f deploy/compose.yml --env-file "$ENV_FILE" exec -T db \
  sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner' | gzip > "$FILE.part"
mv "$FILE.part" "$FILE"

# Borrar las de más de KEEP_DAYS días.
find "$BACKUP_DIR" -name 'kompai-*.sql.gz' -mtime +"$KEEP_DAYS" -delete

echo "$(date '+%F %T') copia OK: $FILE ($(du -h "$FILE" | cut -f1))"
