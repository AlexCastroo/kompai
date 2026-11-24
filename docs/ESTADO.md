# Estado del proyecto (para retomar)

**Última actualización:** 2026-11-24

## Dónde estamos

| Hito | Estado |
|------|--------|
| 1. Esqueleto del backend | ✅ Hecho |
| 2. Webhook de WhatsApp con eco | ✅ Hecho (envío real verificado con `simulate_message`) |
| 3. Respuestas con OpenAI | 📝 Diseño **casi aprobado**: no se ha escrito código todavía |

Lectura recomendada para retomar: [docs/README.md](README.md) → [hitos/03-openai.md](hitos/03-openai.md).

## Decisiones del Hito 3

| Pregunta | Respuesta |
|----------|-----------|
| SDK oficial `openai` | ✅ Aprobado (ya instalado: `openai` en `pyproject.toml`) |
| Responses API | ✅ Aprobado |
| Zona horaria | ✅ `Europe/Madrid` |
| Personalidad (system prompt) | ❓ **Pendiente**: ¿vale el borrador de `hitos/03-openai.md` o se cambia algo (nombre de la usuaria, tono)? |
| API key | ❓ **Pendiente**: OpenAI no tiene claves de prueba gratuitas (saldo mínimo de 5 $). Opciones: cargar 5 $ (recomendado) o investigar Groq (free tier) |

Nota: **la key no hace falta para programar.** Todos los tests usan un `FakeResponder`; solo se necesita para la prueba real final.

## Próximos pasos (en orden)

1. Responder las dos preguntas pendientes (personalidad y key).
2. Marcar el diseño del Hito 3 como aprobado.
3. Implementar con TDD: `app/ai/responder.py`, modificar `handle_message`, la configuración y los tests (lista completa en el doc del hito).
4. Con la key en `.env` (`OPENAI_API_KEY=...`): comprobar los modelos disponibles y elegir uno pequeño.
5. Prueba real: `uv run python -m scripts.simulate_message <tu_numero> "Hola, ¿qué puedes hacer?"`.
6. Cerrar el hito: actualizar el documento, completar las preguntas de comprobación y hacer commit.

## Cosas pendientes fuera del código

- **Publicar la app de Meta** para recibir mensajes reales desde el móvil. Requiere URL de política de privacidad, categoría e icono (Configuración de la app → Básica). No bloquea el Hito 3.
- **Token de WhatsApp temporal:** caduca a las 24 h. Si `simulate_message` responde 200 pero no llega nada al móvil y el log muestra `WhatsApp API error 401`, genera otro en Meta (Paso 1. Probar → "Generar identificador"), ponlo en `.env` y reinicia el servidor. Más adelante: token permanente con un *System User*.
- Opcional: cambiar en `.env` `WHATSAPP_API_VERSION=v23.0` por `v25.0`, o borrar la línea.

## Cómo arrancar el entorno de desarrollo

```powershell
# Terminal 1: servidor (en C:\Proyectos\Kompai)
uv run fastapi dev

# Terminal 2: túnel con el dominio fijo
ngrok http 127.0.0.1:8000 --url=congruent-rene-unfletched.ngrok-free.dev

# Terminal 3: probar
uv run pytest
uv run python -m scripts.simulate_message <tu_numero_sin_+> "Hola"
```

- Inspector de ngrok: http://127.0.0.1:4040
- Si el puerto 8000 está ocupado al arrancar, puede quedar un proceso `python` huérfano de la sesión anterior: ciérralo desde el Administrador de tareas.
- Recuerda: después de cambiar `.env`, hay que reiniciar el servidor.

## Forma de trabajar acordada

Diseño → **aprobación** → tests y código → prueba real → documentación. Ver [forma-de-trabajar.md](forma-de-trabajar.md).
