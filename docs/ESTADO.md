# Estado del proyecto (para retomar)

**Última actualización:** 2026-11-25 · Hito 5 cerrado y fusionado en `main`

## Dónde estamos

| Hito | Estado |
|------|--------|
| 1. Esqueleto del backend | ✅ Hecho |
| 2. Webhook de WhatsApp con eco | ✅ Hecho |
| 3. Respuestas con OpenAI | ✅ Hecho |
| 4. Agent loop + herramientas de tareas | ✅ Hecho |
| 5. Historial de conversación (+ `update_task`) | ✅ Hecho (verificado con OpenAI real y por WhatsApp; 74 tests) |
| 6. Tareas en el contexto (menos vueltas) | 💡 Propuesto |
| Fase 4. Persistencia (PostgreSQL) | 🔜 Pendiente (tareas + historial + candado entre procesos) |

Kompai **guarda, consulta, edita y completa tareas** y **recuerda los mensajes recientes** (máx. 10, reinicio tras 6 h sin escribir, solo texto).
Los mensajes seguidos de una misma usuaria se procesan en orden (candado por usuaria).
Todo en memoria: se pierde al reiniciar el servidor (se arregla en la Fase 4).
Detalle, mediciones y problemas: [hitos/05-historial.md](hitos/05-historial.md).

## Próximos pasos

1. **Responder las [preguntas de comprobación del Hito 5](hitos/05-historial.md#preguntas-de-comprobación-para-después-del-hito)** (6 preguntas).
2. **Decidir el orden:** Fase 4 (PostgreSQL: que nada se pierda al reiniciar) o Hito 6 (tareas en el contexto: editar en 2 vueltas en vez de 3, medido con `token_lab`). Recomendación: **Fase 4 primero**; el Hito 6 encaja mejor sobre la base de datos (consulta "pendientes de los próximos 7 días").
3. Ideas apuntadas: resumen de contexto (Hito 5b, solo si el log muestra `tope=sí` a menudo) · prompt caching (mover fecha/hora al final del prompt cuando pasemos de ~1.024 tokens) · índice de herramientas (a partir de ~15).

## Para repasar antes de seguir

- [Contexto y memoria](conceptos/contexto-y-memoria.md) y [concurrencia y candados](conceptos/concurrencia-y-candados.md): los conceptos del Hito 5.
- [Resumen de contexto](conceptos/resumen-de-contexto.md): la alternativa que dejamos para más adelante.
- Código, por orden de lectura: `app/infrastructure/conversation_store.py` → `app/application/user_locks.py` → `app/application/handle_message.py` → `app/ai/agent.py`.
- Medir tokens: `uv run python -m scripts.token_lab --flujo largo` (o `--flujo editar`, `--detalle`). Informes en `logs/`.

## Cosas pendientes fuera del código

- **Token de WhatsApp temporal (24 h):** seguramente habrá caducado mañana. Si aparece `WhatsApp API error 401`: Meta → Paso 1. Probar → "Generar identificador" → `.env` → reiniciar el servidor.
- **Ventana de 24 h de WhatsApp:** si no llega nada y no hay error en el log, escribe primero algo desde el móvil al +1 555 184 6515.
- **Publicar la app de Meta** para recibir mensajes reales del móvil (política de privacidad, categoría, icono).

## Cómo arrancar el entorno de desarrollo

```powershell
# Terminal 1: servidor (en C:\Proyectos\Kompai). Reiniciar tras cambios en .env o en el código
uv run fastapi dev

# Terminal 2: túnel (solo si Meta tiene que llegar al servidor)
ngrok http 127.0.0.1:8000 --url=congruent-rene-unfletched.ngrok-free.dev

# Terminal 3: pruebas
uv run pytest                                                         # 74 tests, sin servicios reales
uv run python -m scripts.ask_ai                                       # agente en modo conversación
uv run python -m scripts.simulate_message <tu_numero_sin_+> "Hola"    # flujo completo → móvil
```

- Inspector de ngrok: http://127.0.0.1:4040
- Si el puerto 8000 está ocupado al arrancar: puede quedar un proceso `python` huérfano; ciérralo desde el Administrador de tareas.

## Forma de trabajar acordada

Diseño → **aprobación** → tests y código → prueba real → documentación. Ver [forma-de-trabajar.md](forma-de-trabajar.md).
