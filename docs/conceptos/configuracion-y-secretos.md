# Configuración y secretos

## Qué es

La **configuración** son los valores que cambian según dónde se ejecuta la app (tu PC, el servidor de producción, los tests): tokens, URLs, nombres, niveles de log.
Los **secretos** son la parte de la configuración que da acceso a algo: tokens, contraseñas, claves de API.

## Por qué lo necesitamos

- Si el token de WhatsApp estuviera escrito en el código y subiéramos el código a GitHub, cualquiera podría enviar mensajes en nuestro nombre.
- Los tests deben usar valores falsos; producción, los reales. El código es el mismo y solo cambia la configuración.

## Cómo funciona

```
 Variables de entorno del sistema   ← prioridad más alta
            ▼ (si no existe)
 Fichero .env                       ← tus valores locales (NO va a git)
            ▼ (si no existe)
 Valor por defecto en config.py     ← solo para valores no secretos
            ▼ (si no hay)
 ERROR al arrancar                  ← mejor fallar pronto que a mitad de una conversación
```

**pydantic-settings** hace este trabajo y además **valida los tipos**. Por ejemplo, `ENVIRONMENT=prodd` falla al arrancar porque solo se admiten `development`, `production` y `test`.

**`SecretStr`** envuelve los secretos: si alguien hace `print(settings)`, se ve `**********` en vez del token.
Para usar el valor real hay que pedirlo de forma explícita con `.get_secret_value()`.

## Dónde está en Kompai

| Archivo | Papel | ¿En git? |
|---------|-------|----------|
| `app/config.py` | Define qué variables existen, sus tipos y sus valores por defecto | ✅ |
| `.env.example` | Plantilla: qué variables hay que rellenar (sin valores) | ✅ |
| `.env` | Tus valores reales | ❌ (en `.gitignore`) |
| `tests/conftest.py` | Valores falsos para los tests | ✅ |

`get_settings()` está decorado con `@lru_cache`: el `.env` se lee **una sola vez** al arrancar.
Por eso, **si cambias el `.env`, hay que reiniciar el servidor**.

## Errores típicos

- Cambiar el `.env` y no reiniciar el servidor.
- Pegar un secreto en un chat, un issue o un log. Si pasa, hay que **regenerarlo** (rotarlo) en el panel del servicio.
- Confundir identificadores públicos (App ID, Phone Number ID) con secretos (App Secret, Access Token).
