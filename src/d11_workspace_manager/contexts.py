"""Typed context model and centralized identifier validation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

from .errors import InvalidContextError


def _valid_component(value: str) -> bool:
    return bool(value) and value not in {".", ".."} and "/" not in value and "\\" not in value and not any(
        char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value
    )


def parse_identifier(identifier: str, allowed_domains: tuple[str, ...]) -> tuple[str, str]:
    """Accept the root, a domain, or one direct child of a domain."""
    if identifier == ".":
        return "", ""
    if not isinstance(identifier, str) or identifier.startswith("/") or identifier.count("/") > 1:
        raise InvalidContextError("Il contesto deve essere ., <dominio> o <dominio>/<contesto>.")
    parts = identifier.split("/")
    domain = parts[0]
    name = parts[1] if len(parts) == 2 else domain
    if not _valid_component(domain) or not _valid_component(name):
        raise InvalidContextError("L'identificatore del contesto contiene componenti non validi.")
    if domain not in allowed_domains:
        raise InvalidContextError(f"Dominio non consentito: {domain}.")
    return domain, name


@dataclass(frozen=True, order=True)
class Context:
    """A selectable root, domain, or direct child directory."""

    domain: str
    name: str
    relative_path: str
    remote_path: str

    @property
    def identifier(self) -> str:
        return self.relative_path

    @property
    def display_name(self) -> str:
        return f"{self.domain}: {self.name}"

    @classmethod
    def from_identifier(cls, identifier: str, root: str, allowed_domains: tuple[str, ...]) -> "Context":
        """Create a safe context and guarantee it stays below the configured root."""
        domain, name = parse_identifier(identifier, allowed_domains)
        root_path = PurePosixPath(root)
        remote = root_path if identifier == "." else root_path / identifier
        try:
            remote.relative_to(root_path)
        except ValueError as error:  # defensive; components were already constrained
            raise InvalidContextError("Il percorso del contesto esce dalla root remota.") from error
        return cls(domain, name if domain else root_path.name or "/", identifier, str(remote))
