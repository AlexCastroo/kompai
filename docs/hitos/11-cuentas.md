# Hito 11: Cuentas, números autorizados y un Drive por persona

**Objetivo:** que la madre use Kompai **desde sus dos móviles**, con **sus** datos y **su** Google Drive, separada de la desarrolladora (que sigue probando con su cuenta). Nadie más puede usar Kompai.

Diseño: [../superpowers/specs/2026-12-12-cuentas-y-numeros-design.md](../superpowers/specs/2026-12-12-cuentas-y-numeros-design.md) · Plan: [../superpowers/plans/2026-12-12-hito-11-cuentas.md](../superpowers/plans/2026-12-12-hito-11-cuentas.md) · Concepto: [../conceptos/autorizacion-y-cuentas.md](../conceptos/autorizacion-y-cuentas.md)

## Cómo funciona

```
WhatsApp: mensaje de 346ZZZZZZZZ
  → webhook (firma OK) → AccountDirectory.for_phone("346ZZZZZZZZ")
      ├─ None → log "número no autorizado (…ZZZZ)" y nada más (ni IA, ni audio, ni respuesta)
      └─ cuenta "madre"
  → handle_message: candado de "madre" · historial y datos de "madre" · Drive y PDF de "madre"
  → respuesta a 346ZZZZZZZZ (el móvil que escribió)
```

Configuración: una línea en el `.env` (ver `deploy/README.md`, «Cuentas y números autorizados»):

```
KOMPAI_ACCOUNTS='{"alex": {"phones": ["346..."], "google_refresh_token": "...", "drive_root_folder_id": "..."}, "madre": {"phones": ["346...", "346..."], ...}}'
```

## Decisiones

| Decisión | Por qué |
|---|---|
| **Cuenta = persona**; los datos se guardan con el **nombre** de la cuenta, no con el número | Sus dos móviles ven lo mismo |
| **Los dos móviles comparten conversación** (usuaria) | Lo que dice desde uno se recuerda en el otro; el candado por cuenta los atiende de uno en uno |
| **Permiso de Drive desde el PC** (`drive_login --account`, opción A, usuaria) | Sin web ni tokens en la base; la opción B (enlace por WhatsApp) queda para más adelante |
| **Sin panel web** (usuaria) | Las cuentas se editan en el `.env`; son 2 personas |
| **Una sola variable JSON** | Compose solo pasa las variables que lista; una por cuenta obligaría a tocar Compose para cada persona |
| **Configuración mal escrita → no arranca** | Un número con `+` nunca respondería y nadie sabría por qué; mejor un error claro al arrancar |
| **Número desconocido: ni IA ni transcripción** | No gasta tokens ni recibe respuesta; en el log solo 4 cifras |
| Desarrollo sin cuentas: cada número es su propia cuenta | `simulate_message` y los tests siguen igual |
| `rename_account` en una transacción, sin `--yes` solo cuenta, se niega si la cuenta nueva tiene datos | Los datos de antes estaban con el número; no mezclar dos personas |

## Prueba local (2026-12-12)

Servidor con `KOMPAI_ACCOUNTS='{"pruebas": {"phones": ["34600000777"]}}'`:
- `simulate_message 34699990000` → `Mensaje de un número no autorizado (…0000) ignorado`, sin llamada a OpenAI.
- `simulate_message 34600000777` → el agente responde (1 vuelta); el envío falló con 401 porque el token de WhatsApp local había caducado (ajeno al hito).

## Pendiente (lo hace la usuaria)

1. VPS: convertir el `.env` a `KOMPAI_ACCOUNTS`, `deploy.sh`, `rename_account <tu número> alex`.
2. PC: `drive_login --account madre` con la cuenta de Google de la madre; añadir su cuenta al `.env` del VPS.
3. Meta: los dos números de la madre como destinatarios de prueba.
4. `.env` local: añadir `KOMPAI_ACCOUNTS` con tu cuenta y tu Drive (las líneas `GOOGLE_REFRESH_TOKEN`/`DRIVE_ROOT_FOLDER_ID` sueltas ya no se leen).
