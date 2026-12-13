# Desplegar Kompai en el VPS — guía paso a paso

Para: `kompai.aceconnect.es` en el VPS Ubuntu 24.04 (usuario `uasalex`), con el Nginx y el Docker que ya tiene. El código vive en **`/opt/kompai`** (la carpeta habitual para apps añadidas al servidor); las copias, en `~/kompai-backups`.
Diseño y porqués: [`docs/hitos/10-despliegue-vps.md`](../docs/hitos/10-despliegue-vps.md).

```
Móvil → Meta → HTTPS → Nginx (VPS) → 127.0.0.1:8010 → contenedor app → contenedor db (Postgres)
```

Cada paso dice **qué hace** y **qué deberías ver**. Si algo no coincide, para y mira el apartado "Si algo falla".
Ningún paso toca tus otras webs: en Nginx solo se **añade** un fichero.

---

## 0. Comprobar el DNS

```bash
getent hosts kompai.aceconnect.es
curl -4 -s ifconfig.me; echo
```
**Qué hace:** pregunta a qué IP apunta el subdominio y cuál es la IP pública del VPS.
**Deberías ver:** la misma IP en las dos líneas. Si no, espera unos minutos (el DNS tarda en propagarse).

```bash
docker ps > /dev/null && echo "docker sin sudo: OK"
ss -ltn | grep ':8010 ' || echo "puerto 8010 libre: OK"
```
**Qué hace:** comprueba que tu usuario puede usar Docker **sin `sudo`** y que el puerto 8010 está libre.
- Si `docker ps` da `permission denied`: `sudo usermod -aG docker $USER`, cierra la sesión SSH y vuelve a entrar. (Ojo: estar en el grupo `docker` equivale a ser root; es tu propio usuario, está bien.)
- ⚠️ **Nunca ejecutes `deploy.sh` ni `backup.sh` con `sudo`**: como root no existe el alias de GitHub del paso 1 y los ficheros quedarían a nombre de root.

## 1. Deploy key: que el VPS pueda leer el repo privado

```bash
ssh-keygen -t ed25519 -f ~/.ssh/kompai_deploy -N "" -C "kompai-vps"
cat ~/.ssh/kompai_deploy.pub
```
**Qué hace:** crea una pareja de claves SSH **solo para este repo**. La privada se queda en el VPS; la pública (`.pub`) se la das a GitHub.

En GitHub: repo `kompai` → **Settings → Deploy keys → Add deploy key**
- Title: `vps`
- Key: pega la línea que empieza por `ssh-ed25519`
- **No** marques "Allow write access" (solo lectura: si alguien entrara en el VPS, no podría cambiar tu código).

Después, en el VPS:
```bash
cat >> ~/.ssh/config <<'EOF'

Host github-kompai
    HostName github.com
    User git
    IdentityFile ~/.ssh/kompai_deploy
    IdentitiesOnly yes
EOF
chmod 600 ~/.ssh/config
ssh -T github-kompai
```
**Qué hace:** crea un "alias" `github-kompai` que usa esa clave. La primera vez pregunta si confías en GitHub: comprueba que la huella (fingerprint) que muestra es `SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU` (la publicada por GitHub) y escribe `yes`.
**Deberías ver:** `Hi AlexCastroo/kompai! You've successfully authenticated, but GitHub does not provide shell access.`

## 2. Descargar el código

```bash
sudo mkdir /opt/kompai
sudo chown uasalex:uasalex /opt/kompai
git clone git@github-kompai:AlexCastroo/kompai.git /opt/kompai
cd /opt/kompai && git log --oneline -1
```
**Qué hace:** `/opt` es de root: con `sudo` se crea **solo la carpeta vacía** y se le da a tu usuario. El `git clone` va **sin `sudo`**, así todo queda a nombre de `uasalex` y `git pull` / `deploy.sh` funcionan sin permisos especiales.
**Deberías ver:** el último commit de `main`.

⚠️ Desde aquí, **nada con `sudo` dentro de `/opt/kompai`** (solo los pasos de Nginx y Certbot llevan `sudo`).

## 3. Los secretos (`.env`)

```bash
cd /opt/kompai
cp .env.example .env
chmod 600 .env
echo "POSTGRES_PASSWORD: $(openssl rand -hex 24)"
echo "WHATSAPP_VERIFY_TOKEN: $(openssl rand -hex 16)"
nano .env
```
**Qué hace:** crea el `.env` (solo tu usuario puede leerlo) y genera dos valores aleatorios para copiar.

Rellena en `nano` (Ctrl+O guardar, Ctrl+X salir):

| Variable | Valor |
|---|---|
| `ENVIRONMENT` | Da igual: `deploy/compose.yml` siempre pone `production` |
| `WHATSAPP_ACCESS_TOKEN` | De momento el temporal de Meta; en el paso 8 pones el permanente |
| `WHATSAPP_PHONE_NUMBER_ID` | El mismo que en tu PC |
| `WHATSAPP_VERIFY_TOKEN` | El generado arriba (lo pondrás también en Meta, paso 7) |
| `WHATSAPP_APP_SECRET` | El mismo que en tu PC |
| `OPENAI_API_KEY` | La misma que en tu PC (o una nueva solo para el VPS: así puedes revocarla por separado) |
| `POSTGRES_USER` / `POSTGRES_DB` | `kompai` / `kompai` |
| `POSTGRES_PASSWORD` | El generado arriba. **Solo letras y números** (otros símbolos romperían la URL de conexión) |
| `DATABASE_URL`, `TEST_DATABASE_URL` | Bórralas o déjalas: en producción la URL la construye `deploy/compose.yml` |
| `KOMPAI_ACCOUNTS` | Las cuentas y sus móviles (obligatoria): ver «Cuentas y números autorizados» más abajo |

⚠️ No pegues el `.env` en ningún chat ni lo subas a git (ya está en `.gitignore`).

## 4. Primer despliegue

```bash
/opt/kompai/deploy/deploy.sh
```
**Qué hace (5 pasos):** `git pull` → construye la imagen (la primera vez, unos minutos con 1 CPU) → arranca Postgres y crea las tablas (`alembic upgrade head`) → arranca Kompai → comprueba `/health`.
**Deberías ver:** `OK: Kompai responde en http://127.0.0.1:8010/health` y dos contenedores, `kompai-prod-app-1` y `kompai-prod-db-1`.

## 5. Nginx: publicar el subdominio

Primero, una comprobación para **no afectar a tus otras webs**:
```bash
sudo nginx -T 2>/dev/null | grep -n "default_server"
```
**Qué hace:** busca qué web es la "por defecto" (la que responde si alguien entra por la IP o con un nombre desconocido).
- **Si sale alguna línea** con `listen 80 default_server` / `listen 443 ... default_server`: perfecto, sigue.
- **Si no sale nada:** Nginx usa como "por defecto" el primer fichero por orden alfabético, y `kompai...` podría pasar delante de las demás. **Para y pregúntame** antes de seguir: se arregla marcando una de tus webs como `default_server`.

```bash
sudo cp /opt/kompai/deploy/nginx-kompai.conf /etc/nginx/sites-available/kompai.aceconnect.es
sudo ln -s /etc/nginx/sites-available/kompai.aceconnect.es /etc/nginx/sites-enabled/
sudo nginx -t
```
**Qué hace:** añade un bloque para `kompai.aceconnect.es` que reenvía a `127.0.0.1:8010`. Solo deja pasar `/webhook/whatsapp` y `/health`; todo lo demás, 404.
**Deberías ver:** `syntax is ok` y `test is successful`. **Si no, NO sigas** (un `reload` con errores afectaría a todas tus webs): borra el enlace con `sudo rm /etc/nginx/sites-enabled/kompai.aceconnect.es`.

```bash
sudo systemctl reload nginx
curl -s http://kompai.aceconnect.es/health; echo
```
**Deberías ver:** `{"status":"ok","app":"Kompai"}`

## 6. HTTPS con Let's Encrypt

```bash
sudo certbot --nginx -d kompai.aceconnect.es
```
**Qué hace:** pide el certificado y añade el bloque HTTPS (443) al fichero del paso 5. Si pregunta, elige **redirigir HTTP a HTTPS**. La renovación automática ya la tienes (como en tus otras webs).

```bash
curl -s https://kompai.aceconnect.es/health; echo
curl -s -o /dev/null -w "%{http_code}\n" https://kompai.aceconnect.es/docs
```
**Deberías ver:** el `ok` y luego `404` (la documentación de la API no se publica).

## 7. Webhook en Meta

developers.facebook.com → tu app → **WhatsApp → Configuración** → Webhook → **Editar**:
- **URL de devolución de llamada:** `https://kompai.aceconnect.es/webhook/whatsapp`
- **Token de verificación:** el `WHATSAPP_VERIFY_TOKEN` del `.env` del VPS

Pulsa **Verificar y guardar**. Comprueba que el campo **messages** sigue suscrito.

**Además, conecta el número con la app** (sin esto, el botón "Probar" funciona pero los mensajes reales **no llegan**; nos pasó el 2026-12-08). Hazlo después del paso 8 (necesita el token permanente en el `.env`). Cambia `WABA_ID` por el "Identificador de la cuenta de mensajes" de "Paso 1. Probar":
```bash
curl -s "https://graph.facebook.com/v25.0/WABA_ID/subscribed_apps" -H "Authorization: Bearer $(grep '^WHATSAPP_ACCESS_TOKEN=' /opt/kompai/.env | cut -d= -f2-)"; echo
```
Si en la respuesta **no sale tu app** (solo `"data":[]` o una de Meta como "WA DevX Webhook Events 1P App"), suscríbela con el mismo comando añadiendo `-X POST` después de `-s` → `{"success":true}`.

⚠️ El botón **"Probar"** de Meta envía un mensaje **inventado** (id `ABGGFlA5Fpa`, número falso): verás `Mensaje recibido` y luego el error `131030` al responder. Es normal; la prueba de verdad es escribir desde el móvil (el id real empieza por `wamid.`).
**Deberías ver:** que Meta lo acepta. Desde ahora los mensajes van al VPS (ngrok ya no recibe; en el PC se sigue probando con `simulate_message`).

## 8. Token permanente de WhatsApp

El token temporal caduca a las 24 h. Uno de **usuario del sistema** no caduca.

business.facebook.com → **Configuración del negocio**:
1. **Usuarios → Usuarios del sistema → Añadir**: nombre `kompai`, rol **Administrador**.
2. Con ese usuario seleccionado → **Asignar activos**:
   - **Apps** → tu app → control total.
   - **Cuentas de WhatsApp** → tu cuenta → control total.
3. **Generar nuevo identificador** → elige tu app → caducidad **Nunca** → permisos `whatsapp_business_messaging` y `whatsapp_business_management` → Generar. **Cópialo ya: solo se muestra una vez.**

En el VPS:
```bash
nano /opt/kompai/.env          # sustituye WHATSAPP_ACCESS_TOKEN
/opt/kompai/deploy/deploy.sh   # Compose ve que cambió la variable y recrea el contenedor
```

## 9. Prueba desde el móvil

Escribe al número de prueba de Meta: **"Apúntame ir al médico mañana a las 10"**.

```bash
cd /opt/kompai
docker compose -f deploy/compose.yml --env-file .env logs --tail 20 app
```
**Deberías ver:** la respuesta en WhatsApp, y en el log `Agente vuelta=1 ... tools=['create_task']` y `Herramienta create_task ok=True`.

Y en la base:
```bash
docker compose -f deploy/compose.yml --env-file .env exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select id, title, due_date, due_time from tasks;"'
```

## 10. Copias de seguridad diarias

```bash
/opt/kompai/deploy/backup.sh
crontab -e
```
**Qué hace:** primero una copia a mano (deberías ver `copia OK: /home/uasalex/kompai-backups/kompai-....sql.gz`). Después abre tu `crontab`; añade esta línea al final:
```
30 3 * * * /opt/kompai/deploy/backup.sh >> $HOME/kompai-backups/backup.log 2>&1
```
Todas las noches a las 03:30 (hora del VPS) hace una copia y borra las de más de 14 días.

## 11. Comprobar que se recupera sola

```bash
docker restart kompai-prod-app-1
sleep 15; curl -s https://kompai.aceconnect.es/health; echo
```
**Deberías ver:** `ok` otra vez. Con `restart: unless-stopped`, Docker también la arranca si se reinicia el VPS.

---

## Cuentas y números autorizados (Hito 11)

Solo responden los números de alguna cuenta. Una cuenta = una persona: uno o varios móviles (comparten datos y conversación) y, si ha dado permiso, su Google Drive. Todo va en **una línea** del `.env`, entre comillas simples:

```
KOMPAI_ACCOUNTS='{"alex": {"phones": ["346XXXXXXXX"], "google_refresh_token": "...", "drive_root_folder_id": "..."}, "madre": {"phones": ["346YYYYYYYY", "346ZZZZZZZZ"]}}'
```

- Números **solo con dígitos**, con prefijo de país y sin `+` (como los manda WhatsApp). Si algo está mal escrito, la app no arranca y el log dice qué (`kc logs app`).
- `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET` siguen siendo líneas propias, comunes a todas las cuentas. `GOOGLE_REFRESH_TOKEN` y `DRIVE_ROOT_FOLDER_ID` sueltas ya no se usan: pasan a la cuenta.
- Un número que no está en ninguna cuenta no recibe respuesta (en el log: `número no autorizado (…1234)`).

### Pasar de un solo usuario a cuentas (una vez)

Tus datos están guardados con tu número; el código nuevo los busca con el nombre de la cuenta. Por eso Kompai queda **parado** mientras se renombran: si llegara un mensaje antes, se guardaría con `alex` y el renombrado se negaría («ya tiene datos»).

1. Para Kompai (no escribas hasta el paso 5): `kc stop app`
2. `nano /opt/kompai/.env`: añade `KOMPAI_ACCOUNTS` con tu cuenta (`alex`), tu número, y **mueve** tu `GOOGLE_REFRESH_TOKEN` y `DRIVE_ROOT_FOLDER_ID` dentro de ella como `google_refresh_token` y `drive_root_folder_id`. Borra las dos líneas sueltas.
3. Código nuevo, sin arrancarlo: `cd /opt/kompai && git pull && kc build app`
4. Renombra. Primero mira cuántas filas (no cambia nada), luego aplica:
   ```bash
   kc run --rm app python -m scripts.rename_account 346XXXXXXXX alex
   kc run --rm app python -m scripts.rename_account 346XXXXXXXX alex --yes
   ```
5. `./deploy/deploy.sh` (migraciones y arranque). Ya puedes escribir: tus tareas y cuadrantes siguen ahí.

### Añadir una persona (p. ej. tu madre)

1. **Drive (en tu PC, no en el VPS):** `uv run python -m scripts.drive_login --account madre`. Abre una ventana de incógnito con la dirección que imprime si hace falta; ella entra con **su** cuenta de Google y da permiso. El script imprime su cuenta en JSON (lleva un token secreto: no lo pegues en ningún chat).
2. Añade esa cuenta a `KOMPAI_ACCOUNTS` en el `.env` del VPS, con sus móviles en `phones`.
3. `kc up -d app` (relee el `.env`; no hace falta reconstruir).
4. **Meta:** mientras la app de Meta esté en desarrollo, añade sus números como destinatarios de prueba (WhatsApp → API Setup → «To» → Manage phone number list).

Para añadir otro móvil a alguien: mételo en su lista `phones` y `kc up -d app`.

## Google Drive y PDF de los cuadrantes (Hitos 15 y 16)

Opcional: una cuenta sin Drive funciona igual, sin herramientas de Drive ni PDF.

1. `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET` (los del cliente OAuth de Google) en el `.env` del VPS; el permiso de cada persona va en su cuenta (ver arriba).
2. `/opt/kompai/deploy/deploy.sh`: la imagen incluye Chromium (~2,2 GB; la primera construcción tarda varios minutos).
3. Comprueba qué cuentas tienen Drive: `kc exec app python -c "from app.config import get_settings; print([n for n, a in get_settings().kompai_accounts.items() if a.has_drive])"`.

## Horas extra y otros trabajos (2026-12-13)

`./deploy/deploy.sh` crea la tabla nueva (migración `0006`). Después, si alguna cuenta había retocado el diseño del cuadrante, su plantilla guardada no tiene la tabla de horas extra con columnas. Este script se la añade como versión nueva (se puede deshacer). Primero mira qué haría y luego aplícalo:

```bash
kc run --rm app python -m scripts.upgrade_template
kc run --rm app python -m scripts.upgrade_template --yes
```

`sin versiones` = usa la plantilla del repositorio (nada que hacer) · `actualizada` · `ya actualizada` · `no encontrado` = esa parte del diseño se cambió a mano: no se toca; pídele al agente que añada la tabla de horas extra.

## Uso diario

| Para | Comando (desde `/opt/kompai`) |
|---|---|
| Actualizar tras un `git push` desde el PC | `./deploy/deploy.sh` |
| Ver el log en vivo | `docker compose -f deploy/compose.yml --env-file .env logs -f app` |
| Estado de los contenedores | `docker compose -f deploy/compose.yml --env-file .env ps` |
| Copia a mano | `./deploy/backup.sh` |

Truco: `echo "alias kc='docker compose -f /opt/kompai/deploy/compose.yml --env-file /opt/kompai/.env'" >> ~/.bashrc && source ~/.bashrc` → luego `kc logs -f app`, `kc ps`…

## Restaurar una copia

⚠️ **Borra los datos actuales** de Kompai y pone los de la copia. Por eso, antes, se hace una copia de lo actual y se comprueba que el fichero a restaurar está entero.
```bash
cd /opt/kompai
C="docker compose -f deploy/compose.yml --env-file .env"
COPIA=~/kompai-backups/kompai-AAAAMMDD-HHMM.sql.gz   # ← el fichero que quieres restaurar

gzip -t "$COPIA" && echo "copia íntegra"   # si no dice "copia íntegra", NO sigas
./deploy/backup.sh                         # red de seguridad: copia de lo que hay ahora
$C stop app
$C exec -T db sh -c 'dropdb -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
gzip -dc "$COPIA" | $C exec -T db sh -c 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
$C start app
```

## Si algo falla

| Síntoma | Mira |
|---|---|
| `deploy.sh` dice que Kompai no responde | `docker compose -f deploy/compose.yml --env-file .env logs --tail 50 app`. Si dice "No se puede conectar con PostgreSQL", mira `... ps` (¿está `db` healthy?) y los `POSTGRES_*` del `.env` |
| Compose: `falta X en .env` | Esa variable está vacía o no existe en `.env` |
| `nginx -t` falla | No hagas `reload`; borra el enlace del paso 5 y revisa el fichero |
| Meta no verifica el webhook | `curl https://kompai.aceconnect.es/health` debe dar ok; el token de verificación debe ser idéntico al del `.env` |
| No llegan mensajes y el log no muestra nada | Que tu app esté en `subscribed_apps` (paso 7). Después: ventana de 24 h de WhatsApp: escribe tú primero desde el móvil. Comprueba que tu número sigue como destinatario de prueba en Meta |
| `WhatsApp API error 401` en el log | Token caducado o mal copiado (paso 8) |
| `Webhook con firma inválida rechazado` en el log | `WHATSAPP_APP_SECRET` no coincide con el de la app de Meta |
