# Dashboard de Proyectos

Registro auto-hospedado de tiempo por proyecto con panel web y CLI. Rastrea sesiones por tarea, calcula estadísticas (hoy, semana, mes) y funciona en móvil.

**Slug:** project-dashboard
**Stack:** Python, FastAPI, SQLite, Jinja2, Alpine.js, Tailwind CSS

## Características

- Seguimiento de sesiones con tarea + nota
- Panel con totales del día, semana y mes
- Página por proyecto con tareas principales y entradas
- Edición y borrado de proyectos y entradas desde la UI
- Diseño mobile-first con tema claro/oscuro
- CLI para iniciar y detener sesiones desde la terminal
- Persistencia en SQLite (volumen Docker)

## Arranque

Requiere Docker y Docker Compose.

```bash
docker compose up -d --build
```

La app queda en `http://localhost:8084`. La base de datos vive en `./data/dashboard.db`.

Instancia DEMO pública (opcional, reseteada cada 24h):

```bash
docker compose -f docker-compose.demo.yml up -d --build
```

Queda en `http://localhost:8085` con el user `demo` / `demo1234` precargado.

## Uso del CLI

El CLI usa el entorno virtual local:

```bash
./.venv/bin/python cli.py start --project project-dashboard --task "Descripción corta"
./.venv/bin/python cli.py stop --note "Resumen del resultado"
./.venv/bin/python cli.py status
```

Instalación de dependencias del CLI:

```bash
python -m venv .venv
./.venv/bin/pip install -r requirements-cli.txt
```

### Reglas

- Una sola sesión activa a la vez. Si ya hay una, el CLI devuelve `409` — detenla antes de iniciar otra.
- El CLI requiere la app corriendo en `http://localhost:8000`.
- Si se invoca desde otro repo, pasa `--project <slug>` (crea el proyecto antes con `add-project`).

## Endpoints principales

- `GET /` — panel
- `GET /projects/{id}` — página de proyecto
- `POST /api/projects` — crear proyecto
- `PUT /api/projects/{id}` — actualizar proyecto
- `DELETE /api/projects/{id}` — borrar proyecto (y sus entradas)
- `POST /api/projects/{id}/entries/start` — iniciar sesión
- `POST /api/entries/active/stop` — detener sesión activa
- `GET /health` — comprobación

## Sincronización con este README

Al arrancar, la app lee este archivo y actualiza el proyecto cuyo `name` coincide con el `Slug` indicado arriba, copiando `Stack` y la descripción (primer párrafo) a la BBDD. El slug es la clave estable — no se renombra automáticamente.

## Tests

Suite pytest local (in-memory SQLite, sin side effects de disco). Deps de desarrollo en `requirements-dev.txt` — no se incluyen en `requirements.txt` ni en la imagen Docker.

```bash
./.venv/bin/pip install -r requirements-dev.txt
./.venv/bin/pytest tests/ -v --durations=0
```

Con cobertura scoped al módulo KPIs (`app/kpis/`):

```bash
./.venv/bin/pytest tests/ --cov=app.kpis --cov-report=term-missing
```

Hasta que Block 1 cree `app/kpis/`, la cobertura reportará *"module not imported"* — esperado.
