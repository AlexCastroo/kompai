# Hito 1: Esqueleto del backend

**Estado:** ✅ Hecho · commit `c7e25ce`

## Problema

Partíamos de una carpeta vacía. Necesitábamos una base que arranque, lea su configuración y se pueda probar automáticamente.

## Conceptos introducidos

- [Configuración y secretos](../conceptos/configuracion-y-secretos.md)
- [Inyección de dependencias](../conceptos/inyeccion-de-dependencias.md)
- [Tests y dobles](../conceptos/tests-y-dobles.md)

## Decisiones

| Decisión | Alternativa descartada | Motivo |
|----------|------------------------|--------|
| **uv** para gestionar el proyecto | pip + venv | Lockfile reproducible, rápido, una sola herramienta. Detalle en [ADR 0001](../decisions/0001-stack-inicial.md) |
| Proyecto sin *build* (no instalable) | Paquete en `src/` | Kompai es una aplicación, no una librería |
| Dependencias: `fastapi[standard]`, `pydantic-settings`, `pytest` | — | Lo mínimo para arrancar y probar |

## Qué se construyó

| Archivo | Qué hace |
|---------|----------|
| `app/main.py` | Crea la aplicación FastAPI y registra los routers |
| `app/config.py` | Clase `Settings`: lee y valida la configuración del entorno |
| `app/api/health.py` | `GET /health` → `{"status": "ok", "app": "Kompai"}` |
| `tests/test_health.py` | Comprueba el endpoint y que usa la configuración |

`/health` sirve para saber si el servidor está vivo. Lo usarán Docker y la monitorización (Fase 8).

## Problemas encontrados

- `uv init` creó un "hola mundo" en `src/kompai/` que no encajaba con el diseño acordado. Se eliminó.

## Verificación

- `uv run pytest` → 2 tests en verde.
- Servidor real arrancado; `curl /health` respondió correctamente.

## Preguntas de comprobación

1. Si mañana quieres que la app se llame "Kompai Beta" en tu PC, ¿qué archivo cambias? ¿Hace falta reiniciar?
2. ¿Qué pasa si en `.env` escribes `ENVIRONMENT=produccion`? ¿Por qué es bueno que pase eso?
3. ¿Por qué el endpoint recibe `settings` con `Depends(get_settings)` en vez de importarlo directamente?
