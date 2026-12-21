"""Application-specific exceptions presented cleanly by the CLI."""


class WorkspaceManagerError(Exception):
    """Base class for expected application failures."""


class ConfigurationError(WorkspaceManagerError):
    """Configuration is absent, unreadable, or invalid."""


class InvalidContextError(WorkspaceManagerError):
    """A context identifier is malformed or outside configured domains."""


class DiscoveryError(WorkspaceManagerError):
    """Remote context discovery failed."""


class SSHError(WorkspaceManagerError):
    """An OpenSSH operation failed."""


class ContextNotFoundError(WorkspaceManagerError):
    """A requested context is not part of the current discovery."""


class OpenCodeUnavailableError(WorkspaceManagerError):
    """The remote OpenCode executable is not available."""
