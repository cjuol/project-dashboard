# Dashboard de Proyectos

Registro auto-hospedado de tiempo por proyecto con panel web y CLI. Rastrea sesiones por tarea, calcula estadísticas (hoy, semana, mes) y funciona en móvil.

**Slug:** project-dashboard
**Stack:** Python, FastAPI, SQLite, Jinja2, Alpine.js, Tailwind CSS

## Características

- Seguimiento de sesiones con tarea, categoría (10 valores) + estimación opcional
- Panel con totales del día, semana y mes
- Página por proyecto con tareas principales y entradas
- Pestaña **KPIs** con 4 bloques (productividad, salud, estimación, patrones)
- Dashboard overview con 4 tiles: foco, racha, inactivos, heatmap 7d
- Edición y borrado de proyectos y entradas desde la UI
- Diseño mobile-first con tema claro/oscuro
- CLI para iniciar y detener sesiones desde la terminal (con `--category` y `--estimate`)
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
- `GET /kpis` — pestaña de analítica
- `POST /api/projects` — crear proyecto
- `PUT /api/projects/{id}` — actualizar proyecto
- `DELETE /api/projects/{id}` — borrar proyecto (y sus entradas)
- `POST /api/projects/{id}/entries/start` — iniciar sesión
- `POST /api/entries/active/stop` — detener sesión activa
- `GET /health` — comprobación

### KPIs (JSON)

Todos scoped al usuario autenticado (cookie de sesión o `X-API-Token`).

- `GET /api/kpis/productivity?project_id&from&to` — 3 buckets (abandoned/regular/focus) sumando 1.0, mejor hora, distribución horaria + per-hour
- `GET /api/kpis/projects-health` — uno por proyecto, sort por inactividad asc, status active/warming/stale
- `GET /api/kpis/estimation?project_id&from&to` — medias por categoría, top 5 tareas, precisión de estimaciones (por categoría con ≥3 muestras)
- `GET /api/kpis/patterns?project_id&from&to` — heatmap 7×24, streaks (actual + máximo histórico, DST-safe), mediana de gap por proyecto capada a 168h

## Migración y rollback KPIs

La migración que añade `category` + `estimated_minutes` corre automáticamente al boot (via `app/migrations.py`). Idempotente — detecta columnas ya presentes y sale sin cambios.

Ejecución manual dentro del contenedor:

```bash
docker compose exec dashboard python scripts/migrate_add_kpis_fields.py
```

Rollback con backup de tabla (mantiene `time_entries_backup_<ts>`):

```bash
docker compose exec dashboard python scripts/rollback_kpis_fields.py --yes
```

## Seed de datos para KPIs

Script de desarrollo para rellenar la BBDD con datos realistas (5 proyectos, distribución por hora/weekday/categoría, 30% con estimación):

```bash
docker compose exec dashboard python scripts/seed_kpis.py --reset --days 900 --seed 42
```

`--reset` borra solo los 5 proyectos del seed (cascade), no toca otros. `--seed N` fija el RNG para reproducibilidad.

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

Target de cobertura: ≥80% en `app/kpis/`. Actualmente ~95% (calculators + schemas + service + router a 100%; queries + time_local + keywords en rango 85-90% por branches defensivos).
