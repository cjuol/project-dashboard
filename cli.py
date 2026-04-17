#!/usr/bin/env python3
"""Project Dashboard CLI. Talks to API via HTTP."""
import getpass
import os
import sys
from datetime import datetime
from pathlib import Path

import click
import requests

BASE_URL = os.getenv("DASHBOARD_URL", "http://localhost:8000").rstrip("/")
DATETIME_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%H:%M")

CATEGORIES = (
    "backend", "frontend", "debug", "docs", "testing",
    "meetings", "research", "devops", "refactor", "other",
)

CONFIG_DIR = Path(
    os.getenv("DASHBOARD_CONFIG_DIR")
    or (Path.home() / ".config" / "project-dashboard")
)
TOKEN_PATH = CONFIG_DIR / "token"


def _die(msg: str, code: int = 1) -> None:
    click.echo(f"error: {msg}", err=True)
    sys.exit(code)


def _load_token() -> str | None:
    env = os.getenv("DASHBOARD_TOKEN")
    if env:
        return env.strip()
    if TOKEN_PATH.exists():
        return TOKEN_PATH.read_text().strip() or None
    return None


def _save_token(token: str) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(token + "\n")
    try:
        os.chmod(TOKEN_PATH, 0o600)
    except OSError:
        pass


def _request(method: str, path: str, *, auth: bool = True, **kwargs) -> dict | list | None:
    url = f"{BASE_URL}{path}"
    headers = kwargs.pop("headers", {}) or {}
    if auth:
        token = _load_token()
        if not token:
            _die("not logged in. Run: cli.py login")
        headers["X-API-Token"] = token
    try:
        response = requests.request(method, url, timeout=10, headers=headers, **kwargs)
    except requests.RequestException as exc:
        _die(f"cannot reach {url}: {exc}")
    if response.status_code == 401:
        _die("unauthorized. Token invalid or expired. Run: cli.py login")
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


@cli.command(help="Log in and save API token locally")
@click.option("--username", prompt=True)
@click.option("--password", default=None, help="If omitted, prompts securely")
def login(username: str, password: str | None) -> None:
    if password is None:
        password = getpass.getpass("Password: ")
    data = _request(
        "POST", "/api/auth/login",
        auth=False,
        json={"username": username, "password": password},
    )
    _save_token(data["api_token"])
    admin = " (admin)" if data.get("is_admin") else ""
    click.echo(f"logged in as {data['username']}{admin}. Token saved to {TOKEN_PATH}")


@cli.command(help="Forget saved token")
def logout() -> None:
    if TOKEN_PATH.exists():
        TOKEN_PATH.unlink()
    click.echo("logged out")


@cli.command(help="Show current authenticated user")
def whoami() -> None:
    data = _request("GET", "/api/auth/me")
    admin = " (admin)" if data.get("is_admin") else ""
    click.echo(f"{data['username']}{admin} · {data.get('email') or '—'}")


@cli.command(help="Start a work session")
@click.option("--project", "project", required=True, help="Project name or id")
@click.option("--task", required=True, help="Task description")
@click.option("--note", default=None, help="Optional note")
@click.option(
    "--category", "-c",
    type=click.Choice(CATEGORIES),
    default="other",
    show_default=True,
    help="Category of work",
)
@click.option(
    "--estimate", "-e", "estimate",
    type=click.IntRange(min=0),
    default=None,
    help="Estimated minutes for this session",
)
def start(
    project: str, task: str, note: str | None,
    category: str, estimate: int | None,
) -> None:
    project_id = _resolve_project_id(project)
    payload: dict = {"task": task, "category": category}
    if note:
        payload["note"] = note
    if estimate is not None:
        payload["estimated_minutes"] = estimate
    entry = _request("POST", f"/api/projects/{project_id}/entries/start", json=payload)
    click.echo(f"started #{entry['id']} · {entry['task']} @ {entry['start_time']}")


@cli.command(help="Stop an active session (latest if --id omitted)")
@click.option("--id", "entry_id", type=int, default=None, help="Specific entry id")
@click.option("--note", default=None, help="Optional note")
def stop(entry_id: int | None, note: str | None) -> None:
    payload = {"note": note} if note else {}
    path = (
        f"/api/entries/{entry_id}/stop" if entry_id is not None
        else "/api/entries/active/stop"
    )
    entry = _request("POST", path, json=payload)
    click.echo(
        f"stopped #{entry['id']} · {entry['task']} · {_fmt_minutes(entry['duration'])}"
    )


@cli.command(help="Log a completed entry manually")
@click.option("--project", "project", required=True, help="Project name or id")
@click.option("--task", required=True, help="Task description")
@click.option("--start", "start_", required=True, help="Start datetime")
@click.option("--end", "end_", required=True, help="End datetime")
@click.option("--note", default=None, help="Optional note")
@click.option(
    "--category", "-c",
    type=click.Choice(CATEGORIES),
    default="other",
    show_default=True,
    help="Category of work",
)
@click.option(
    "--estimate", "-e", "estimate",
    type=click.IntRange(min=0),
    default=None,
    help="Estimated minutes for this entry",
)
def log(
    project: str, task: str, start_: str, end_: str, note: str | None,
    category: str, estimate: int | None,
) -> None:
    project_id = _resolve_project_id(project)
    payload: dict = {
        "task": task,
        "start_time": _parse_datetime(start_),
        "end_time": _parse_datetime(end_),
        "category": category,
    }
    if note:
        payload["note"] = note
    if estimate is not None:
        payload["estimated_minutes"] = estimate
    entry = _request("POST", f"/api/projects/{project_id}/entries", json=payload)
    click.echo(
        f"logged #{entry['id']} · {entry['task']} · {_fmt_minutes(entry['duration'])}"
    )


@cli.command(help="Show current status")
def status() -> None:
    actives = _request("GET", "/api/entries/active") or []
    overview = _request("GET", "/api/stats/overview") or {}
    if actives:
        click.echo(f"active: {len(actives)} session(s)")
        for a in actives:
            click.echo(
                f"  #{a['id']} · {a['task']} "
                f"(project {a['project_id']}) since {a['start_time']}"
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


@cli.command("add-user", help="Create a new user (admin only)")
@click.option("--username", required=True)
@click.option("--email", default=None)
@click.option("--password", default=None, help="Leave empty to auto-generate")
@click.option("--admin", "is_admin", is_flag=True, default=False)
def add_user(
    username: str, email: str | None, password: str | None, is_admin: bool
) -> None:
    payload = {"username": username, "is_admin": is_admin}
    if email:
        payload["email"] = email
    if password:
        payload["password"] = password
    data = _request("POST", "/api/users", json=payload)
    admin_tag = " (admin)" if data.get("is_admin") else ""
    click.echo(f"created #{data['id']} · {data['username']}{admin_tag}")
    click.echo(f"  password:  {data['password']}")
    click.echo(f"  api_token: {data['api_token']}")


@cli.command("users", help="List users (admin only)")
def list_users_cmd() -> None:
    data = _request("GET", "/api/users") or []
    if not data:
        click.echo("(no users)")
        return
    for u in data:
        admin = " (admin)" if u.get("is_admin") else ""
        click.echo(f"{u['id']:>3}  {u['username']}{admin}  —  {u.get('email') or '—'}")


@cli.command("reset-password", help="Reset a user's password (admin only)")
@click.option("--username", required=True)
@click.option("--password", default=None, help="Leave empty to auto-generate")
def reset_password_cmd(username: str, password: str | None) -> None:
    users = _request("GET", "/api/users") or []
    target = next((u for u in users if u["username"] == username), None)
    if target is None:
        _die(f"user '{username}' not found")
    payload = {"password": password} if password else {}
    data = _request("POST", f"/api/users/{target['id']}/reset-password", json=payload)
    click.echo(f"reset password for {data['username']}")
    click.echo(f"  password: {data['password']}")


@cli.command("remove-user", help="Delete a user and all their data (admin only)")
@click.option("--username", required=True)
@click.confirmation_option(prompt="Delete user and ALL their projects/entries?")
def remove_user(username: str) -> None:
    users = _request("GET", "/api/users") or []
    target = next((u for u in users if u["username"] == username), None)
    if target is None:
        _die(f"user '{username}' not found")
    _request("DELETE", f"/api/users/{target['id']}")
    click.echo(f"removed {username}")


if __name__ == "__main__":
    cli()
