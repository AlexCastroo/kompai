# Estado del proyecto (para retomar)

**Última actualización:** 2026-11-24 (noche)

## Dónde estamos

| Hito | Estado |
|------|--------|
| 1. Esqueleto del backend | ✅ Hecho |
| 2. Webhook de WhatsApp con eco | ✅ Hecho |
| 3. Respuestas con OpenAI | ✅ Funciona de punta a punta (WhatsApp ← IA). ⏳ Ajuste del system prompt pendiente |
| 4. Agent loop + function calling | 🔜 Siguiente: diseño por hacer |

Para entender el sistema completo: [flujos/mensaje-whatsapp.md](flujos/mensaje-whatsapp.md).

## Pendiente inmediato

1. **Aprobar o ajustar el cambio del system prompt**: que no diga "apuntado" cuando no guarda nada. Propuesta en [hitos/03-openai.md](hitos/03-openai.md#lección-el-system-prompt-no-es-una-garantía).
2. Opcional: ver llegar la disculpa al móvil (prueba de error de punta a punta), por ejemplo con `OPENAI_MODEL=modelo-inexistente` en `.env` + reiniciar.
3. **Diseñar el Hito 4** (agent loop + `create_task`). Idea propuesta: guardar las tareas primero **en memoria** (una lista en Python) para aprender el bucle del agente, y pasar a PostgreSQL en la Fase 4.

## Cosas pendientes fuera del código

- **Publicar la app de Meta** para recibir mensajes reales del móvil (política de privacidad, categoría, icono).
- **Token de WhatsApp temporal (24 h):** si aparece `WhatsApp API error 401`, genera otro en Meta, ponlo en `.env` y reinicia.
- **Ventana de 24 h de WhatsApp:** si la usuaria no ha escrito en 24 h, Meta no entrega texto libre (necesitaremos plantillas en la Fase 5).

## Cómo arrancar el entorno de desarrollo

```powershell
# Terminal 1: servidor (en C:\Proyectos\Kompai). Reiniciar tras cambios en .env o en el código
uv run fastapi dev

# Terminal 2: túnel (solo hace falta para que Meta llegue al servidor)
ngrok http 127.0.0.1:8000 --url=congruent-rene-unfletched.ngrok-free.dev

# Terminal 3: pruebas
uv run pytest                                                         # tests (sin servicios reales)
uv run python -m scripts.ask_ai --show-prompt "Hola"                  # solo OpenAI
uv run python -m scripts.simulate_message <tu_numero_sin_+> "Hola"    # flujo completo → móvil
```

- Inspector de ngrok: http://127.0.0.1:4040
- Si el puerto 8000 está ocupado al arrancar: puede quedar un proceso `python` huérfano; ciérralo desde el Administrador de tareas.

## Forma de trabajar acordada

Diseño → **aprobación** → tests y código → prueba real → documentación. Ver [forma-de-trabajar.md](forma-de-trabajar.md).
