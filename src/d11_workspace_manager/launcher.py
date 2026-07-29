"""Use discovered contexts to safely launch remote shells and Codex."""

from __future__ import annotations

import shlex

from .config import Config
from .contexts import Context
from .errors import CodexUnavailableError, ContextNotFoundError, SSHError
from .ssh import codex_available, directory_accessible, directory_exists, run_ssh_interactive


def require_context(identifier: str, contexts: list[Context]) -> Context:
    """Return the currently discovered context or fail closed."""
    for context in contexts:
        if context.identifier == identifier:
            return context
    raise ContextNotFoundError(f"Contesto non trovato nella discovery corrente: {identifier}")


def open_shell(config: Config, context: Context) -> int:
    if not directory_accessible(config, context.remote_path):
        raise SSHError(f"Directory remota non accessibile: {context.identifier}")
    command = f"cd {shlex.quote(context.remote_path)} && exec \"${{SHELL:-/bin/bash}}\" -l"
    return run_ssh_interactive(config, command)


def launch_codex(config: Config, context: Context) -> int:
    if not directory_exists(config, context.remote_path):
        raise ContextNotFoundError(f"Directory remota inesistente: {context.identifier}")
    if not codex_available(config):
        raise CodexUnavailableError("Codex non è disponibile sul server remoto.")
    # An interactive shell loads the remote Node.js setup (for example nvm) before Codex starts.
    command = f"cd {shlex.quote(context.remote_path)} && exec \"${{SHELL:-/bin/bash}}\" -ic 'exec codex'"
    return run_ssh_interactive(config, command)
