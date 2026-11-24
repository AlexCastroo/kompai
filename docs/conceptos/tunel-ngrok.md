# Túnel (ngrok)

## Qué es

Un servicio que da a tu PC una **URL pública de internet** y reenvía el tráfico que llega a ella hasta un puerto local.

## Por qué lo necesitamos

Kompai corre en tu PC (`127.0.0.1:8000`), una dirección que solo existe dentro de tu ordenador.
Los servidores de Meta están en internet y necesitan una URL pública con HTTPS para enviar los webhooks.

## Cómo funciona

```
Servidores de Meta
     │  POST https://congruent-rene-unfletched.ngrok-free.dev/webhook/whatsapp
     ▼
Servidores de ngrok (internet)
     │  conexión que abrió tu PC hacia fuera (por eso no hay que abrir puertos en el router)
     ▼
Programa ngrok en tu PC
     │  reenvía a 127.0.0.1:8000
     ▼
Kompai (uvicorn)
```

- **Dominio fijo:** la cuenta gratuita incluye uno. Sin él, la URL cambia en cada reinicio y habría que reconfigurar Meta cada vez.
- **Inspector:** http://127.0.0.1:4040 muestra cada petición que pasa por el túnel, con sus cabeceras, cuerpo y respuesta. Es muy útil para depurar.

## Dónde está en Kompai

No forma parte del código: es una herramienta de desarrollo. Los comandos están en el `README.md`.
En producción (Fase 8) no habrá túnel: el servidor tendrá su propio dominio y su certificado HTTPS.

## Errores típicos

- **`ERR_NGROK_8012` / 502 Bad Gateway:** ngrok no llega al servidor. Puede que el servidor no esté arrancado o que ngrok intente IPv6 (`::1`). Solución: `ngrok http 127.0.0.1:8000`.
- **Reiniciar ngrok sin dominio fijo** y olvidarse de actualizar la URL en Meta.
