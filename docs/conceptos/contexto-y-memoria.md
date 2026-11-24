# Contexto y memoria

## Qué es

- **Contexto:** todo lo que enviamos al modelo en **una** llamada. Es lo único que "sabe" en ese momento.
- **Memoria:** cualquier mecanismo que hace que información de **antes** vuelva a estar en el contexto de **ahora**.

El modelo no recuerda nada por sí mismo (ver [modelos de lenguaje](modelos-de-lenguaje.md)).
**Toda memoria es, en el fondo, nuestro código decidiendo qué meter en el contexto.**

## Cómo funciona

### Qué forma el contexto de una llamada

```
┌─────────────────────────────────────────────────────────┐
│ System prompt: quién es Kompai, reglas, fecha y hora     │  ← Hito 3 ✅
├─────────────────────────────────────────────────────────┤
│ Herramientas disponibles (descripciones)                 │  ← Hito 4 ✅
├─────────────────────────────────────────────────────────┤
│ Datos de la usuaria: nombre, preferencias…               │  ← memoria a largo plazo (Fase 4)
├─────────────────────────────────────────────────────────┤
│ Historial reciente de la conversación                    │  ← memoria a corto plazo (Hito 5 ✅)
├─────────────────────────────────────────────────────────┤
│ Mensaje actual                                           │  ← Hito 3 ✅
├─────────────────────────────────────────────────────────┤
│ Resultados de herramientas de esta vuelta                │  ← Hito 4 ✅
└─────────────────────────────────────────────────────────┘
        Todo esto cuesta tokens → hay que elegir qué entra
```

### Tipos de "memoria"

| Tipo | Qué guarda | Cómo vuelve al contexto | Ejemplo |
|------|------------|-------------------------|---------|
| **Corto plazo** (historial) | Los últimos N mensajes (Kompai: 10, reinicio tras 6 h; ver [Hito 5](../hitos/05-historial.md)) | Se reenvían en cada llamada | "¿Y a qué hora era?" |
| **Largo plazo** (hechos) | Datos sueltos importantes | Herramienta `search_memory`, o se inyectan en el prompt | "Mi hija se llama Lucía" |
| **Datos estructurados** | Tareas, recordatorios | Herramientas `get_tasks`… (consulta a la BD) | "¿Qué tengo mañana?" |
| **Documental** (RAG) | PDFs, fotos | Búsqueda por significado → trozos relevantes | "¿Qué dice el contrato del alquiler?" |

Fíjate en que **las tareas no son memoria del modelo**: son datos en nuestra base de datos.
El modelo los consulta con herramientas, igual que tú consultas una agenda.

### Por qué no "enviarlo todo siempre"

- **Coste:** se paga cada token, en cada llamada.
- **Límite:** la ventana de contexto tiene un máximo.
- **Calidad:** con demasiado ruido, el modelo se despista.

Por eso la clave de un buen asistente es **elegir bien qué entra en el contexto**.
