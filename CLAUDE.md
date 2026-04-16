# Project Dashboard — Time Tracking Protocol

Self-hosting: work on this repo is logged via its own CLI.

## Protocol for Claude

### Start a session
When beginning substantive work (non-trivial implementation, refactor, debugging ≥5min), run:

```bash
./.venv/bin/python cli.py start --project project-dashboard --task "<concise imperative, <60 chars>"
```

Examples:
- `start --task "Implement stats overview endpoint"`
- `start --task "Restyle UI to Nothing design"`

### Stop the session
When work concludes (feature done, user signals end, conversation wrap-up), run:

```bash
./.venv/bin/python cli.py stop --note "<short summary of outcome>"
```

### Rules

- **Multiple active sessions allowed.** Each `start` opens a new timer without blocking others. Inspect all with `cli.py status`. Stop the latest with `cli.py stop`, or a specific one with `cli.py stop --id <N>`.
- **Skip for trivial work.** Don't track single-command changes, quick questions, typo fixes.
- **Re-start on topic change.** If the session shifts to a substantially different task, stop + start fresh.
- **API dependency.** Requires the API reachable at `$DASHBOARD_URL` (default `http://localhost:8084` for local PROD container, or `https://dashboard.cjuol.es` for remote). If unreachable, warn the user and skip tracking — don't retry silently.
- **Don't announce tracking.** Just run it. No need to tell the user "I started the timer" unless they ask.

## Working on other projects

If this CLI is invoked from another repo, pass `--project <that-project-name>` and the dashboard will log it under that project (create it first via `cli.py add-project` if needed).
