# Hito 11: Cuentas, números autorizados y un Drive por persona — Diseño

**Estado:** APROBADO por la usuaria (2026-12-12)

## Intención

Kompai entra en uso real hoy. La madre debe usar Kompai **desde sus dos móviles**, con **sus** datos y **su** Google Drive, separado de la desarrolladora, que seguirá probando y mejorando con su propia cuenta. Nadie más puede usar Kompai.

## Objetivos / no objetivos / anti-objetivos

- **Objetivos:**
  - **Cuenta** = una persona: un nombre (`madre`, `alex`), uno o varios móviles y, opcionalmente, su Drive.
  - Solo responden los números de alguna cuenta (Hito 11).
  - Los dos móviles de una cuenta comparten datos **y conversación** (decisión de la usuaria).
  - Cada cuenta usa su propio Drive.
- **No objetivos:**
  - Permiso de Drive desde WhatsApp (opción B, otro hito).
  - **Ninguna app ni panel web**: las cuentas se gestionan editando el `.env` (decisión de la usuaria).
  - Entorno de pruebas separado.
- **Anti-objetivos:**
  - Un número desconocido que gasta tokens o recibe respuesta.
  - Que los datos de una cuenta lleguen a otra.
  - Perder los datos de prueba de la desarrolladora.
  - Tokens en la base de datos o en el log.

## Enfoques (permiso de Drive)

| Enfoque | Elegido |
|---|---|
| **A) La desarrolladora ejecuta `drive_login.py` en su PC y la madre da permiso con su cuenta**; el token va al `.env` de su cuenta | ✅ (usuaria) |
| B) Enlace por WhatsApp, callback web en kompai.aceconnect.es, tokens cifrados en BD | Más adelante |

## Diseño

**Configuración:** una sola variable en el `.env`. Es una sola porque Compose solo pasa al contenedor las variables que tiene listadas.

```
KOMPAI_ACCOUNTS={"alex": {"phones": ["346..."], "google_refresh_token": "...", "drive_root_folder_id": "..."},
                 "madre": {"phones": ["346...", "346..."], "google_refresh_token": "...", "drive_root_folder_id": "..."}}
```

- `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET` siguen siendo comunes (mismo proyecto de Google).
- Desaparecen `GOOGLE_REFRESH_TOKEN` y `DRIVE_ROOT_FOLDER_ID` globales.
- Reglas de validación; si se incumple alguna, la app **no arranca** y da un mensaje claro:
  - nombre de cuenta: `[a-z0-9_-]`, de 1 a 32 caracteres;
  - números solo de dígitos;
  - un número no puede estar en dos cuentas;
  - el Drive son las dos claves juntas o ninguna.
- En **producción**, `KOMPAI_ACCOUNTS` es obligatoria.
- En **desarrollo**, si está vacía, cada número es su propia cuenta y no hay Drive. Así `simulate_message` sigue funcionando sin configurar nada.

**Cada mensaje:**
1. El webhook busca la cuenta del número.
2. Si no la encuentra: no responde, no llama a OpenAI y registra solo "número no autorizado (…últimos 4 dígitos)".
3. `IncomingMessage` lleva `sender` (a quién se responde) y `account` (dueña de los datos).
4. `handle_message` usa `account` para:
   - el candado, de modo que los mensajes de los dos móviles se atiendan de uno en uno;
   - el historial;
   - las herramientas.
5. La respuesta se envía a `sender`.

**Drive por cuenta:**
- `main` crea, al arrancar, un `DriveAccess` por cuenta con Drive (cada uno con su `GoogleTokens`).
- El agente pide, para cada respuesta, el Drive y el cuadrante de esa cuenta.
- Las herramientas y reglas de Drive y del PDF solo aparecen si **esa** cuenta tiene Drive.

**Datos existentes:** hoy están guardados con el número de la desarrolladora. Un script los pasa a la cuenta `alex`:
- `scripts/rename_account.py <antiguo> <nuevo>` actualiza `user_id` en las 8 tablas, en una sola transacción;
- primero muestra cuántas filas cambiaría y pide `--yes` para aplicarlo;
- se niega si el nombre nuevo ya tiene datos.

**`drive_login.py --account madre`:**
- Abre la elección de cuenta de Google (`prompt=consent select_account`). Recomendación: hacerlo en una ventana de incógnito.
- Al terminar, imprime el fragmento JSON de esa cuenta para pegarlo en `KOMPAI_ACCOUNTS`.

**Scripts de prueba:** `ask_ai --drive --account alex` usa el Drive de esa cuenta.

## Riesgos

- `.env` con JSON: un error de sintaxis impide arrancar. Se mitiga con un mensaje claro al arrancar y con un ejemplo en `.env.example` y en `deploy/README.md`.
- Al pasar de un número a la cuenta `alex`, el historial reciente se conserva porque se renombra también la tabla `messages`.

## Lo que queda al constructor

Nombres internos, dónde vive la resolución de cuentas y el formato exacto de los mensajes de error.
