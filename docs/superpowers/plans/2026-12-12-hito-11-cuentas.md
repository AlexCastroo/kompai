# Hito 11: Cuentas, números autorizados y Drive por persona — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Solo responden los números de una cuenta configurada; cada cuenta (uno o varios móviles) tiene sus datos, su conversación y su Drive.

**Architecture:** `KOMPAI_ACCOUNTS` (JSON en el `.env`) → `AccountDirectory` resuelve número → cuenta en el webhook. `handle_message` usa la cuenta para datos, candado e historial, y el número para responder. `main` crea un `AccountTools` (Drive + cuadrante PDF) por cuenta; el agente lo pide en cada respuesta.

**Tech Stack:** Python 3.13, pydantic-settings (JSON en variables complejas), FastAPI, SQLAlchemy async.

**Spec:** `docs/superpowers/specs/2026-12-12-cuentas-y-numeros-design.md`

## Global Constraints

- Nombre de cuenta `^[a-z0-9_-]{1,32}$`; números solo dígitos (formato de WhatsApp, sin `+`); un número en una sola cuenta; Drive = `google_refresh_token` y `drive_root_folder_id` juntos o ninguno → si no, la app no arranca (mensaje claro).
- Producción: `KOMPAI_ACCOUNTS` obligatoria (Settings y Compose `:?`). Desarrollo sin cuentas: cada número es su propia cuenta (nombre = número), sin Drive.
- Número desconocido: sin respuesta, sin OpenAI ni transcripción; log `Mensaje de un número no autorizado (…1234) ignorado` (solo últimos 4 dígitos).
- Se eliminan `GOOGLE_REFRESH_TOKEN` y `DRIVE_ROOT_FOLDER_ID` globales; `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` siguen globales.
- Nunca tokens ni números completos en logs.

## Review Focus

1. Número escrito con `+` o espacios en `KOMPAI_ACCOUNTS` → se rechaza al arrancar con mensaje claro (no queda una cuenta que nunca responde).
2. Un número en dos cuentas → la app no arranca.
3. Número desconocido manda una nota de voz → ni se descarga ni se transcribe.
4. Cuenta sin Drive (la madre antes de dar permiso) → funciona sin herramientas de Drive ni PDF.
5. `rename_account` hacia una cuenta que ya tiene datos → se niega; sin `--yes` no cambia nada.

---

### Task 1: Cuentas en la configuración

**Files:**
- Create: `app/domain/accounts.py`
- Modify: `app/config.py`, `.env.example`
- Test: `tests/test_accounts.py`, `tests/test_config.py` (quitar los tests de `drive_enabled`)

**Interfaces:**
- Produces:
  - `app/config.py`: `class AccountConfig(BaseModel)` con `phones: list[str]` (≥1), `google_refresh_token: SecretStr | None = None`, `drive_root_folder_id: str | None = None`; `Settings.kompai_accounts: dict[str, AccountConfig] = {}` (pydantic-settings lo lee como JSON). Se borran `google_refresh_token`, `drive_root_folder_id` y `drive_enabled`. Validador del modelo: reglas de Global Constraints + producción exige al menos una cuenta.
  - `app/domain/accounts.py`: `@dataclass(frozen=True) Account(name: str, phones: tuple[str, ...], has_drive: bool)`; `class AccountDirectory(accounts: list[Account], open_dev: bool)` con `for_phone(phone: str) -> Account | None` (con `open_dev` y sin cuentas: `Account(phone, (phone,), False)`) y `names() -> list[str]`; `AccountDirectory.from_settings(settings) -> AccountDirectory` (`open_dev = environment != "production" and not settings.kompai_accounts`).

- [ ] **Step 1: Tests que fallan**

```python
MADRE = {"phones": ["34611111111", "34622222222"]}

def test_two_phones_one_account():
    d = directory({"madre": MADRE})
    assert d.for_phone("34622222222").name == "madre"
    assert d.for_phone("34699999999") is None

def test_dev_without_accounts_each_phone_is_its_own_account():
    assert directory({}, environment="development").for_phone("346").name == "346"

def test_production_without_accounts_does_not_start():
    with pytest.raises(ValidationError, match="KOMPAI_ACCOUNTS"): settings({}, environment="production")

@pytest.mark.parametrize("bad", [
    {"Madre": MADRE},                                         # mayúsculas en el nombre
    {"madre": {"phones": ["+34 611 111 111"]}},               # Review Focus 1
    {"madre": MADRE, "otra": {"phones": ["34611111111"]}},    # Review Focus 2
    {"madre": {"phones": []}},
    {"madre": {**MADRE, "google_refresh_token": "t"}},        # Drive a medias
])
def test_invalid_accounts_do_not_start(bad):
    with pytest.raises(ValidationError): settings(bad)

def test_has_drive_and_json_from_env(monkeypatch):
    monkeypatch.setenv("KOMPAI_ACCOUNTS", json.dumps({"alex": {"phones": ["346"], "google_refresh_token": "t", "drive_root_folder_id": "R"}}))
    s = Settings(_env_file=None)
    assert AccountDirectory.from_settings(s).for_phone("346").has_drive is True
    assert "t" not in repr(s)  # el token es secreto
```

- [ ] **Step 2:** `uv run pytest tests/test_accounts.py -q` → FAIL (ImportError).
- [ ] **Step 3:** Implementa; actualiza `.env.example` (bloque de cuentas con ejemplo, sin datos reales) y quita los usos de `drive_enabled` que rompan (Task 3 recablea Drive; aquí `make_drive_access` puede quedar devolviendo `None` temporalmente si hace falta — anótalo en el ledger).
- [ ] **Step 4:** `uv run pytest tests/test_accounts.py tests/test_config.py -q` → PASS.
- [ ] **Step 5: Commit** — `Hito 11: cuentas (uno o varios móviles) en la configuración`

---

### Task 2: Números autorizados y cuenta en cada mensaje

**Files:**
- Modify: `app/application/handle_message.py`, `app/api/whatsapp_webhook.py`, `app/main.py` (`app.state.accounts = AccountDirectory.from_settings(settings)`)
- Test: `tests/test_handle_message.py`, `tests/test_whatsapp_webhook.py`

**Interfaces:**
- Consumes: `AccountDirectory.for_phone` (Task 1).
- Produces: `IncomingMessage.account: str` (campo nuevo, obligatorio). `handle_message` usa `message.account` en `locks.for_user`, `responder.reply` y `responder.remember`; `send_text(to=message.sender)`. Webhook: dependencia `get_accounts(request) -> AccountDirectory`; si `for_phone` da `None` → log del Global Constraint y no se programa ninguna tarea.

- [ ] **Step 1: Tests que fallan**

```python
async def test_data_goes_to_the_account_and_reply_to_the_phone():
    await handle_message(IncomingMessage("m1", sender="34622222222", account="madre", type="text", text="hola"), sender, responder, UserLocks())
    assert responder.calls == [("madre", "hola")] and sender.sent[0][0] == "34622222222"
    assert responder.remembered[0][0] == "madre"

async def test_two_phones_of_one_account_share_the_lock():
    # dos mensajes casi a la vez desde los dos móviles: el 2º espera al 1º
    ...

def test_unknown_number_is_ignored_without_ai(client, caplog):  # webhook
    r = post_signed(client, payload(from_="34699990000", type="audio"))
    assert r.json() == {"status": "ok"}
    assert agent_never_called and listener_never_called  # Review Focus 3
    assert "…0000" in caplog.text and "34699990000" not in caplog.text

def test_known_number_reaches_handle_message_with_its_account(client): ...
```

Adapta los tests existentes que construyen `IncomingMessage` (añadir `account`).

- [ ] **Step 2:** `uv run pytest tests/test_handle_message.py tests/test_whatsapp_webhook.py -q` → FAIL.
- [ ] **Step 3:** Implementa.
- [ ] **Step 4:** mismos tests → PASS; `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Hito 11: solo responden los números de una cuenta; datos por cuenta, respuesta al móvil`

---

### Task 3: Drive y PDF por cuenta

**Files:**
- Modify: `app/main.py`, `app/ai/agent.py`, `app/api/whatsapp_webhook.py`, `scripts/ask_ai.py` (`--account NOMBRE`), `scripts/drive_check.py` (`--account`)
- Test: `tests/test_main.py`, `tests/test_agent.py`

**Interfaces:**
- Consumes: `Settings.kompai_accounts`, `AccountConfig` (Task 1); `DriveAccess`, `CuadranteAccess`, `McpDrive.for_google`, `GoogleTokens`.
- Produces:
  - `app/ai/agent.py`: `@dataclass(frozen=True) AccountTools(drive: DriveAccess | None = None, cuadrante: CuadranteAccess | None = None)`. `Agent(..., cleanings=None, tools_for: Callable[[str], AccountTools] | None = None)` sustituye a `drive=` y `cuadrante=`; herramientas e instrucciones se calculan en cada `reply` con `tools_for(user_id)` (por defecto `AccountTools()`).
  - `app/main.py`: `make_account_tools(settings, http, cleanings, templates) -> dict[str, AccountTools]` — una entrada por cuenta con Drive (sus propios `GoogleTokens`); `app.state.account_tools`. Se borra `make_drive_access`; `make_cuadrante_access` se mantiene.
  - Webhook `get_agent`: `tools_for=lambda account: request.app.state.account_tools.get(account, AccountTools())`.

- [ ] **Step 1: Tests que fallan**

```python
def test_each_account_with_drive_gets_its_own_tools():
    tools = make_account_tools(settings_with({"alex": drive("R1"), "madre": drive("R2"), "prima": {"phones": ["347"]}}), httpx.AsyncClient(), object(), object())
    assert tools["alex"].drive.root_id == "R1" and tools["madre"].drive.root_id == "R2"
    assert "prima" not in tools  # Review Focus 4
    assert tools["madre"].cuadrante.drive is tools["madre"].drive

async def test_agent_offers_drive_only_to_accounts_with_drive():
    agent = make_agent(script, store, tools_for=lambda u: AccountTools(drive=DriveAccess(object(), "R")) if u == "alex" else AccountTools())
    await agent.reply("alex", "hola"); await agent.reply("madre", "hola")
    assert "drive_list" in names(script.calls[0]) and "drive_list" not in names(script.calls[1])
```

Migra los tests existentes de `drive=`/`cuadrante=` a `tools_for=`.

- [ ] **Step 2:** `uv run pytest tests/test_main.py tests/test_agent.py -q` → FAIL.
- [ ] **Step 3:** Implementa y cablea (`ask_ai --drive` exige `--account`; sin cuentas con Drive → mensaje claro).
- [ ] **Step 4:** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Hito 11: cada cuenta con su Google Drive (y su PDF)`

---

### Task 4: Renombrar datos y dar permiso de Drive a una cuenta

**Files:**
- Create: `scripts/rename_account.py`
- Modify: `scripts/drive_login.py` (`--account NOMBRE`, `prompt=consent select_account`, imprime el fragmento JSON), `deploy/compose.yml` (quita `GOOGLE_REFRESH_TOKEN`/`DRIVE_ROOT_FOLDER_ID`, añade `KOMPAI_ACCOUNTS: ${KOMPAI_ACCOUNTS:?falta KOMPAI_ACCOUNTS en .env}`), `deploy/README.md`
- Test: `tests/test_rename_account.py` (Postgres, fixture `pg_url`)

**Interfaces:**
- Produces: `async rename_account(sessions, old: str, new: str, apply: bool) -> dict[str, int]` (filas por tabla; tablas: tasks, messages, employees, buildings, cleanings, monthly_fees, employee_notes, cuadrante_templates; una transacción; `ValueError` si `new` ya tiene datos o `new` no cumple el formato de nombre). CLI: `python -m scripts.rename_account ANTIGUO NUEVO [--yes]`.

- [ ] **Step 1: Tests que fallan**

```python
async def test_dry_run_counts_and_changes_nothing(sessions): ...   # apply=False
async def test_apply_moves_every_table(sessions):                  # tarea, mensaje, empleada… del número → "alex"
async def test_refuses_if_new_account_has_data(sessions):          # Review Focus 5
    with pytest.raises(ValueError, match="ya tiene datos"): ...
```

- [ ] **Step 2:** `uv run pytest tests/test_rename_account.py -q` → FAIL.
- [ ] **Step 3:** Implementa el script y los cambios de `drive_login`, Compose y README (pasos: convertir `.env` del VPS, `rename_account` con `kc run --rm app`, `drive_login --account madre` en incógnito, añadir los dos números en Meta).
- [ ] **Step 4:** `uv run pytest -q` → PASS; `docker compose -f deploy/compose.yml --env-file <env de prueba> config` muestra `KOMPAI_ACCOUNTS`.
- [ ] **Step 5: Commit** — `Hito 11: renombrar datos a una cuenta y permiso de Drive por cuenta`

---

### Task 5: Prueba local y documentación

**Files:**
- Create: `docs/hitos/11-cuentas.md`, `docs/conceptos/autorizacion-y-cuentas.md`
- Modify: `docs/ESTADO.md`, `.env` local (solo AÑADIR `KOMPAI_ACCOUNTS`, lo hace la usuaria si hace falta; no leer el `.env`)

- [ ] **Step 1:** Con `KOMPAI_ACCOUNTS` local de prueba: servidor local + `scripts/simulate_message` desde un número de cuenta (responde) y uno desconocido (log "no autorizado", sin llamada a OpenAI). `ask_ai --drive --account alex` lista Drive.
- [ ] **Step 2:** Docs (decisiones, configuración, pasos de migración del VPS, cómo añadir un móvil).
- [ ] **Step 3:** `uv run pytest -q` → PASS.
- [ ] **Step 4: Commit** — `Hito 11: prueba local y documentación`
