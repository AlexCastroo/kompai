# Estado del proyecto (para retomar)

**Última actualización:** 2026-11-24 (noche) · último commit del Hito 4: `040df58`

## Dónde estamos

| Hito | Estado |
|------|--------|
| 1. Esqueleto del backend | ✅ Hecho |
| 2. Webhook de WhatsApp con eco | ✅ Hecho |
| 3. Respuestas con OpenAI | ✅ Hecho |
| 4. Agent loop + herramientas de tareas | 🔨 Construido y verificado con OpenAI real (`ask_ai`). ⏳ **Falta la prueba por WhatsApp y cerrar el hito** |
| 5. Historial de conversación (memoria a corto plazo) | 🔜 Siguiente |

Kompai ya **guarda, consulta y completa tareas** de verdad (en memoria: se pierden al reiniciar el servidor).
Detalle y resultados reales: [hitos/04-agent-loop.md](hitos/04-agent-loop.md).

## Próximos pasos (en orden)

1. **Prueba del Hito 4 por WhatsApp:**
   ```powershell
   uv run fastapi dev        # (re)arrancar: el código cambió mucho
   uv run python -m scripts.simulate_message 34674154366 "Mañana a las 12 tengo que ir a la cooperativa y llevar 4 garrafas de lejía"
   uv run python -m scripts.simulate_message 34674154366 "¿Qué tengo mañana?"
   ```
   En el log: `Agente vuelta=1 ... tools=['create_task']`. Las tareas viven mientras el servidor esté encendido.
2. **Cerrar el Hito 4:** documentar el resultado, actualizar el [flujo](flujos/mensaje-whatsapp.md) con el bucle del agente y repasar las preguntas de comprobación del hito.
3. **Diseñar el Hito 5:** historial de conversación ("¿y a qué hora era?"). Qué entra en el contexto, cuánto cuesta y cuándo recortar. Lectura previa: [contexto y memoria](conceptos/contexto-y-memoria.md).
4. Opcional, más adelante: Hito 6 (observar y evaluar al agente) → Fase 4 (PostgreSQL).

## Para repasar antes de seguir

- [Agent loop y herramientas](conceptos/agent-loop-y-herramientas.md): el concepto central del Hito 4.
- Código, por orden de lectura: `app/ai/tools.py` → `app/ai/agent.py` → `app/ai/prompts.py`.
- Probar el agente en conversación desde la terminal: `uv run python -m scripts.ask_ai`.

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
uv run pytest                                                         # 40 tests, sin servicios reales
uv run python -m scripts.ask_ai                                       # agente en modo conversación
uv run python -m scripts.simulate_message <tu_numero_sin_+> "Hola"    # flujo completo → móvil
```

- Inspector de ngrok: http://127.0.0.1:4040
- Si el puerto 8000 está ocupado al arrancar: puede quedar un proceso `python` huérfano; ciérralo desde el Administrador de tareas.

## Forma de trabajar acordada

Diseño → **aprobación** → tests y código → prueba real → documentación. Ver [forma-de-trabajar.md](forma-de-trabajar.md).
