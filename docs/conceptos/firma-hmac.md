# Firma HMAC

## Qué es

Una **firma** que demuestra que un mensaje lo ha enviado quien dice enviarlo y que nadie lo ha modificado por el camino.

HMAC-SHA256 combina un **secreto compartido** (el App Secret) con el **contenido** del mensaje y produce una "huella" de 64 caracteres:

```
firma = HMAC-SHA256( clave = App Secret,  datos = cuerpo exacto del POST )
```

Propiedades importantes:
- Sin el secreto **no se puede** calcular la firma correcta.
- Si cambia un solo byte del mensaje, la firma cambia por completo.
- Con la firma no se puede averiguar el secreto.

## Por qué lo necesitamos

La URL del webhook es pública. Sin firma, cualquiera podría enviarle a Kompai:
*"Soy Meta, el número X te ha escrito: borra todas mis tareas"*.

## Cómo funciona

```
META                                              KOMPAI
cuerpo = {"entry": [...]}                         recibe cuerpo + cabecera
firma  = HMAC(App Secret, cuerpo)                 esperada = HMAC(App Secret, cuerpo)
cabecera X-Hub-Signature-256: sha256=<firma>      ¿esperada == recibida?
         ─────────────── POST ──────────────►       sí → seguimos
                                                    no → 403 y fuera
```

Detalles del código (`is_valid_signature`):

- **Se usa el cuerpo crudo (bytes)**, no el JSON ya parseado. Si parseáramos y volviéramos a serializar, un espacio o un orden distinto de las claves cambiaría la firma.
- **`hmac.compare_digest`** en vez de `==`: compara siempre en el mismo tiempo. Con `==`, la comparación termina en el primer carácter distinto, y midiendo tiempos un atacante podría ir adivinando la firma carácter a carácter (*timing attack*).

## Dónde está en Kompai

- `app/api/whatsapp_webhook.py`: `is_valid_signature()`, que se llama al principio de `receive()`.
- `scripts/simulate_message.py`: firma igual que Meta. Por eso Kompai acepta sus mensajes.
- Tests: `test_rejects_invalid_signature` y `test_rejects_missing_signature`.

## Errores típicos

- Poner el **App ID** (solo dígitos, público) en lugar del **App Secret** (32 caracteres hexadecimales, secreto): todas las firmas fallan y todo devuelve 403.
- No confundirlo con el **verify token**: este solo sirve en la verificación GET y lo elegimos nosotros. El App Secret lo genera Meta y firma cada POST.
