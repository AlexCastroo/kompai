# Archivos recibidos por WhatsApp (audios, imágenes...)

## Qué es

Cuando la usuaria manda un audio, una foto o un documento, **el webhook no trae el archivo**: solo trae un **id**.

```json
{"type": "audio", "audio": {"id": "1234567890", "mime_type": "audio/ogg; codecs=opus", "voice": true}}
```

## Cómo se descarga (dos pasos)

```
1. GET https://graph.facebook.com/v25.0/{id}         (con el token)
   ◄── {"url": "https://lookaside.fbsbx.com/...", "file_size": 12345, "mime_type": "..."}

2. GET {url}                                         (con el MISMO token)
   ◄── los bytes del archivo
```

- La URL es **temporal** (unos minutos): hay que descargar enseguida, no guardarla.
- Sin el token, la URL no funciona: el archivo no es público.
- `file_size` permite rechazar archivos enormes **antes** de descargarlos (límite de WhatsApp para audio: 16 MB).

## Por qué así

Meta no mete archivos de varios MB en cada webhook: el aviso tiene que ser pequeño y rápido. Quien quiera el archivo lo pide.

## Cuidado

- **Privacidad:** el contenido es información personal. No se guarda ni se escribe en el log; si Meta devuelve un error al descargar, tampoco se registra el cuerpo.
- **El token** viaja a la URL que da Meta. Una defensa extra (pendiente) es comprobar que esa URL es de un dominio de Meta antes de mandarlo.

## Lo que viene

El mismo camino sirve para **imágenes** (`"type": "image"`, `"image": {"id": ...}`): la foto del folio (Hito 17) reutilizará `download_media`.

En Kompai: `WhatsAppClient.download_media` en [`app/infrastructure/whatsapp_client.py`](../../app/infrastructure/whatsapp_client.py).
