# Hito 10: Despliegue en el VPS (Kompai en el móvil, 24 h)

**Estado:** ✅ En producción (2026-12-08) · `https://kompai.aceconnect.es` · desplegado por la usuaria con `deploy/README.md`

## Objetivo

Kompai funcionando siempre en `https://kompai.aceconnect.es`, sin depender del PC, ngrok ni de renovar el token cada día. Una sola usuaria, un solo proceso.

## Lo que hay en el VPS (visto el 2026-12-07)

- Ubuntu 24.04 · 1 CPU · 3,8 GB de RAM (2,8 GB libres) · 39 GB de disco libres. Sobra para Kompai (~300-400 MB con Postgres).
- Docker 29 + Compose 2.40 · git 2.43.
- **Nginx 1.24 ya ocupa los puertos 80/443** y sirve otras webs (`areasoccer`, `fitcookie`, `smartlogistic`). Certbot instalado.
- Puertos usados: 80, 443, 3000 (`smartlogistic`). Libres: 5432, 8000, 8010.
- DNS: `kompai.aceconnect.es` → registro A a la IP del VPS (creado por la usuaria).
- Código en GitHub, repositorio privado `kompai` (creado por la usuaria).

## Enfoques considerados

| Enfoque | Por qué sí / no |
|---|---|
| **A. Docker Compose (Kompai + Postgres) detrás del Nginx existente** ✅ | Reutiliza Nginx y Certbot del VPS; no toca las otras webs; mismo Postgres + pgvector que en desarrollo |
| B. Caddy en Docker con HTTPS propio | Necesita los puertos 80/443, que ya usa Nginx: chocaría con las otras webs |
| C. Kompai sin Docker (uv + systemd) | Posible, pero instala Python 3.13 en el sistema y separa la app de su base; Docker ya está y aísla mejor |

## Diseño

```
Meta ──HTTPS──► Nginx (VPS) ─────────► 127.0.0.1:8010 ──► contenedor "app" (uvicorn, 1 proceso)
                kompai.aceconnect.es                              │ red interna de Docker
                certificado Let's Encrypt (certbot)               ▼
                                                        contenedor "db" (Postgres 17 + pgvector)
                                                        sin puerto publicado: inaccesible desde fuera
```

### Decisiones

1. **Imagen de Kompai (`Dockerfile`)**: Python 3.13 slim + uv; dependencias desde `uv.lock` (las mismas versiones exactas que en desarrollo); se ejecuta con un **usuario sin privilegios**, no como root.
2. **Un solo proceso** (`uvicorn --workers 1`): el candado por usuaria está en memoria (Hito 8 aplazado). Varios procesos lo romperían.
3. **Compose de producción aparte** (`deploy/compose.yml`): el `docker-compose.yml` de la raíz sigue siendo el de desarrollo.
   - `app` publica solo en `127.0.0.1:8010` (solo Nginx llega).
   - `db` sin `ports:` (solo `app` llega, por la red interna). Volumen propio con los datos.
   - `restart: unless-stopped` en los dos: si el VPS se reinicia, Kompai vuelve solo.
   - Logs de Docker con rotación (máx. 3 × 10 MB) para no llenar el disco.
4. **Migraciones**: el script de despliegue ejecuta `alembic upgrade head` antes de arrancar la app nueva (la app ya se niega a arrancar si faltan, Hito 6).
5. **Secretos**: `.env` en el VPS (`chmod 600`), nunca en git. `DATABASE_URL` apunta a `db`, no a `localhost`. `ENVIRONMENT=production`.
6. **Producción sin `/docs`**: FastAPI publica por defecto la documentación de la API; en producción se desactiva (cambio pequeño en `app/main.py`, con test).
7. **Nginx**: un bloque nuevo `kompai.aceconnect.es` en `sites-available` (plantilla en `deploy/nginx-kompai.conf`) → `proxy_pass http://127.0.0.1:8010`. HTTPS con `certbot --nginx -d kompai.aceconnect.es`; la renovación automática de Certbot ya existe.
8. **Código al VPS**: el VPS clona el repositorio privado con una **deploy key** (clave SSH de solo lectura, solo para ese repo). Actualizar = `deploy/deploy.sh` (`git pull` → construir → migrar → reiniciar).
9. **Token permanente de WhatsApp**: "usuario del sistema" en Meta Business con permisos `whatsapp_business_messaging` y `whatsapp_business_management`. No caduca. Lo genera la usuaria (paso guiado).
10. **Webhook en Meta**: de la URL de ngrok a `https://kompai.aceconnect.es/webhook/whatsapp`. En desarrollo se sigue probando con `simulate_message`.
11. **Copias de seguridad**: `pg_dump` diario por `cron` (03:30) en el VPS, se guardan 14 días. Fuera del VPS: más adelante.
12. **Datos**: la base de producción empieza **vacía** (las tareas del PC son de prueba).

### Quién hace qué

- **Claude (en este repo, con tests):** `Dockerfile`, `.dockerignore`, `deploy/compose.yml`, `deploy/nginx-kompai.conf`, `deploy/deploy.sh`, `deploy/backup.sh`, `/docs` desactivado en producción, guía paso a paso `deploy/README.md`.
- **La usuaria (en el VPS y en Meta, con cada comando explicado):** subir el código a GitHub, deploy key, clonar, `.env`, Nginx + Certbot, primer despliegue, cron de copias, token permanente, webhook en Meta, prueba desde el móvil.

## Fuera de alcance

- Hito 8 (candado compartido) y varios procesos.
- CI/CD automático (GitHub Actions): el despliegue es manual con un script.
- Monitorización externa y alertas; copias fuera del VPS.
- Número propio de WhatsApp: se sigue con el número de prueba de Meta (hasta 5 destinatarios registrados).

## Riesgos

- **1 CPU compartida con otras webs**: construir la imagen tarda unos minutos; en uso normal, Kompai casi no consume (espera a OpenAI).
- **Tocar Nginx afecta a todas las webs**: siempre `sudo nginx -t` antes de `reload`; un fichero nuevo, sin editar los existentes.
- **Webhook cambiado = ngrok deja de recibir**: es lo esperado.

## Verificación prevista

1. Local: `uv run pytest` verde; la imagen se construye y arranca con `docker compose -f deploy/compose.yml` en el PC.
2. VPS: `curl https://kompai.aceconnect.es/health` → ok; `/docs` → 404; Postgres no accesible desde fuera.
3. Meta: verificación del webhook ok.
4. Móvil: "Apúntame ir al médico mañana a las 10" → respuesta; la tarea está en la base del VPS.
5. Reiniciar el VPS (o `docker compose restart`) → Kompai vuelve solo.
6. Copia de seguridad: existe el fichero del día y se puede restaurar.

## Preguntas de comprobación (para después del hito)

1. ¿Qué camino sigue un mensaje desde tu móvil hasta Kompai en el VPS?
2. ¿Por qué Postgres no tiene puerto publicado y la app solo en `127.0.0.1`?
3. ¿Por qué un solo proceso de uvicorn?
4. ¿Qué es una deploy key y por qué no usar tu clave personal de GitHub?
5. Si mañana cambias el código, ¿qué pasos lo llevan al VPS?

---

## Lo que pasó realmente (diario)

### Construido (rama `hito-10-despliegue`)

| Fichero | Qué |
|---|---|
| `app/main.py` | `api_docs_settings()`: sin `/docs`, `/redoc` ni `/openapi.json` en producción (2 tests) |
| `Dockerfile`, `.dockerignore` | Python 3.13 slim + uv 0.13.9, `uv sync --frozen --no-dev`, usuario `kompai` (uid 10001), `HEALTHCHECK`, `uvicorn --workers 1 --no-access-log` |
| `deploy/compose.yml` | Proyecto `kompai-prod`; `db` sin puertos; `app` en `127.0.0.1:8010`; solo las variables necesarias, con error claro si falta una; `DATABASE_URL` construida a partir de `POSTGRES_*`; rotación de logs |
| `deploy/deploy.sh` | `git pull` → build → migraciones → arrancar → esperar `/health` |
| `deploy/backup.sh` | `pg_dump` comprimido, `umask 077`, fichero `.part` hasta terminar, borra las de más de 14 días |
| `deploy/nginx-kompai.conf` | Solo `/webhook/whatsapp` y `/health`; el resto, 404 |
| `deploy/README.md` | Guía paso a paso para la usuaria (DNS → deploy key → `.env` → Nginx → HTTPS → Meta → token permanente → móvil → copias) |
| `.gitattributes` | `.sh`, `Dockerfile`, `.conf`, `.yml` siempre con LF (con CRLF, bash falla en Linux) |

Tests: 122 → **124**.

### Verificación en local (Docker Desktop, valores falsos, sin el `.env` real)

- La imagen se construye (~1 min) y arranca; migraciones `0001` y `0002` aplicadas con `alembic upgrade head`.
- `/health` → ok · `/docs` y `/openapi.json` → 404 · verificación del webhook: token falso → 403, bueno → devuelve el `challenge`.
- La app corre como `uid=10001(kompai)`; Postgres sin puerto publicado.
- `backup.sh` → copia de 4 KB; **restaurada** en una base nueva (`alembic_version` = `0002`).
- `nginx -t` con `nginx:1.24` (la versión del VPS) → sintaxis correcta.
- Compose sin una variable obligatoria → `required variable POSTGRES_PASSWORD is missing a value: falta POSTGRES_PASSWORD en .env`.

### Decisiones tomadas por el camino

- **Variables explícitas en vez de `env_file`**: el contenedor solo recibe lo que necesita (como en el compose de desarrollo).
- **`name: kompai-prod`**: el compose de desarrollo se llama `kompai`; con el mismo nombre, probar en el PC habría tocado el Postgres de desarrollo.
- **Nginx solo publica dos rutas**: aunque la app tuviera otra ruta por error, no sería accesible desde fuera.
- **Tu número de móvil** salía como ejemplo en los docs: cambiado por `34600000001` (sigue en el historial de git; el repo es privado).

### Revisión final (revisor independiente)

Sin críticos. Arreglados:
1. **`stop_grace_period: 90s`**: con los 10 s por defecto, un deploy o reinicio mientras Kompai contesta perdía el mensaje (Meta ya tenía su 200 y no reenvía).
2. **Guía: Docker sin `sudo`** comprobado en el paso 0, y aviso de no ejecutar los scripts con `sudo`.
3. **Restaurar una copia** sin depender del alias opcional `kc`, con `gzip -t` y una copia de seguridad antes de borrar.
4. **`default_server` de Nginx** comprobado antes de añadir el subdominio (podía cambiar qué web responde por IP o a nombres desconocidos).
5. `backup.sh` borra la copia a medias si `pg_dump` falla · `deploy.sh` limpia imágenes viejas · huella de GitHub y puerto 8010 libre en la guía.

Menores apuntados (sin arreglar):
- Se guardan ~15 copias, no 14 (`-mtime +14`).
- Las migraciones se aplican con la versión vieja aún en marcha: mantener migraciones que solo añaden.
- El access log de Nginx guarda el `verify_token` de la verificación del webhook.
- Los logs del contenedor van en UTC (la app usa bien `Europe/Madrid` para el modelo).
- Actualizar de vez en cuando la imagen base: `docker compose ... build --pull app`.

### Despliegue real (2026-12-08, la usuaria en el VPS)

- Código en `/opt/kompai` (primero acabó en `~/opt/kompai` por error; movido sin perder datos: el volumen de Docker no depende de la carpeta).
- Nginx + Certbot: HTTPS ok, `/docs` → 404, las otras webs siguen funcionando.
- Token permanente de usuario del sistema `kompai` ("Expires: Never").
- **Problema principal: los mensajes reales no llegaban.** El botón "Probar" de Meta sí llegaba (mensaje inventado `ABGGFlA5Fpa` → error 131030 al responder a un número falso, que despistó). Causa: la cuenta de WhatsApp (WABA) no estaba suscrita a la app (solo la app interna "WA DevX Webhook Events 1P App"). Arreglo: `POST /{WABA_ID}/subscribed_apps`. Añadido a la guía (paso 7).
- Se coló un comando dentro del `.env`; borrado. Lección: los comandos van en la terminal, no en `nano`.

Pendiente: cron de copias, servidor por defecto de Nginx (aplazado), actualizaciones del VPS.
