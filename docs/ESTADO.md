# Estado del proyecto (para retomar)

**Última actualización:** 2026-12-09 · Kompai en producción · conversación abierta: **cuadrantes de limpieza en Google Drive** (siguiente gran bloque)

## Dónde estamos

| Hito | Estado |
|------|--------|
| 1. Esqueleto del backend | ✅ Hecho |
| 2. Webhook de WhatsApp con eco | ✅ Hecho |
| 3. Respuestas con OpenAI | ✅ Hecho |
| 4. Agent loop + herramientas de tareas | ✅ Hecho |
| 5. Historial de conversación (+ `update_task`) | ✅ Hecho (verificado con OpenAI real y por WhatsApp; 74 tests) |
| 6. PostgreSQL + tareas persistentes (Fase 4, paso 1) | ✅ Hecho (94 tests; verificado con OpenAI real y Postgres en Docker) |
| 7. Historial en PostgreSQL (Fase 4, paso 2) | ✅ Hecho (110 tests; verificado con OpenAI real y Postgres) |
| — Imagen `pgvector` (preparar embeddings) | ✅ Hecho (`pgvector/pgvector:pg17-trixie`; extensión disponible, aún sin activar) |
| 8. Candado compartido en PostgreSQL (Fase 4, paso 3) | ⏸️ Aplazado al despliegue (una sola usuaria y un proceso: el candado en memoria basta) |
| 9. Tareas en el contexto (menos vueltas) | ✅ Hecho (−24 a −30 % de tokens; editar en 2 vueltas, consultar en 1) |
| 10. Despliegue en el VPS (`kompai.aceconnect.es`) | ✅ En producción (2026-12-08): `/opt/kompai`, número de prueba +1 555-184-6515, token permanente, WABA suscrita a la app |

Kompai **guarda, consulta, edita y completa tareas** (ve las pendientes sin pedirlas) y **recuerda los mensajes recientes** (máx. 10, reinicio tras 6 h sin escribir, solo texto).
Los mensajes seguidos de una misma usuaria se procesan en orden (candado por usuaria).
**Las tareas y el historial se guardan en PostgreSQL** (Docker): sobreviven a reinicios. Del historial se guarda todo (opción B); al modelo solo le llega la conversación actual.
El candado sigue en memoria (Hito 8, aplazado al despliegue).
Detalle y problemas: [hitos/07-historial-postgresql.md](hitos/07-historial-postgresql.md) · [hitos/06-postgresql-tareas.md](hitos/06-postgresql-tareas.md) · historial: [hitos/05-historial.md](hitos/05-historial.md).

## Para retomar (2026-12-09)

**Conversación abierta: el caso de uso real de la madre.** Organiza el trabajo de **varias empleadas de limpieza**: cada mes, qué edificios limpia cada una (reglas como "cada 3 días", "todos los viernes"), el precio de cada edificio y el total que cobra cada empleada. Hoy lo hace en cuadrantes.

Decisiones tomadas (2026-12-08/09):
- **Un solo agente con más herramientas**, sin orquestador (una llamada extra por mensaje, fallos con peticiones mixtas). Las tareas pesadas (p. ej. leer una foto) se meten *dentro* de una herramienta ("agente como herramienta"); se puede dividir más adelante.
- **Sin motor de cuadrantes en Python** (decisión de la usuaria): la madre da los datos, el LLM prepara las filas y **crea la hoja en la carpeta de Drive que ella diga**.
  - Ajustes propuestos (pendientes de confirmar): **totales con fórmulas de Sheets** (el modelo no suma) y **confirmar las fechas** por WhatsApp antes de crear el archivo; si el modelo falla con las fechas, se añade una herramienta pequeña de fechas (decidir midiendo).
- **Google: API directa en Python, no MCP**, permiso mínimo `drive.file` (solo ve lo que crea Kompai). OAuth con la cuenta de la madre; ⚠️ la app de Google debe pasar a "Producción" o el permiso caduca a los 7 días. Una cuenta de servicio no sirve con Gmail.
- **Embeddings, después:** catálogo de documentos en Postgres desde el primer hito de Drive; búsqueda por significado y memoria a largo plazo cuando haya volumen. Para los cuadrantes (datos estructurados) no hacen falta.

**Pregunta pendiente para la usuaria:** cómo es un cuadrante de hoy (foto o Excel con nombres cambiados): ¿un archivo por empleada y mes o pestañas?, ¿días × edificios o lista?, ¿cobro por limpieza o fijo mensual?

**Orden de hitos propuesto** (a revisar con la respuesta):
11. Lista de números autorizados · 12. Notas de voz entrantes · 13. Perfil de la madre · 14. Conectar Google + carpetas + crear hoja (+ catálogo) · 15. Cuadrante del mes en Sheets y envío por WhatsApp (enlace/PDF) · 16. Foto de un cuadrante a mano → datos (con confirmación) · 17. Embeddings · luego respuestas con voz, recordatorios (Fase 5).

## Pendientes del despliegue

1. Cron de copias diarias (`deploy/README.md`, paso 10) y añadir a la madre como destinataria de prueba.
2. Actualizaciones de seguridad y reinicio del VPS (Kompai vuelve solo: `restart: unless-stopped`).
3. Servidor por defecto de Nginx (`00-default`, rechazar accesos por IP): aplazado por la usuaria.
4. Número propio (SIM/eSIM prepago) → registrar en Meta, publicar la app; antes, la lista de números autorizados.

## Fases

1-3 ✅ · 4 🟡 (falta memoria a largo plazo) · 5 recordatorios ⏳ · 6 audios y documentos ⏳ · 7 RAG Drive ⏳ · 8 producción 🟡 (desplegado; falta monitorización, copias fuera del VPS, CI/CD).

## Para repasar antes de seguir

- Hito 6: [bases de datos y SQL](conceptos/bases-de-datos-y-sql.md) · [Docker](conceptos/docker-y-contenedores.md) · [ORM SQLAlchemy](conceptos/orm-sqlalchemy.md) · [migraciones](conceptos/migraciones-alembic.md) · [async y base de datos](conceptos/async-y-base-de-datos.md).
- Código del Hito 6, por orden: `docker-compose.yml` → `app/infrastructure/db.py` → `migrations/versions/0001_create_tasks.py` → `PostgresTaskStore` en `app/infrastructure/task_store.py` → `lifespan` en `app/main.py`.

- [Contexto y memoria](conceptos/contexto-y-memoria.md) y [concurrencia y candados](conceptos/concurrencia-y-candados.md): los conceptos del Hito 5.
- [Resumen de contexto](conceptos/resumen-de-contexto.md): la alternativa que dejamos para más adelante.
- Código, por orden de lectura: `app/infrastructure/conversation_store.py` → `app/application/user_locks.py` → `app/application/handle_message.py` → `app/ai/agent.py`.
- Medir tokens (en PowerShell/Git Bash, con `PYTHONIOENCODING=utf-8` si se redirige la salida): `uv run python -m scripts.token_lab --flujo largo` (o `--flujo editar`, `--detalle`). Informes en `logs/`.

## Cosas pendientes fuera del código

- **Token de WhatsApp temporal (24 h):** seguramente habrá caducado mañana. Si aparece `WhatsApp API error 401`: Meta → Paso 1. Probar → "Generar identificador" → `.env` → reiniciar el servidor.
- **Ventana de 24 h de WhatsApp:** si no llega nada y no hay error en el log, escribe primero algo desde el móvil al +1 555 184 6515.
- **Publicar la app de Meta** para recibir mensajes reales del móvil (política de privacidad, categoría, icono).

## Cómo arrancar el entorno de desarrollo

```powershell
# Antes de nada: Docker Desktop abierto
docker compose up -d                # PostgreSQL (los datos viven en el volumen kompai-pgdata)
uv run alembic upgrade head         # solo si hay migraciones nuevas (no hace daño repetirlo)

# Terminal 1: servidor (en C:\Proyectos\Kompai). Reiniciar tras cambios en .env o en el código
uv run fastapi dev                  # si dice "No se puede conectar con PostgreSQL": docker compose up -d

# Terminal 2: túnel (solo si Meta tiene que llegar al servidor)
ngrok http 127.0.0.1:8000 --url=congruent-rene-unfletched.ngrok-free.dev

# Terminal 3: pruebas
uv run pytest                                                         # 124 tests (algunos con Postgres; sin Docker se saltan)
uv run python -m scripts.ask_ai                                       # agente en modo conversación
uv run python -m scripts.simulate_message <tu_numero_sin_+> "Hola"    # flujo completo → móvil
```

- Ver las tareas: `docker compose exec db psql -U kompai -c "SELECT * FROM tasks;"`
- Ver el historial (sin el texto): `docker compose exec db psql -U kompai -c "SELECT user_id, role, at FROM messages ORDER BY at, id;"`
- Inspector de ngrok: http://127.0.0.1:4040
- Si el puerto 8000 está ocupado al arrancar: puede quedar un proceso `python` huérfano; ciérralo desde el Administrador de tareas.

## Forma de trabajar acordada

Diseño → **aprobación** → tests y código → prueba real → documentación. Ver [forma-de-trabajar.md](forma-de-trabajar.md).
