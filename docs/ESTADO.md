# Estado del proyecto (para retomar)

**Última actualización:** 2026-12-15 · Kompai en producción · **Notas de voz con `gpt-transcribe` y los nombres de la cuenta** (rama `refactor/agent-transcription`, pendiente de probar con un audio real de la madre y desplegar) · **Horas extra y otros trabajos hechos** (tabla `extra_work`, herramienta `add_extra_work`, en el PDF con fecha y motivo) · Hito 11: cuentas · Hito 16 (PDF del cuadrante por empleada con la plantilla de la empresa, editable por el agente; verificado con el Drive real) · Hito 15: Drive por MCP · siguiente: foto del folio (Hito 17) / horas extra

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
| 11. Cuentas y números autorizados | ✅ En producción (2026-12-13): `KOMPAI_ACCOUNTS` en el `.env`; número desconocido ignorado sin IA; datos, conversación y Drive por cuenta (la madre con sus dos móviles) · [hitos/11-cuentas.md](hitos/11-cuentas.md) |
| 18. Horas extra y otros trabajos | ✅ Hecho (2026-12-13): tabla `extra_work` (migración `0006`): fecha, motivo, horas (solo horas extra) e importe dado por la usuaria; `add_extra_work`; suman al total; en el PDF con fecha y motivo · [hitos/18-horas-extra.md](hitos/18-horas-extra.md) |
| 12. Notas de voz | ✅ Hecho (2026-12-12): descarga de Meta, ogg→wav con PyAV, `gpt-audio-mini` transcribe, agente igual, respuesta con 🎤 · verificado con OpenAI real (voz sintética) · 204 tests · **2026-12-15:** `gpt-transcribe` con empleadas y edificios de la cuenta como `keywords` y parecidos en «No existen» («¿quizá Sierri?») · 363 tests · [hitos/12-notas-de-voz.md](hitos/12-notas-de-voz.md) |
| 16. PDF de los cuadrantes | ✅ Hecho (2026-12-12): plantilla HTML de la usuaria (Jinja2) → Chromium (Playwright) → Drive `Kompai/<Mes Año>/<Empleada>.pdf`; el agente edita el diseño por trozos con validación y deshacer · importes del código · +~400 tokens · [hitos/16-pdf-cuadrantes.md](hitos/16-pdf-cuadrantes.md) |
| 15. Google Drive por MCP | ✅ Hecho (2026-12-12): Kompai cliente MCP del servidor oficial (`v1self`, permiso `drive.file`), 5 herramientas, Papelera propia (`trash_file` pide aprobación humana) · verificado con el Drive real · +~440 tokens · [hitos/15-drive-mcp.md](hitos/15-drive-mcp.md) |
| 13. Base de datos de los cuadrantes | ✅ Hecho (2026-12-10): 5 tablas (migración `0003`), guardado de un mes en bloque por nombres, total mensual en SQL · [hitos/13-base-de-datos-cuadrantes.md](hitos/13-base-de-datos-cuadrantes.md) |
| 14. Herramientas de los cuadrantes | ✅ Hecho (2026-12-10): 7 herramientas, guardar sin confirmar, calendario en el prompt, nombres sin tildes, migración `0004` · verificado con OpenAI real · 187 tests · +1.200 tokens por llamada · [hitos/14-herramientas-cuadrantes.md](hitos/14-herramientas-cuadrantes.md) |

Kompai **guarda, consulta, edita y completa tareas** (ve las pendientes sin pedirlas) y **recuerda los mensajes recientes** (máx. 10, reinicio tras 6 h sin escribir, solo texto).
Los mensajes seguidos de una misma usuaria se procesan en orden (candado por usuaria).
**Las tareas y el historial se guardan en PostgreSQL** (Docker): sobreviven a reinicios. Del historial se guarda todo (opción B); al modelo solo le llega la conversación actual.
El candado sigue en memoria (Hito 8, aplazado al despliegue).
Detalle y problemas: [hitos/07-historial-postgresql.md](hitos/07-historial-postgresql.md) · [hitos/06-postgresql-tareas.md](hitos/06-postgresql-tareas.md) · historial: [hitos/05-historial.md](hitos/05-historial.md).

## Para retomar (2026-12-10)

**Caso de uso: los cuadrantes de limpieza de la madre.** Organiza cada mes el trabajo de varias empleadas: qué edificios limpia cada una, cuándo y cuánto cobra (por horas, precio cerrado por limpieza o cuota mensual; con excepciones).

Decisiones tomadas (2026-12-08/10):
- **Un solo agente con más herramientas**, sin orquestador.
- **Flujo:** la madre hace el cuadrante a mano en un folio → foto, audio o texto por WhatsApp → Kompai lo lee → **[propuesta] confirma un resumen** → guarda en Postgres → PDF vistoso en la carpeta de Drive que ella diga → los ajustes regeneran el PDF.
- **Postgres es la única fuente de verdad** (Hito 13). Sin hoja de cálculo ni Word: el PDF es solo una vista. Se descartaron archivos JSON (segundo sistema de almacenamiento) y ChatGPT a secas.
- **PDF con plantilla HTML → PDF**, código normal: sin "agente" ni "modelo personalizado".
- **Drive mediante MCP** (cambio del 2026-12-10, para practicar MCP): Kompai es el *cliente* MCP en su agent loop. ⚠️ Los servidores MCP de Drive de la comunidad suelen pedir acceso a **todo** el Drive: auditar, buscar uno con permisos mínimos o escribir el nuestro.
- **Simplicidad ante todo:** el modelo trabaja con nombres y guarda un mes en una llamada (`save_month`).
- **Guardar sin confirmar** (Hito 14, decisión de la usuaria): se corrige con `get_month` + `delete_entry`; solo se pregunta antes de altas nuevas. **Asignación = limpiezas** (sin tabla de asignaciones; cada mes se apunta entero). Sin lista de nombres en el prompt.
- **Pendiente de medir:** el coste extra de las herramientas de cuadrantes (+1.200 tokens por llamada) y si el *prompt caching* lo compensa.
- **Embeddings, después:** para texto libre (notas, documentos). Las preguntas numéricas van con SQL.

**Pendiente de la usuaria:**
1. **Folio real de la madre** (foto, nombres tapados) para validar el esquema.
2. ¿Confirmación por WhatsApp antes de guardar? (propuesta: sí)
3. ¿Para quién es el PDF? (la madre, cada empleada, imprimir)

**Orden de hitos:**
11. Números autorizados (⏸️) · 12. Notas de voz entrantes · ~~13. Base de datos de los cuadrantes~~ ✅ · ~~14. Herramientas de los cuadrantes~~ ✅ · 15. Cliente MCP + Drive · 16. PDF vistoso → Drive + WhatsApp · 17. Foto del folio → datos (con confirmación) · luego perfil de la madre, embeddings, recordatorios.

**Portfolio (en paralelo):** repo público, README para reclutadores, vídeo de demo, CI, panel web más adelante.

## Pendientes del despliegue

1. Cron de copias diarias (`deploy/README.md`, paso 10). Horas extra en el VPS: `deploy.sh` y `scripts.upgrade_template`.
2. Actualizaciones de seguridad y reinicio del VPS (Kompai vuelve solo: `restart: unless-stopped`).
3. Servidor por defecto de Nginx (`00-default`, rechazar accesos por IP): aplazado por la usuaria.
4. Número propio (SIM/eSIM prepago) → registrar en Meta, publicar la app (la lista de números autorizados ya está: Hito 11).

## Fases

1-3 ✅ · 4 🟡 (falta memoria a largo plazo) · 5 recordatorios ⏳ · 6 audios y documentos ⏳ · 7 RAG Drive ⏳ · 8 producción 🟡 (desplegado; falta monitorización, copias fuera del VPS, CI/CD).

## Para repasar antes de seguir

- Hito 6: [bases de datos y SQL](conceptos/bases-de-datos-y-sql.md) · [Docker](conceptos/docker-y-contenedores.md) · [ORM SQLAlchemy](conceptos/orm-sqlalchemy.md) · [migraciones](conceptos/migraciones-alembic.md) · [async y base de datos](conceptos/async-y-base-de-datos.md).
- Código del Hito 6, por orden: `docker-compose.yml` → `app/infrastructure/db.py` → `migrations/versions/0001_create_tasks.py` → `PostgresTaskStore` en `app/infrastructure/task_store.py` → `lifespan` en `app/main.py`.

- [Contexto y memoria](conceptos/contexto-y-memoria.md) y [concurrencia y candados](conceptos/concurrencia-y-candados.md): los conceptos del Hito 5.
- [Resumen de contexto](conceptos/resumen-de-contexto.md): la alternativa que dejamos para más adelante.
- Hito 11: [autorización y cuentas](conceptos/autorizacion-y-cuentas.md).
- Hito 16: [plantillas HTML y PDF](conceptos/plantillas-y-pdf.md).
- Hito 15: [MCP](conceptos/mcp.md) · [OAuth con Google](conceptos/oauth-google.md).
- Hito 12: [audio y códecs](conceptos/audio-y-codecs.md) · [modelos multimodales](conceptos/modelos-multimodales.md) · [archivos de WhatsApp](conceptos/archivos-de-whatsapp.md) · [`to_thread`](conceptos/tareas-segundo-plano.md).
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
uv run pytest                                                         # 187 tests (algunos con Postgres; sin Docker se saltan)
uv run python -m scripts.ask_ai                                       # agente en modo conversación
uv run python -m scripts.simulate_message <tu_numero_sin_+> "Hola"    # flujo completo → móvil
```

- Ver las tareas: `docker compose exec db psql -U kompai -c "SELECT * FROM tasks;"`
- Ver el historial (sin el texto): `docker compose exec db psql -U kompai -c "SELECT user_id, role, at FROM messages ORDER BY at, id;"`
- Inspector de ngrok: http://127.0.0.1:4040
- Si el puerto 8000 está ocupado al arrancar: puede quedar un proceso `python` huérfano; ciérralo desde el Administrador de tareas.

## Forma de trabajar acordada

Diseño → **aprobación** → tests y código → prueba real → documentación. Ver [forma-de-trabajar.md](forma-de-trabajar.md).
