# D11 Workspace Manager

A minimal Python CLI and terminal UI for selecting a remote D11 context, opening an SSH login shell, or starting OpenCode on the server. It is a launcher only: it does not administer infrastructure, Docker, deployments, backups, or remote Git repositories.

## Paths

- Repository: `~/d11/d11-workspace-manager`
- Local configuration: `~/.config/d11-workspace-manager/config.toml`
- Expected pipx launcher: `~/.local/bin/d11`
- Remote root: `/srv`

The selectable directories are `/srv`, the configured domains `/srv/infra`, `/srv/projects`, `/srv/lab`, and their direct child directories. Discovery is limited to depth 2, never scans inside a context directory, and has no persistent cache.

## Requirements

Python 3.10 or later, an OpenSSH client configured for the server, and `pipx` for the operational installation are required. OpenCode must be installed on the server and available in the remote interactive shell. Runtime dependencies are [Typer](https://typer.tiangolo.com/) and [Textual](https://textual.textualize.io/); `pytest` is used for tests. Python 3.10 also installs `tomli` automatically.

Configure SSH access first (keys and, optionally, an alias in `~/.ssh/config`), then verify it with a command such as `ssh d11-server`. Every D11 connection uses OpenSSH; terminal and OpenCode sessions send an encrypted keepalive every 30 seconds and end after three unanswered probes (about 90 seconds), preventing silent disconnects on idle networks.

## Installation and configuration

Local development setup:

```bash
mkdir -p ~/d11
cd ~/d11
git clone git@github.com:michelediss/d11-workspace-manager.git
cd d11-workspace-manager
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
pytest
```

Editable operational installation:

```bash
cd ~/d11/d11-workspace-manager
pipx install --editable .
```

If it is already installed, use `pipx reinstall d11-workspace-manager` (or the equivalent available pipx command), without creating a launcher manually. Verify the installation with:

```bash
pipx list
command -v d11
d11 --help
```

`command -v d11` should resolve to `~/.local/bin/d11`. If that directory is not in `PATH`, run `pipx ensurepath` and open a new shell, or update your shell configuration deliberately.

Create the local configuration only when it does not already exist:

```bash
mkdir -p ~/.config/d11-workspace-manager
cp ~/d11/d11-workspace-manager/config.example.toml ~/.config/d11-workspace-manager/config.toml
chmod 600 ~/.config/d11-workspace-manager/config.toml
```

Example TOML configuration:

```toml
[server]
host = "d11-server"
user = "miche"
root = "/srv"

[domains]
allowed = ["infra", "projects", "lab"]

[discovery]
exclude = [] # domain/context identifiers
```

If you already have a local configuration, update its `server.root` and `domains.allowed` values as above, and rename any `infrastructure/...` exclusions to `infra/...` where appropriate. The example file does not overwrite your existing configuration.

Use `--config` to select another configuration file, for example:

```bash
d11 --config /tmp/d11.toml list
```

## Commands

```text
d11 list
d11 list --json
d11 refresh
d11 open
d11 open .
d11 open lab
d11 open infra/nocodb
d11 opencode projects/client-a
d11 inspect projects/client-a
d11 tui
d11 --debug list
```

`list` and `refresh` always perform a new scan. `list --json` produces a domain/path-sorted array of `{domain, name, relative_path, remote_path}` objects with stable key ordering; the root has an empty domain and relative path `.`. `open` without an identifier uses numbered prompts for domain, context, and action.

`inspect` performs first-level checks only: accessibility, Compose files, `.git`, `package.json`, and `pyproject.toml`. It does not read file contents, `.env` files, secrets, databases, or runtime directories.

`d11 tui` starts the Textual terminal user interface. As soon as discovery completes, focus is on the context list: use the up/down arrows to select a workspace, `Enter` to open its remote shell, or `Space` to start OpenCode immediately. Press `Tab` to switch between the list and the text search. With the list focused, press `i` to inspect the selected directory, `r` to refresh, or `q` to quit; in the search field these letters are ordinary text. The domain filter is a navbar: use the left/right arrows at any time to cycle through `Tutti` and the configured domains. Shell and OpenCode handoffs close the TUI immediately, then the selected SSH session takes over the current terminal. When that session ends, the terminal returns to its normal shell and the TUI does not reopen.

## Security and MVP limits

Accepted identifiers are `.` (the configured root), `domain`, and `domain/context`. Absolute paths, empty components, embedded `.` or `..`, path traversal, extra separators, and control characters are rejected centrally. Only currently discovered directories are selectable. OpenSSH receives argument lists without `shell=True`; paths included in remote shell commands are safely quoted. The program does not print credentials or read `.env` files.

Terminal windows, Docker, deployment, backups, registries/caching, daemons, remote project Git management, and any server-side modifications remain out of scope. The Textual UI reuses the `config`, `contexts`, `discovery`, `inspection`, `ssh`, and `launcher` core modules.

## Tests

```bash
pytest
```

Unit tests mock OpenSSH and do not require a real server. Textual rendering and interaction are also covered without connecting to SSH. GitHub Actions runs the test suite and builds an Ubuntu package on pushes to `main`.

## Ubuntu package

GitHub Actions builds an Ubuntu 24.04 amd64 `.deb` on every push to `main` (including merges) and runs the test suite before packaging. The package includes the application and its Python dependencies in an isolated virtual environment under `/opt/d11-workspace-manager`; it depends on the system Python 3.12 and OpenSSH client. Download the `d11-workspace-manager-deb` artifact from the successful workflow run, then install it with `sudo apt install ./d11-workspace-manager_*.deb`. The package is not published to an APT repository. Your per-user configuration remains at `~/.config/d11-workspace-manager/config.toml`.

## GitHub

The repository remote is `git@github.com:michelediss/d11-workspace-manager.git` on the `master` branch. Pushes are never performed automatically.
