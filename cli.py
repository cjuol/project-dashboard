#!/usr/bin/env python3
"""Project Dashboard CLI. Talks to API via HTTP."""
import os
import sys
from datetime import datetime

import click
import requests

BASE_URL = os.getenv("DASHBOARD_URL", "http://localhost:8000").rstrip("/")
DATETIME_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%H:%M")


def _die(msg: str, code: int = 1) -> None:
    click.echo(f"error: {msg}", err=True)
    sys.exit(code)


def _request(method: str, path: str, **kwargs) -> dict | list | None:
    url = f"{BASE_URL}{path}"
    try:
        response = requests.request(method, url, timeout=10, **kwargs)
    except requests.RequestException as exc:
        _die(f"cannot reach {url}: {exc}")
    if not response.ok:
        detail = response.text
        try:
            detail = response.json().get("detail", detail)
        except ValueError:
            pass
        _die(f"{response.status_code} {method} {path}: {detail}")
    if response.status_code == 204 or not response.content:
        return None
    return response.json()


def _resolve_project_id(value: str) -> int:
    if value.isdigit():
        return int(value)
    projects = _request("GET", "/api/projects") or []
    for project in projects:
        if project["name"] == value:
            return project["id"]
    _die(f"project '{value}' not found")


def _parse_datetime(value: str) -> str:
    for fmt in DATETIME_FORMATS:
        try:
            parsed = datetime.strptime(value, fmt)
        except ValueError:
            continue
        if fmt == "%H:%M":
            today = datetime.now().date()
            parsed = datetime.combine(today, parsed.time())
        return parsed.isoformat()
    _die(f"invalid datetime '{value}' (expected 'YYYY-MM-DD HH:MM' or 'HH:MM')")


def _fmt_minutes(minutes: int | None) -> str:
    if minutes is None:
        return "--:--"
    hours, mins = divmod(minutes, 60)
    return f"{hours:02d}:{mins:02d}"


@click.group(help="Project Dashboard CLI")
def cli() -> None:
    pass


@cli.command(help="Start a work session")
@click.option("--project", "project", required=True, help="Project name or id")
@click.option("--task", required=True, help="Task description")
@click.option("--note", default=None, help="Optional note")
def start(project: str, task: str, note: str | None) -> None:
    project_id = _resolve_project_id(project)
    payload = {"task": task}
    if note:
        payload["note"] = note
    entry = _request("POST", f"/api/projects/{project_id}/entries/start", json=payload)
    click.echo(f"started #{entry['id']} · {entry['task']} @ {entry['start_time']}")


@cli.command(help="Stop active session")
@click.option("--note", default=None, help="Optional note")
def stop(note: str | None) -> None:
    payload = {"note": note} if note else {}
    entry = _request("POST", "/api/entries/active/stop", json=payload)
    click.echo(
        f"stopped #{entry['id']} · {entry['task']} · {_fmt_minutes(entry['duration'])}"
    )


@cli.command(help="Log a completed entry manually")
@click.option("--project", "project", required=True, help="Project name or id")
@click.option("--task", required=True, help="Task description")
@click.option("--start", "start_", required=True, help="Start datetime")
@click.option("--end", "end_", required=True, help="End datetime")
@click.option("--note", default=None, help="Optional note")
def log(
    project: str, task: str, start_: str, end_: str, note: str | None
) -> None:
    project_id = _resolve_project_id(project)
    payload = {
        "task": task,
        "start_time": _parse_datetime(start_),
        "end_time": _parse_datetime(end_),
    }
    if note:
        payload["note"] = note
    entry = _request("POST", f"/api/projects/{project_id}/entries", json=payload)
    click.echo(
        f"logged #{entry['id']} · {entry['task']} · {_fmt_minutes(entry['duration'])}"
    )


@cli.command(help="Show current status")
def status() -> None:
    active = _request("GET", "/api/entries/active")
    overview = _request("GET", "/api/stats/overview") or {}
    if active:
        click.echo(
            f"active: #{active['id']} · {active['task']} "
            f"(project {active['project_id']}) since {active['start_time']}"
        )
    else:
        click.echo("active: none")
    click.echo(
        f"today: {_fmt_minutes(overview.get('today_minutes', 0))}  "
        f"week: {_fmt_minutes(overview.get('week_minutes', 0))}  "
        f"month: {_fmt_minutes(overview.get('month_minutes', 0))}"
    )


@cli.command(help="List projects")
@click.option(
    "--status",
    "status_filter",
    type=click.Choice(["active", "paused", "archived"]),
    default=None,
)
def projects(status_filter: str | None) -> None:
    params = {"status": status_filter} if status_filter else None
    data = _request("GET", "/api/projects", params=params) or []
    if not data:
        click.echo("(no projects)")
        return
    for project in data:
        click.echo(
            f"{project['id']:>3}  {project['status']:<9}  "
            f"{project['name']}  —  {project.get('stack') or ''}"
        )


@cli.command("add-project", help="Create a project")
@click.option("--name", required=True)
@click.option("--description", default=None)
@click.option("--stack", default=None)
@click.option("--repo-url", "repo_url", default=None)
def add_project(
    name: str, description: str | None, stack: str | None, repo_url: str | None
) -> None:
    payload = {"name": name}
    if description:
        payload["description"] = description
    if stack:
        payload["stack"] = stack
    if repo_url:
        payload["repo_url"] = repo_url
    project = _request("POST", "/api/projects", json=payload)
    click.echo(f"created #{project['id']} · {project['name']}")


if __name__ == "__main__":
    cli()
