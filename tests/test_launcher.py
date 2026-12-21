import shlex

import pytest

from d11_workspace_manager.config import Config
from d11_workspace_manager.contexts import Context
from d11_workspace_manager.errors import ContextNotFoundError, SSHError
from d11_workspace_manager.launcher import launch_opencode, open_shell, require_context
from d11_workspace_manager.multiplexer import Layout, session_name


def config() -> Config:
    return Config("d11", "miche", "/srv/d11", ("projects",), frozenset())


def context() -> Context:
    return Context.from_identifier("projects/demo", "/srv/d11", ("projects",))


def test_context_must_be_currently_discovered() -> None:
    with pytest.raises(ContextNotFoundError):
        require_context("projects/demo", [])


@pytest.mark.parametrize("operation", [open_shell, launch_opencode])
def test_launch_requires_accessible_directory(monkeypatch, operation) -> None:
    monkeypatch.setattr("d11_workspace_manager.launcher.directory_accessible", lambda *_: False)
    with pytest.raises(SSHError, match="not accessible"):
        operation(config(), context())


@pytest.mark.parametrize("operation,mode", [(open_shell, "shell"), (launch_opencode, "opencode")])
def test_launches_tmux_interactively(monkeypatch, operation, mode) -> None:
    seen = []
    monkeypatch.setattr("d11_workspace_manager.launcher.directory_accessible", lambda *_: True)
    monkeypatch.setattr("d11_workspace_manager.launcher.run_ssh_interactive", lambda _, command: seen.append(command) or 0)
    assert operation(config(), context(), terminals=3, layout=Layout.WINDOWS) == 0
    args = shlex.split(seen[0])
    assert args[:2] == ["sh", "-c"]
    assert args[4:] == [session_name(context(), opencode=mode == "opencode"), "/srv/d11/projects/demo", "3", "windows", mode, "yes"]


def test_failed_connection_is_reported(monkeypatch) -> None:
    monkeypatch.setattr("d11_workspace_manager.launcher.directory_accessible", lambda *_: True)
    monkeypatch.setattr("d11_workspace_manager.launcher.run_ssh_interactive", lambda *_: 255)
    with pytest.raises(SSHError, match="reconnect"):
        open_shell(config(), context())
