"""Shallow, safe inspection of an already-discovered remote context."""

from __future__ import annotations

from dataclasses import dataclass
import shlex

from .config import Config
from .contexts import Context
from .ssh import directory_accessible, run_ssh

COMPOSE_FILES = frozenset({"compose.yaml", "compose.yml", "docker-compose.yml"})
TECHNOLOGY_FILES = ("package.json", "pyproject.toml")
INSPECTION_FILES = ("compose.yaml", "compose.yml", "docker-compose.yml", ".git", *TECHNOLOGY_FILES)


@dataclass(frozen=True)
class ContextInspection:
    """Metadata gathered without reading any file contents."""

    context: Context
    accessible: bool
    compose_present: bool
    git_present: bool
    technologies: tuple[str, ...]


def inspect_context(config: Config, context: Context) -> ContextInspection:
    """Return first-level markers only; no application data is read."""
    commands = []
    for name in INSPECTION_FILES:
        candidate = shlex.quote(f"{context.remote_path}/{name}")
        commands.append(f"if test -e {candidate}; then printf '%s\\n' {shlex.quote(name)}; fi")
    result = run_ssh(config, "; ".join(commands))
    found = frozenset(result.stdout.splitlines())
    return ContextInspection(
        context=context,
        accessible=directory_accessible(config, context.remote_path),
        compose_present=bool(found & COMPOSE_FILES),
        git_present=".git" in found,
        technologies=tuple(name for name in TECHNOLOGY_FILES if name in found),
    )
