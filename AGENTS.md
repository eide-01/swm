# Agent guidance

## Read first

- [README.md](README.md): installation, configuration, commands and user-facing behavior.
- [PRODUCT.md](PRODUCT.md): product purpose, users, constraints and priorities.
- [DESIGN.md](DESIGN.md): the existing terminal interface and visual conventions.
- [GIT.md](GIT.md): branching, pull requests, CI, tags, releases and the current migration.

## Project map

SWM is a Python application with a Typer CLI and a Textual terminal UI. Source is under `src/swm/`; tests are under `tests/`. The CLI, TUI and session launcher share the same application logic.

- `config.py`, `contexts.py`, `discovery.py`: validated source configuration and directory discovery.
- `ssh.py`, `multiplexer.py`, `sessions.py`, `launcher.py`: source execution and persistent tmux sessions.
- `inspection.py`, `system_status.py`: directory inspection and source status.
- `cli.py`, `tui.py`, `tui_sessions.py`, `tui_shortcuts.py`: user interfaces.
- `.github/workflows/` and `.github/scripts/`: CI, release packaging and tag validation.

## Working principles

- Inspect the implementation and relevant tests before changing behavior. Preserve existing CLI, configuration and session compatibility unless a change is explicitly requested.
- Preserve keyboard accessibility, focus and selection state, responsive terminal layouts, and the shared business logic behind both interfaces.
- Never run commands against a user's configured SSH host, tmux server, configuration or workspace as part of routine tests. Use mocks or isolated temporary resources.
- Do not commit credentials, private hostnames, real usernames, private paths, personal configuration, logs or other sensitive information. Use clearly fictional examples.
- Do not install packages, create tags or releases, push, merge, delete branches, rewrite history or change repository settings unless requested. Follow [GIT.md](GIT.md) and report limitations.
- Update documentation and tests with behavior changes. Do not describe a proposed or unverified deployment as complete.

## Verification

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
python -m pytest -ra
```

Run targeted tests while iterating and the full suite when practical. Some integration tests require local tools and may skip when prerequisites are unavailable; report skips and untested behavior. For TUI changes, exercise keyboard focus and both narrow and wide terminal sizes.
