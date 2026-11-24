# Estado del proyecto (para retomar)

**Última actualización:** 2026-11-25 · Hito 5 construido en la rama `hito-5-historial` (sin fusionar en `main`)

## Dónde estamos

| Hito | Estado |
|------|--------|
| 1. Esqueleto del backend | ✅ Hecho |
| 2. Webhook de WhatsApp con eco | ✅ Hecho |
| 3. Respuestas con OpenAI | ✅ Hecho |
| 4. Agent loop + herramientas de tareas | ✅ Hecho (verificado con `ask_ai` y por WhatsApp) |
| 5. Historial de conversación (memoria a corto plazo) | 🔨 Código hecho y revisado (Tareas 1-4 del [plan](superpowers/plans/2026-11-25-hito-5-historial.md), 61 tests en verde). ⏳ **Falta: prueba real y cierre** |
| Fase 4. Persistencia (PostgreSQL) | 🔜 Siguiente tras el Hito 5 (tareas + historial + candado entre procesos) |

⚠️ **Se trabaja en la rama `hito-5-historial`.** Comprobar con `git branch` antes de arrancar el servidor.

Kompai ya **guarda tareas** y ahora **recuerda los mensajes recientes**: máx. 10, reinicio tras 6 h sin escribir, solo texto, y un candado por usuaria para los mensajes seguidos.
Todo en memoria: se pierde al reiniciar el servidor (se arregla en la Fase 4).
Diseño y decisiones: [hitos/05-historial.md](hitos/05-historial.md).

## Próximos pasos (en orden)

1. ✅ **Revisión de código** hecha (25/11): 0 problemas graves. Arreglados 2 (configuración con 0 o negativos; hueco de 6 h con el cambio de hora). Pendientes, para el cierre:
   - Corregir en el diseño el log (`descartados=` ya no existe) y el nombre `conversations`.
   - En la ficha de candados, aclarar "en el orden en que llegan al servidor".
   - Decidir: si falla el envío por WhatsApp, el historial guarda una respuesta que no llegó.
2. **Prueba real (Tarea 5 del plan)**, en la rama `hito-5-historial`:
   ```powershell
   uv run python -m scripts.ask_ai      # modo conversación
   #  "Mañana a las 12 voy a la cooperativa"  →  "¿y a qué hora era?"
   #     esperado en el log: Historial mensajes=2 tope=no (y, a ser posible, tools=-)
   #  "Apúntame ir al médico"  →  Kompai pregunta cuándo  →  "el jueves a las 10"
   ```
   Después por WhatsApp (`uv run fastapi dev` + `simulate_message`), y dos `simulate_message` casi a la vez (dos terminales): el 2º debe empezar cuando termine el 1º.
   Anotar `tokens_in` con historial (antes ~540 sin historial).
3. **Cerrar el Hito 5:** diario del hito con los resultados reales, flujo del mensaje (candado + historial), README/ESTADO, preguntas de comprobación, y **fusionar la rama en `main`**.
4. **Fase 4: PostgreSQL** para tareas e historial (decidido el 25/11: antes que el Hito 6).
5. Ideas apuntadas: resumen de contexto (Hito 5b, solo si el log muestra `tope=sí` a menudo) · índice de herramientas (a partir de ~15) · mover la fecha/hora al final del prompt (prompt caching).

## Para repasar antes de seguir

- [Contexto y memoria](conceptos/contexto-y-memoria.md) y [concurrencia y candados](conceptos/concurrencia-y-candados.md): los conceptos del Hito 5.
- [Resumen de contexto](conceptos/resumen-de-contexto.md): la alternativa que dejamos para más adelante.
- Código, por orden de lectura: `app/infrastructure/conversation_store.py` → `app/application/user_locks.py` → `app/application/handle_message.py` → `app/ai/agent.py`.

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
