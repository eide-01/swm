"""Typed context model and centralized identifier validation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

from .errors import InvalidContextError


def _valid_component(value: str) -> bool:
    return bool(value) and value not in {".", ".."} and "/" not in value and "\\" not in value and not any(
        char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value
    )


def parse_identifier(identifier: str, allowed_domains: tuple[str, ...] | None) -> tuple[str, str]:
    """Accept the root, a domain, or one direct child of a domain."""
    if identifier == ".":
        return "", ""
    if not isinstance(identifier, str) or identifier.startswith("/") or identifier.count("/") > 1:
        raise InvalidContextError("The context must be ., <domain>, or <domain>/<context>.")
    parts = identifier.split("/")
    if allowed_domains == ():
        if len(parts) != 1 or not _valid_component(parts[0]):
            raise InvalidContextError("The context must be . or a direct child of the root.")
        return "", parts[0]
    domain = parts[0]
    name = parts[1] if len(parts) == 2 else domain
    if not _valid_component(domain) or not _valid_component(name):
        raise InvalidContextError("The context identifier contains invalid components.")
    if allowed_domains is not None and domain not in allowed_domains:
        raise InvalidContextError(f"Domain is not allowed: {domain}.")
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
    def from_path(cls, path: str, root: str, allowed_domains: tuple[str, ...] | None) -> "Context":
        """Represent an absolute manual path, reusing discovered identities where possible."""
        if not isinstance(path, str) or not path.startswith("/") or any(ord(c) < 32 or ord(c) == 127 for c in path):
            raise InvalidContextError("The path must be absolute and contain no control characters.")
        p = PurePosixPath(path)
        if ".." in p.parts or str(p) != path:
            raise InvalidContextError("The path must be normalized.")
        try:
            relative = p.relative_to(PurePosixPath(root))
            identifier = str(relative)
            context = cls.from_identifier(identifier, root, allowed_domains)
            if context.remote_path == path:
                return context
        except (ValueError, InvalidContextError):
            pass
        return cls("", p.name or "/", path, path)

    @classmethod
    def from_identifier(cls, identifier: str, root: str, allowed_domains: tuple[str, ...] | None) -> "Context":
        """Create a safe context and guarantee it stays below the configured root."""
        domain, name = parse_identifier(identifier, allowed_domains)
        root_path = PurePosixPath(root)
        remote = root_path if identifier == "." else root_path / identifier
        try:
            remote.relative_to(root_path)
        except ValueError as error:  # defensive; components were already constrained
            raise InvalidContextError("The context path escapes the remote root.") from error
        return cls(domain, (root_path.name or "/") if identifier == "." else name, identifier, str(remote))
