# Transcripción con gpt-transcribe y nombres de la cuenta — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Las notas de voz se transcriben con `gpt-transcribe` usando como `keywords` los nombres de empleadas y edificios de la cuenta, y si aun así llega un nombre que no existe, el error que ve el agente propone los parecidos.

**Architecture:**
- `VoiceNotes` (`app/ai/voice.py`) pasa de `chat.completions` a `audio.transcriptions.create`. Recibe un `NameSource` opcional, que en la app es `PostgresCleaningStore`, con un método nuevo `names(user_id)`.
- `handle_message` pasa la cuenta a `transcribe`.
- Los mensajes «No existen: …» de `cleaning_store.py` añaden parecidos calculados con `difflib` sobre `name_key`.

**Tech Stack:** Python 3.13, SDK `openai` (AsyncOpenAI), SQLAlchemy asíncrono, pytest + anyio, PyAV (`to_wav`, sin cambios).

**Spec:** `docs/superpowers/specs/2026-12-15-transcripcion-con-nombres-design.md`

## Global Constraints

- Rama: `refactor/agent-transcription`. El borrador `docs/superpowers/specs/2026-12-15-trabajos-extra-unificados-design.md` **no** se incluye en ningún commit de esta rama.
- Modelo por defecto: `openai_audio_model = "gpt-transcribe"` (`app/config.py:56`, ya cambiado por la usuaria).
- Prompt exacto: `"Cuadrantes de limpieza de empleadas con sus edificios, importes, limpiezas, trabajos puntuales y horas extra"`.
- `languages` exacto: `["es"]`. `keywords` y `languages` van en `extra_body`.
- Keywords: se descartan los nombres con `<`, `>`, `\r` o `\n`; sin duplicados; como mucho 100.
- Parecidos: `difflib.get_close_matches(..., n=3, cutoff=0.6)` sobre `name_key`.
- Nunca se registran en el log la transcripción ni los nombres (los tests ya lo vigilan para la transcripción).
- Los mensajes de error siguen empezando por `"No existen: "`: los tests y el prompt actual dependen de ello (*decisión del plan*).
- Mensajes de commit en español, al estilo del repositorio («Transcripción: …»), con la línea `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Cuenta nueva sin nombres** → la petición se envía **sin** la clave `keywords` (no una lista vacía) y transcribe igual. Test en Task 2.
2. **Falla la lectura de nombres** (base caída) → se transcribe sin `keywords` y el log registra un aviso sin nombres. Test en Task 2.
3. **Nombre con `<`, `>` o salto de línea** guardado en la base → se descarta solo ese nombre; los demás se envían. Test en Task 2.
4. **Los parecidos nunca muestran nombres de otra cuenta.** Test en Task 1.
5. **`.env` local con `OPENAI_AUDIO_MODEL=gpt-audio-mini`** → pisaría el valor por defecto y el endpoint nuevo fallaría. Se comprueba en Task 4 antes de la prueba real (en el VPS, compose no pasa esa variable).

---

### Task 0: Guardar diseño y plan

- [ ] **Step 1: Commit**

```bash
git add docs/superpowers/specs/2026-12-15-transcripcion-con-nombres-design.md docs/superpowers/plans/2026-12-15-transcripcion-con-nombres.md
git commit -m "Transcripción: diseño aprobado y plan de implementación"
```

---

### Task 1: Nombres de la cuenta y parecidos en «No existen»

**Files:**
- Modify: `app/infrastructure/cleaning_store.py` (`PostgresCleaningStore`, `add_extra_work` ~l.166-193, `_check_names_exist` ~l.452-468)
- Test: `tests/test_cleaning_store.py`

**Interfaces:**
- Produces: `PostgresCleaningStore.names(self, user_id: str) -> list[str]`. Devuelve primero las empleadas y después los edificios de esa cuenta, cada grupo ordenado por nombre, con el nombre tal como se guardó.
- Produces (privado): `_suggest(name: str, known: dict) -> str`. `known` es el dict `name_key → fila` que devuelve `_by_name`. Devuelve `" (¿quizá Sierri?)"` o `" (¿quizá A, B?)"`, o `""` si no hay parecidos.

- [ ] **Step 1: Write the failing tests** (Postgres; fixture `store` con ANA: Lucía, Ana, «Martín Belda 32», «Calle Sol 4»)

```python
async def test_names_lists_employees_then_buildings_of_the_account(store):
    await store.add_employee(LUIS, "Pedro")
    assert await store.names(ANA) == ["Ana", "Lucía", "Calle Sol 4", "Martín Belda 32"]

async def test_unknown_name_suggests_similar_one(store):
    await store.add_employee(ANA, "Sierri")
    with pytest.raises(InvalidCleaningData) as error:
        await store.save_month(ANA, JAN, [CleaningInput(date(2027, 1, 7), "Calle Sol 4", "cierre")])
    message = str(error.value)
    assert message.startswith("No existen: ")
    assert "«cierre» (¿quizá Sierri?)" in message

async def test_unknown_name_without_similar_has_no_suggestion(store):
    with pytest.raises(InvalidCleaningData) as error:
        await store.save_month(ANA, JAN, [CleaningInput(date(2027, 1, 7), "Calle Sol 4", "Xavier")])
    assert "quizá" not in str(error.value)

async def test_suggestions_never_show_other_accounts_names(store):
    await store.add_employee(LUIS, "Sierri")
    with pytest.raises(InvalidCleaningData) as error:
        await store.save_month(ANA, JAN, [CleaningInput(date(2027, 1, 7), "Calle Sol 4", "cierre")])
    assert "Sierri" not in str(error.value)

async def test_extra_work_unknown_employee_suggests_similar_one(store):
    await store.add_employee(ANA, "Sierri")
    with pytest.raises(InvalidCleaningData, match=r"«cierre» \(¿quizá Sierri\?\)"):
        await store.add_extra_work(ANA, JAN, [_overtime(employee="cierre")])
```

(`_overtime` ya existe en el archivo; comprobar que acepta `employee=`, como `_other`.)

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_cleaning_store.py -k "names_lists or suggest or similar" -v`
Expected: FAIL (`AttributeError: ... 'names'` y mensajes sin «quizá»). Si salen SKIPPED, arranca Postgres con `docker compose up -d`.

- [ ] **Step 3: Implement**
  - `names()`: dos `select` filtrados por `user_id`, ordenados por `name`, en una sesión.
  - `_suggest()`: `difflib.get_close_matches(_key(name), list(known), n=3, cutoff=0.6)` y vuelve a `known[k].name`.
  - `_check_names_exist`: cada elemento pasa a `f"{kind} «{name.strip()}»{_suggest(name, known)}"`. La frase final pasa a: `". Pregunta si hay que darlos de alta o si se refería a otro nombre."`.
  - `add_extra_work`: el mismo formato, con `_suggest(m, employees)`.

- [ ] **Step 4: Run the whole file**

Run: `uv run pytest tests/test_cleaning_store.py -v`
Expected: todo PASS. Los tests viejos con `match="No existen"` siguen pasando.

- [ ] **Step 5: Commit**

```bash
git add app/infrastructure/cleaning_store.py tests/test_cleaning_store.py
git commit -m "Transcripción: nombres de la cuenta y parecidos en los nombres que no existen"
```

---

### Task 2: VoiceNotes con gpt-transcribe y keywords

**Files:**
- Modify: `app/ai/voice.py`, `app/config.py` (cambio de la usuaria, ya hecho), `scripts/transcribe_audio.py`
- Test: `tests/test_voice.py` (se reescribe `FakeOpenAI`)

**Interfaces:**
- Consumes: `names(user_id) -> list[str]` (Task 1), a través del protocolo.
- Produces:
  - `class NameSource(Protocol): async def names(self, user_id: str) -> list[str]: ...` en `app/ai/voice.py`.
  - `VoiceNotes.__init__(self, client: AsyncOpenAI, media: MediaSource, model: str, names: NameSource | None = None)`.
  - `VoiceNotes.transcribe(self, media_id: str, account: str) -> str`.
  - `TRANSCRIBE_PROMPT: str` (el texto exacto de Global Constraints).
  - `MAX_KEYWORDS = 100`.
  - `_keywords(names: list[str]) -> list[str]` (filtro, sin duplicados conservando el orden, tope).
- Se eliminan `TRANSCRIBE_INSTRUCTIONS`, `TRANSCRIBE_ORDER` y el import de `base64`.

- [ ] **Step 1: Write the failing tests.** `FakeOpenAI` expone `self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=self._create))` y devuelve `SimpleNamespace(text=self._text)`. `FakeNames(names: list[str] | None = None, error: Exception | None = None)` registra los `user_id` pedidos.

```python
async def test_voice_note_is_transcribed_with_account_names(make_ogg):
    media, openai, names = FakeMedia(make_ogg(1.0)), FakeOpenAI("  Sierri, Martín Belda.  "), FakeNames(["Sierri", "Martín Belda 32"])
    text = await VoiceNotes(openai, media, model="gpt-transcribe", names=names).transcribe("MEDIA_ID", "madre")
    assert text == "Sierri, Martín Belda."
    assert media.asked == ["MEDIA_ID"] and names.asked == ["madre"]
    request = openai.requests[0]
    assert request["model"] == "gpt-transcribe"
    filename, data = request["file"]
    assert filename.endswith(".wav") and data[:4] == b"RIFF"
    assert request["prompt"] == TRANSCRIBE_PROMPT
    assert request["extra_body"] == {"languages": ["es"], "keywords": ["Sierri", "Martín Belda 32"]}

async def test_names_with_forbidden_characters_are_dropped(make_ogg):
    names = FakeNames(["Sierri", "Ana <b>", "Calle\nSol", "Sierri"])
    openai = FakeOpenAI("hola")
    await VoiceNotes(openai, FakeMedia(make_ogg(1.0)), model="m", names=names).transcribe("X", "madre")
    assert openai.requests[0]["extra_body"]["keywords"] == ["Sierri"]

def test_keywords_are_capped():
    assert len(_keywords([f"Nombre {i}" for i in range(150)])) == MAX_KEYWORDS

async def test_no_names_sends_no_keywords(make_ogg):
    openai = FakeOpenAI("hola")
    await VoiceNotes(openai, FakeMedia(make_ogg(1.0)), model="m", names=FakeNames([])).transcribe("X", "madre")
    assert openai.requests[0]["extra_body"] == {"languages": ["es"]}

async def test_names_failure_still_transcribes_without_keywords(make_ogg, caplog):
    openai = FakeOpenAI("hola")
    names = FakeNames(error=RuntimeError("Postgres caído"))
    text = await VoiceNotes(openai, FakeMedia(make_ogg(1.0)), model="m", names=names).transcribe("X", "madre")
    assert text == "hola"
    assert "keywords" not in openai.requests[0]["extra_body"]
    assert "nombres" in caplog.text.lower()  # aviso sin contenido
```

Se mantienen, adaptados a la firma nueva (`transcribe("X", "madre")`, `names` omitido): `test_empty_transcription_is_invalid_audio` y `test_transcription_is_not_logged`. A este último se le añade `assert "Sierri" not in caplog.text` pasando `FakeNames(["Sierri"])`.

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_voice.py -v`
Expected: FAIL (`ImportError: TRANSCRIBE_PROMPT` / `_keywords`).

- [ ] **Step 3: Implement in `app/ai/voice.py`**
  - `transcribe`: descarga → `to_wav` en otro hilo (sin cambios) → lee los nombres. Si falla: `logger.warning("No se pudieron leer los nombres de la cuenta: %s", type(exc).__name__)` y lista vacía.
  - Llamada: `client.audio.transcriptions.create(model=..., file=("nota.wav", wav), prompt=TRANSCRIBE_PROMPT, extra_body=...)`.
  - `extra_body = {"languages": ["es"]}` y se añade `"keywords"` solo si `_keywords(...)` no está vacía.
  - Respuesta: `response.text.strip()`; si queda vacía → `InvalidAudio` (como ahora).
  - Actualizar el docstring del módulo: ya no es «enfoque B2 / modelo que escucha», sino transcriptor con contexto.

- [ ] **Step 4: Adapt `scripts/transcribe_audio.py`**
  - Opción nueva `--nombres "Sierri,Martín Belda 32"` que crea una `NameSource` local (clase `StaticNames` en el script) y se la pasa a `VoiceNotes`.
  - Llamada: `voice.transcribe("local", "local")`.
  - Docstring: ejemplo de uso con `--nombres`.

- [ ] **Step 5: Run tests**

Run: `uv run pytest tests/test_voice.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add app/ai/voice.py app/config.py scripts/transcribe_audio.py tests/test_voice.py
git commit -m "Transcripción: gpt-transcribe con los nombres de la cuenta como keywords"
```

---

### Task 3: Cablear la cuenta y el almacén

**Files:**
- Modify: `app/application/handle_message.py` (`Listener` l.55-58, llamada en l.81), `app/api/whatsapp_webhook.py` (`get_listener` l.91-97)
- Test: `tests/test_handle_message.py` (`FakeListener` l.218), `tests/test_whatsapp_webhook.py` (`FakeListener` l.38, `SpyListener` l.205)

**Interfaces:**
- Consumes: `VoiceNotes(..., names=...)` y `transcribe(media_id, account)` (Task 2).
- Produces: `Listener.transcribe(self, media_id: str, account: str) -> str`.

- [ ] **Step 1: Write the failing test** en `tests/test_handle_message.py`. `FakeListener` guarda `(media_id, account)` en `self.asked`:

```python
async def test_voice_note_is_transcribed_for_the_account():
    listener = FakeListener(heard="Hola")
    message = IncomingMessage(message_id="wamid.9", sender="34600111222", account="madre", type="audio", media_id="MEDIA_ID")
    await handle_message(message, FakeSender(), FakeResponder(), UserLocks(), listener)
    assert listener.asked == [("MEDIA_ID", "madre")]
```

Adaptar las aserciones de `asked` que ya existan a tuplas. Los fakes de `test_whatsapp_webhook.py` pasan a `transcribe(self, media_id, account)`.

- [ ] **Step 2: Run to verify it fails**

Run: `uv run pytest tests/test_handle_message.py -v`
Expected: FAIL (`TypeError` o `asked` sin la cuenta).

- [ ] **Step 3: Implement**
  - `handle_message`: `listener.transcribe(message.media_id, message.account)`.
  - `Listener` (Protocol): la firma nueva.
  - `get_listener`: `VoiceNotes(..., names=request.app.state.cleaning_store)`.

- [ ] **Step 4: Run the whole suite**

Run: `uv run pytest -q`
Expected: todo PASS. Sin Postgres, los tests de la base salen SKIPPED, así que asegúrate de que Postgres está en marcha y no hay skips.

- [ ] **Step 5: Commit**

```bash
git add app/application/handle_message.py app/api/whatsapp_webhook.py tests/test_handle_message.py tests/test_whatsapp_webhook.py
git commit -m "Transcripción: la nota de voz se transcribe con los nombres de su cuenta"
```

---

### Task 4: Prueba real y documentación

**Files:**
- Modify: `docs/hitos/12-notas-de-voz.md` (sección nueva «Cambio a gpt-transcribe (2026-12-15)»), `docs/ESTADO.md` (fila del Hito 12 y la línea de última actualización)

- [ ] **Step 1: Comprobar el `.env` local**

Run: `grep -n OPENAI_AUDIO_MODEL .env`
Expected: sin resultado o `gpt-transcribe`. Si dice `gpt-audio-mini`, pedir a la usuaria que lo cambie (no tocar el `.env`).

- [ ] **Step 2: Prueba real, sin y con nombres** (cuesta céntimos; avisar a la usuaria antes)

Run:
```
uv run python -m scripts.transcribe_audio --demo "Sierri ha hecho dos horas y media en Martín Belda a doce euros"
uv run python -m scripts.transcribe_audio demo.ogg --nombres "Sierri,Martín Belda 32"
```
Expected: con `--nombres`, la transcripción contiene «Sierri». Anotar los dos resultados en el doc del hito. Si la usuaria tiene un audio real suyo, repetir con él.

- [ ] **Step 3: Documentar**
  - Qué cambió y por qué (contextual biasing: `prompt` = tema, `keywords` = nombres).
  - Fecha de apagado de los transcriptores viejos (26/02/2027).
  - Resultado de la prueba.
  - Los parecidos en «No existen».
  - Borrar `demo.ogg` si quedó en la raíz.

- [ ] **Step 4: Commit**

```bash
git add docs/hitos/12-notas-de-voz.md docs/ESTADO.md
git commit -m "Transcripción: prueba real y documentación"
```

- [ ] **Step 5: Revisión final y fusión** — la decide la usuaria: `git switch main && git merge --no-ff refactor/agent-transcription` y luego desplegar con `deploy/deploy.sh`.
