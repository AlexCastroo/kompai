# ADR 0001: Stack y estructura inicial

- Fecha: 2026-11-24
- Estado: aceptada

## Contexto

Kompai arranca desde cero. Objetivos: llegar pronto a un MVP (WhatsApp → OpenAI → respuesta) y entender cada pieza.

## Decisiones

1. **uv** como gestor de proyecto y dependencias.
   Ofrece un lockfile reproducible (`uv.lock`), es rápido y gestiona venv y versión de Python con una sola herramienta. Usa el estándar `pyproject.toml`, así que no nos ata a nada.
2. **Monolito modular** con un paquete `app/` y capas (api, application, domain, infrastructure, ai, workers).
   Las capas solo se crean cuando hay código real que poner en ellas, para evitar carpetas vacías y abstracciones prematuras.
3. **Proyecto sin build** (no es un paquete instalable).
   Es una aplicación, no una librería. Pytest encuentra `app` con `pythonpath = ["."]`.
4. **Configuración con pydantic-settings**.
   Valida y tipa las variables de entorno al arrancar, y `get_settings()` se inyecta como dependencia de FastAPI para poder sustituirla en los tests.
5. **Sin LangChain**.
   El agent loop se implementará sobre function calling de OpenAI para entender su funcionamiento.

## Consecuencias

- Los secretos viven en `.env`, que está excluido de git. `.env.example` documenta qué variables existen.
- Añadir una dependencia requiere una justificación explícita.
