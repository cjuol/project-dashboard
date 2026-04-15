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

- **One active session at a time.** CLI returns 409 if one exists — inspect with `cli.py status` and stop it before starting a new one.
- **Skip for trivial work.** Don't track single-command changes, quick questions, typo fixes.
- **Re-start on topic change.** If the session shifts to a substantially different task, stop + start fresh.
- **API dependency.** Requires container running at `http://localhost:8000`. If unreachable, warn the user and skip tracking — don't retry silently.
- **Don't announce tracking.** Just run it. No need to tell the user "I started the timer" unless they ask.

## Working on other projects

If this CLI is invoked from another repo, pass `--project <that-project-name>` and the dashboard will log it under that project (create it first via `cli.py add-project` if needed).
