from __future__ import annotations

from unittest.mock import MagicMock, patch

from click.testing import CliRunner

import cli as cli_module


def _fake_response(status: int, body):
    resp = MagicMock()
    resp.status_code = status
    resp.ok = 200 <= status < 300
    resp.content = b"{}" if body else b""
    resp.json = MagicMock(return_value=body or {})
    resp.text = ""
    return resp


def _fake_project_list(project_id=1, name="project-dashboard"):
    return [{"id": project_id, "name": name}]


def _fake_entry(extra=None):
    base = {
        "id": 1,
        "task": "smoke",
        "start_time": "2026-04-17T10:00:00",
        "duration": 30,
    }
    if extra:
        base.update(extra)
    return base


@patch("cli.requests.request")
def test_start_sends_category_and_estimate(req_mock):
    token_patcher = patch("cli._load_token", return_value="test-token")
    token_patcher.start()
    try:
        req_mock.side_effect = [
            _fake_response(200, _fake_project_list()),
            _fake_response(201, _fake_entry({"category": "backend"})),
        ]
        runner = CliRunner()
        result = runner.invoke(
            cli_module.cli,
            ["start", "--project", "project-dashboard", "--task", "build api",
             "--category", "backend", "--estimate", "90"],
        )
        assert result.exit_code == 0, result.output
        start_call = req_mock.call_args_list[1]
        posted = start_call.kwargs["json"]
        assert posted["task"] == "build api"
        assert posted["category"] == "backend"
        assert posted["estimated_minutes"] == 90
    finally:
        token_patcher.stop()


@patch("cli.requests.request")
def test_start_defaults_to_other_and_no_estimate(req_mock):
    token_patcher = patch("cli._load_token", return_value="test-token")
    token_patcher.start()
    try:
        req_mock.side_effect = [
            _fake_response(200, _fake_project_list()),
            _fake_response(201, _fake_entry({"category": "other"})),
        ]
        runner = CliRunner()
        result = runner.invoke(
            cli_module.cli,
            ["start", "--project", "project-dashboard", "--task", "poke"],
        )
        assert result.exit_code == 0, result.output
        posted = req_mock.call_args_list[1].kwargs["json"]
        assert posted["category"] == "other"
        assert "estimated_minutes" not in posted
    finally:
        token_patcher.stop()


def test_start_rejects_invalid_category():
    runner = CliRunner()
    result = runner.invoke(
        cli_module.cli,
        ["start", "--project", "x", "--task", "y", "--category", "bogus"],
    )
    assert result.exit_code == 2, result.output
    assert "bogus" in result.output.lower() or "invalid" in result.output.lower()


@patch("cli.requests.request")
def test_log_sends_category_and_estimate(req_mock):
    token_patcher = patch("cli._load_token", return_value="test-token")
    token_patcher.start()
    try:
        req_mock.side_effect = [
            _fake_response(200, _fake_project_list()),
            _fake_response(201, _fake_entry({"category": "testing"})),
        ]
        runner = CliRunner()
        result = runner.invoke(
            cli_module.cli,
            [
                "log",
                "--project", "project-dashboard",
                "--task", "write tests",
                "--start", "2026-04-17 10:00",
                "--end", "2026-04-17 11:30",
                "--category", "testing",
                "--estimate", "60",
            ],
        )
        assert result.exit_code == 0, result.output
        posted = req_mock.call_args_list[1].kwargs["json"]
        assert posted["category"] == "testing"
        assert posted["estimated_minutes"] == 60
    finally:
        token_patcher.stop()
