# Docker y contenedores

## Qué es

| Palabra | Qué es | Analogía |
|---------|--------|----------|
| **Imagen** | Un programa empaquetado con todo lo que necesita (`postgres:17`) | El instalador |
| **Contenedor** | Una imagen en marcha, aislada del resto del sistema | El programa abierto |
| **Volumen** | Una carpeta gestionada por Docker donde el contenedor guarda datos | El disco duro externo |
| **Docker Compose** | Un fichero (`docker-compose.yml`) que describe los contenedores del proyecto | La receta |

## Por qué lo necesitamos

PostgreSQL es un programa servidor aparte (no una librería de Python: no va en el venv). Con Docker se instala **sin ensuciar Windows**, se borra sin dejar rastro y es **el mismo Postgres que en producción**.

## Cómo funciona

```
┌──────── venv ────────┐            ┌─────────── Docker ────────────┐
│ Kompai (FastAPI)     │  puerto    │ contenedor db (postgres:17)   │
│  └─ asyncpg (driver) ┼──5432────► │   datos ──► volumen           │
└──────────────────────┘            │             kompai-pgdata     │
                                    └───────────────────────────────┘
```

```powershell
docker compose up -d      # crear/arrancar (-d: en segundo plano)
docker compose ps         # ¿está en marcha? (healthy = listo)
docker compose stop       # parar (el contenedor sigue existiendo)
docker compose down       # borrar el contenedor (los DATOS siguen en el volumen)
docker compose down -v    # ⚠️ borrar también el volumen: se pierden todas las tareas
```

- El **contenedor es desechable**; los **datos están en el volumen**. Por eso `down` + `up` no pierde nada.
- `docker/init-test-db.sql` se ejecuta **solo la primera vez** que se crea el volumen: crea la base `kompai_test`.

## Dónde está en Kompai

- `docker-compose.yml`: servicio `db`, puerto **solo en `127.0.0.1`** (no visible desde la red), volumen `kompai-pgdata`.
- Las credenciales salen del `.env` (`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`).

## Errores típicos

- **Docker Desktop cerrado:** `docker compose up` falla y la app no arranca ("¿Está Docker Desktop abierto…?").
- **`env_file: .env`** en el compose: pasaría **todos** los secretos del `.env` (OpenAI, WhatsApp) al contenedor. Usamos `environment:` con solo las tres variables de Postgres.
- **Publicar el puerto como `"5432:5432"`:** lo abre a toda la red local. Usamos `"127.0.0.1:5432:5432"`.
- **Cambiar `POSTGRES_PASSWORD` con el volumen ya creado:** no tiene efecto (solo se usa al crear la base la primera vez).
