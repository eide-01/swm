"""List and attach to managed sessions on the dedicated remote tmux socket.

A session is managed only when its full identifier and mode metadata match its
stable name for the configured root. Sessions absent from discovery remain
visible and attachable; unrelated or malformed sessions are ignored.
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass

from .config import Config, valid_agent
from .contexts import Context
from .errors import InvalidContextError, SSHError
from .multiplexer import session_name
from .ssh import run_ssh, run_ssh_interactive


class SessionMode(str):
    """Validated shell or agent mode; arbitrary safe executable names are supported."""

    def __new__(cls, value: str):
        if value != "shell" and not valid_agent(value):
            raise ValueError("Invalid session mode")
        return super().__new__(cls, value)

    @property
    def value(self) -> str:
        return str(self)


SessionMode.SHELL = SessionMode("shell")
SessionMode.OPENCODE = SessionMode("opencode")
SessionMode.PI = SessionMode("pi")
SessionMode.CODEX = SessionMode("codex")
SessionMode.CLAUDE = SessionMode("claude")


@dataclass(frozen=True)
class SessionInfo:
    identifier: str
    mode: SessionMode
    attached: bool


# Suppress only tmux's two known diagnostics for a missing server/socket.
# Other failures (including missing tmux, permissions and SSH failures) survive.
_LIST = r'''set -eu
command -v tmux >/dev/null 2>&1 || { echo "tmux is required on the workspace source." >&2; exit 127; }
err=$(mktemp)
trap 'rm -f "$err"' EXIT HUP INT TERM
if tmux -L swm list-sessions -F '#{session_name}	#{@swm_identifier}	#{@swm_mode}	#{session_attached}' 2>"$err"; then
    exit 0
else
    status=$?
    detail=$(cat "$err")
    case "$detail" in
        "no server running on "*) exit 0 ;;
        "error connecting to "*" (No such file or directory)") exit 0 ;;
    esac
    printf '%s\n' "$detail" >&2
    exit "$status"
fi
'''


def list_sessions(config: Config) -> list[SessionInfo]:
    """Return managed sessions, including those no longer in discovery."""
    output = run_ssh(config, shlex.join(["sh", "-c", _LIST])).stdout
    sessions: list[SessionInfo] = []
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) != 4:
            continue
        name, identifier, mode_text, attached = parts
        try:
            mode = SessionMode(mode_text)
            context = (Context.from_path(identifier, config.root, config.allowed_domains) if identifier.startswith("/")
                       else Context.from_identifier(identifier, config.root, config.allowed_domains))
            if context.identifier != identifier:
                continue
        except (ValueError, InvalidContextError):
            continue
        if not attached.isascii() or not attached.isdecimal() or name != session_name(context, agent=mode.value):
            continue
        sessions.append(SessionInfo(identifier, mode, int(attached) > 0))
    return sessions


_ATTACH = r'''set -eu
session=$1
identifier=$2
mode=$3
command -v tmux >/dev/null 2>&1 || { echo "tmux is required on the workspace source." >&2; exit 127; }
metadata=$(tmux -L swm display-message -p -t "=$session:" '#{@swm_identifier} #{@swm_mode}') || {
    echo "Managed tmux session not found: $identifier ($mode)." >&2
    exit 1
}
if [ "$metadata" != "$identifier $mode" ]; then
    echo "Managed tmux session not found: $identifier ($mode)." >&2
    exit 1
fi
exec tmux -L swm attach-session -t "=$session"
'''


def attach_session(config: Config, identifier: str, mode: SessionMode | str = SessionMode.SHELL) -> int:
    """Attach exactly to an existing managed session without creating one."""
    mode = SessionMode(mode)
    context = (Context.from_path(identifier, config.root, config.allowed_domains) if identifier.startswith("/")
               else Context.from_identifier(identifier, config.root, config.allowed_domains))
    if context.identifier != identifier:
        raise InvalidContextError("Invalid manual session identifier.")
    name = session_name(context, agent=mode.value)
    command = shlex.join(["sh", "-c", _ATTACH, "swm-attach", name, identifier, mode.value])
    status = run_ssh_interactive(config, command)
    if status:
        transport = "tmux" if config.type == "local" else "SSH/tmux"
        raise SSHError(f"Unable to attach to session {identifier} ({mode.value}); {transport} exited with status {status}.")
    return status
