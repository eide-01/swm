import pytest

from d11_workspace_manager.config import Config
from d11_workspace_manager.contexts import Context
from d11_workspace_manager.errors import CodexUnavailableError, ContextNotFoundError
from d11_workspace_manager.launcher import launch_codex, require_context


def config() -> Config:
    return Config("d11", "miche", "/srv/d11", ("projects",), frozenset())


def context() -> Context:
    return Context.from_identifier("projects/demo", "/srv/d11", ("projects",))


def test_context_must_be_currently_discovered() -> None:
    with pytest.raises(ContextNotFoundError):
        require_context("projects/demo", [])


def test_codex_unavailable(monkeypatch) -> None:
    monkeypatch.setattr("d11_workspace_manager.launcher.directory_exists", lambda *_: True)
    monkeypatch.setattr("d11_workspace_manager.launcher.codex_available", lambda *_: False)
    with pytest.raises(CodexUnavailableError):
        launch_codex(config(), context())


def test_codex_launches_interactively(monkeypatch) -> None:
    seen = {}
    monkeypatch.setattr("d11_workspace_manager.launcher.directory_exists", lambda *_: True)
    monkeypatch.setattr("d11_workspace_manager.launcher.codex_available", lambda *_: True)
    monkeypatch.setattr("d11_workspace_manager.launcher.run_ssh_interactive", lambda _, command: seen.setdefault("command", command) or 0)
    launch_codex(config(), context())
    assert "cd /srv/d11/projects/demo" in seen["command"] and "-ic 'exec codex'" in seen["command"]
