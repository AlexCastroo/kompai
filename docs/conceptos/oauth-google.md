# OAuth con Google

## Qué es

**OAuth 2.0** es la forma estándar de que una persona dé a una aplicación permiso sobre **parte** de su cuenta (por ejemplo, su Drive) **sin darle su contraseña**. La persona puede quitarlo cuando quiera desde su cuenta de Google.

## Las piezas

| Pieza | Qué es | En Kompai |
|---|---|---|
| **Proyecto de Google Cloud** | El "registro" de la app: qué APIs usa, su cuota, su pantalla de consentimiento | "Kompai" |
| **Cliente OAuth** (id + secreto) | El carné de la app. El permiso se da *a este cliente* | Tipo "Aplicación de escritorio", marcado como **agente de IA** |
| **Permiso (scope)** | Qué puede hacer | `drive.file`: solo los archivos que crea Kompai |
| **Pantalla de consentimiento** | "Kompai quiere ver y gestionar los archivos que cree" → Permitir | Externa y **publicada** |
| **Código de autorización** | Lo que Google devuelve tras "Permitir"; se canjea una vez | Lo recoge `drive_login.py` en `127.0.0.1` |
| **Refresh token** | Permiso de larga duración; no caduca mientras no se revoque | `GOOGLE_REFRESH_TOKEN` (secreto) |
| **Access token** | Lo que se manda en cada petición; dura 1 hora | Lo renueva `GoogleTokens` solo |

## El flujo (una vez)

```
drive_login.py ──► navegador: accounts.google.com/...?scope=drive.file&access_type=offline&code_challenge=...
persona: "Permitir"
Google ──► http://127.0.0.1:<puerto>/?code=XYZ&state=...
drive_login.py ──► POST oauth2.googleapis.com/token (code + code_verifier) ──► refresh token
```

Después, Kompai solo usa el refresh token: `POST /token` con `grant_type=refresh_token` → access token de 1 hora.

## Detalles que importan

- **`access_type=offline`**: sin esto no hay refresh token (habría que dar permiso cada hora).
- **`state`**: un valor aleatorio que vuelve en la respuesta; comprueba que la respuesta es de *esta* petición.
- **PKCE** (`code_challenge`/`code_verifier`): aunque alguien viera el código, sin el secreto del script no podría canjearlo.
- **App "en pruebas" vs "publicada"**: en pruebas solo entran los testers añadidos (si no, `Error 403: access_denied`) y el refresh token **caduca a los 7 días**. Publicada no; con un permiso no sensible como `drive.file`, Google no exige verificación (sale el aviso "Google no ha verificado esta aplicación" → Configuración avanzada → Ir a Kompai).
- **"AI-powered agent"**: desde noviembre de 2026, los servidores MCP de Google solo aceptan clientes marcados como agente.
- **Permiso revocado** (`invalid_grant`): Kompai responde "He perdido el acceso a Drive; hay que volver a dar permiso" → repetir `drive_login.py`.

## Por qué hace falta todo esto aunque "solo" sea MCP

MCP estandariza **cómo se habla** con el servidor; **quién puede entrar** lo sigue controlando Google con OAuth. Claude o ChatGPT no lo piden porque sus empresas ya tienen su proyecto registrado; Kompai necesita el suyo.

En Kompai: [`scripts/drive_login.py`](../../scripts/drive_login.py) · [`app/infrastructure/google_tokens.py`](../../app/infrastructure/google_tokens.py).
