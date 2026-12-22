"""Use discovered contexts to safely launch persistent remote tmux sessions."""

from __future__ import annotations

from .config import Config
from .contexts import Context
from .errors import ContextNotFoundError, SSHError
from .multiplexer import Layout, build_tmux_command
from .ssh import directory_accessible, run_ssh_interactive


def require_context(identifier: str, contexts: list[Context]) -> Context:
    """Return the currently discovered context or fail closed."""
    for context in contexts:
        if context.identifier == identifier:
            return context
    raise ContextNotFoundError(f"Context not found in the current discovery results: {identifier}")


def _launch(config: Config, context: Context, terminals: int, layout: Layout, *, agent: str | None) -> int:
    if not directory_accessible(config, context.remote_path):
        location = "Local" if config.type == "local" else "Remote"
        raise SSHError(f"{location} directory is not accessible: {context.identifier}")
    command = build_tmux_command(context, terminals=terminals, layout=layout, agent=agent, pane_rows=config.pane_rows)
    status = run_ssh_interactive(config, command)
    if status != 0:
        location = "Local" if config.type == "local" else "Remote"
        raise SSHError(f"{location} tmux connection ended with status {status}. Run the same command to reconnect.")
    return status


def open_shell(config: Config, context: Context, *, terminals: int = 1, layout: Layout = Layout.PANES) -> int:
    return _launch(config, context, terminals, layout, agent=None)


def launch_opencode(config: Config, context: Context, *, terminals: int = 1, layout: Layout = Layout.PANES) -> int:
    return _launch(config, context, terminals, layout, agent="opencode")


def launch_agent(config: Config, context: Context, *, terminals: int = 1, layout: Layout = Layout.PANES) -> int:
    """Launch or resume the configured agent in its own session."""
    return _launch(config, context, terminals, layout, agent=config.agent)
