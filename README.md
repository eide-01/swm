# D11 Workspace Manager

A minimal Python CLI and terminal UI for selecting remote directories, opening persistent remote tmux shells, or starting OpenCode on the server. It is a launcher only: it does not administer infrastructure, Docker, deployments, backups, or remote Git repositories.

## Remote layout

- Repository: `~/Desktop/d11-workspace-manager`
- Local configuration: `~/.config/d11-workspace-manager/config.toml`
- Remote root: `/srv`

The selectable directories are `/srv`, the configured domains `/srv/infra`, `/srv/projects`, `/srv/lab`, and their direct child directories. Discovery is limited to depth 2, never scans inside a selected directory, and has no persistent cache.

## Requirements

The local machine needs Ubuntu 26.04 amd64, Python 3.14, an OpenSSH client, and the `.deb` package. Install tmux on the remote server (not on the client):

```bash
ssh d11-server
sudo apt install tmux
```

OpenCode must also be installed on the remote server and available in its interactive shell if you use the OpenCode command. The package includes the application's Python dependencies in an isolated virtual environment under `/opt/d11-workspace-manager`.

Configure SSH access first (keys and, optionally, an alias in `~/.ssh/config`), then verify it with a command such as `ssh d11-server`. SSH sessions use encrypted keepalives every 30 seconds and end after three unanswered probes (about 90 seconds).

## Install the Ubuntu package

GitHub Actions builds an Ubuntu 26.04 amd64 `.deb` on every push to `main` (including merges) and runs the test suite before packaging. The package is available as the `d11-workspace-manager-deb` artifact on the successful workflow run. It is not published to an APT repository.

Download the artifact, then install it:

```bash
sudo apt install ./d11-workspace-manager_0.2.0_amd64.deb
d11 --help
```

To remove the package later, run `sudo apt remove d11-workspace-manager`. Your personal configuration is not removed and remains at `~/.config/d11-workspace-manager/config.toml`.

## Local development

```bash
cd ~/Desktop/d11-workspace-manager
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
pytest
```

## Configuration

Create the per-user configuration if it does not already exist:

```bash
mkdir -p ~/.config/d11-workspace-manager
cp config.example.toml ~/.config/d11-workspace-manager/config.toml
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
exclude = [] # domain/directory identifiers
```

If you already have a configuration, set `server.root` to `/srv` and `domains.allowed` to `infra`, `projects`, and `lab`. Rename any `infrastructure/...` exclusions to `infra/...` as needed. The example file never overwrites your existing configuration.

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
d11 open projects/client-a -n 3
d11 open projects/client-a -n 3 --layout windows
d11 opencode projects/client-a
d11 opencode projects/client-a -n 2
d11 inspect projects/client-a
d11 tui
d11 --debug list
```

`list` and `refresh` always perform a new scan. `list --json` returns a domain/path-sorted array of `{domain, name, relative_path, remote_path}` objects with stable key ordering. The root has an empty domain and relative path `.`. `open` without an identifier uses numbered prompts.

`inspect` reports only whether the directory is accessible and whether it contains Compose files or a `.git` directory. It does not read file contents, `.env` files, secrets, databases, or runtime directories.

## Persistent remote terminals

Each selected remote path has a stable tmux session for shells and a separate one for OpenCode. The tmux server runs on the remote host using the dedicated `d11-workspace` socket; it is not tied to the local SSH client.

- `d11 open projects/client-a` opens or resumes the shell session.
- `d11 open projects/client-a -n 2` opens or resumes with at least two split panes.
- `d11 open projects/client-a -n 3 --layout windows` opens or resumes with at least three tmux windows (tabs).
- `d11 opencode projects/client-a -n 3` starts/resumes OpenCode with two additional shell panes in the same project.
- A repeat launch reuses the session; requesting fewer terminals never closes existing ones. Pane mode adds missing panes in the currently selected window; window mode adds missing windows. New terminals start in the selected remote directory.

With the default tmux key bindings:

| Action | Keys |
| --- | --- |
| Detach and leave the remote processes running | Ctrl+b, then d |
| Switch panes | Ctrl+b, then an arrow key |
| Switch windows | Ctrl+b, then n / p |
| List windows | Ctrl+b, then w |

Re-run the same launch command after detaching or after an SSH/network interruption. You can also inspect the managed sessions from an SSH shell with `tmux -L d11-workspace list-sessions`. To end a terminal, run `exit` (or quit OpenCode); when the last pane exits, its session ends. Sessions do not survive a remote reboot, tmux server termination or deliberate closing of all their panes.

## Terminal UI

When discovery completes, focus is on the directory list. Use the up/down arrows to select an entry, `Enter` to open its remote shell, or `Space` to start OpenCode. With the directory list focused, press `2` or `3` to open that many shell panes. Press `Tab` to switch between the list and text search. With the list focused, press `i` to show directory info, `r` to refresh, or `q` to quit; in the search field, these letters are ordinary text. Use the left/right arrows to cycle through `All` and the configured domains. Shell and OpenCode handoffs close the TUI before SSH takes over the terminal.

## Security and scope

Accepted identifiers are `.`, `domain`, and `domain/directory`. Absolute paths, empty components, embedded `.` or `..`, path traversal, extra separators, and control characters are rejected. Only currently discovered directories can be selected. OpenSSH receives argument lists without `shell=True`; paths in remote shell commands are safely quoted. The program does not print credentials or read `.env` files.

External graphical terminal windows, Docker, deployment, backups, registries, caching, daemons, remote project Git management, and server administration are out of scope.

## Tests

```bash
pytest
```

Unit tests mock OpenSSH and do not require a real server. When tmux is installed locally, integration tests use an isolated temporary socket to verify session reuse and pane/window counts; otherwise those tests are skipped. Textual rendering and interaction are also tested without connecting to SSH.

## Repository

The repository is `git@github.com:eide-01/d11-workspace-manager.git`. The active development branch is `develop`; changes are merged into `main` for the Ubuntu package workflow.
