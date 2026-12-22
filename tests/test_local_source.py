import asyncio
import subprocess

import pytest

from swm.config import load_configs
from swm.contexts import Context
from swm.discovery import discover_contexts
from swm.errors import ConfigurationError, SSHError
from swm.launcher import open_shell
from swm.inspection import inspect_context
from swm.sessions import attach_session, list_sessions
from swm.ssh import run_ssh, run_ssh_interactive
from swm.tui import WorkspaceApp


def local_config(tmp_path):
    file = tmp_path / "config.toml"
    file.write_text(f'[servers.local]\ntype="local"\nroot="{tmp_path}"\ndomains=["projects"]\n')
    return load_configs(file).select()


def test_local_discovery_and_commands_without_ssh(tmp_path, monkeypatch):
    config = local_config(tmp_path)
    (tmp_path / "projects" / "demo").mkdir(parents=True)
    assert config.type == "local" and config.host == "" and config.user == ""
    contexts = discover_contexts(config)
    context = next(context for context in contexts if context.identifier == "projects/demo")
    (tmp_path / "projects" / "demo" / ".git").mkdir()
    inspection = inspect_context(config, context)
    assert inspection.accessible and inspection.git_present
    assert run_ssh(config, "printf local").stdout == "local"
    with pytest.raises(SSHError, match="Local command failed"):
        run_ssh(config, "exit 7")
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda args, **kwargs: calls.append(args) or subprocess.CompletedProcess(args, 0))
    assert run_ssh_interactive(config, "exec true") == 0
    assert calls == [["sh", "-c", "exec true"]]


def test_local_launch_and_session_listing_use_local_transport(tmp_path, monkeypatch):
    config = local_config(tmp_path)
    (tmp_path / "projects" / "demo").mkdir(parents=True)
    context = Context.from_identifier("projects/demo", config.root, config.allowed_domains)
    calls = []
    import swm.ssh as transport
    real_run = subprocess.run

    def run(args, **kwargs):
        calls.append(args)
        if kwargs.get("capture_output"):
            return real_run(args, **kwargs)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(transport.subprocess, "run", run)
    assert open_shell(config, context) == 0
    assert attach_session(config, "projects/demo") == 0
    # No tmux server is required: a fake local tmux reports an empty socket.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    tmux = bin_dir / "tmux"
    tmux.write_text('#!/bin/sh\necho "no server running on test" >&2\nexit 1\n')
    tmux.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:" + __import__("os").environ["PATH"])
    assert list_sessions(config) == []
    assert all(args[:2] == ["sh", "-c"] for args in calls)


def test_local_source_ui_and_selection(tmp_path, monkeypatch):
    config = local_config(tmp_path)
    monkeypatch.setattr(WorkspaceApp, "action_refresh", lambda _: None)

    async def scenario():
        app = WorkspaceApp(config, servers={"local": config}, server_name="local")
        async with app.run_test() as pilot:
            assert str(tmp_path) in app.sub_title
            await pilot.press("s")
            assert "Select workspace source" in str(app.screen.query_one(".dialog-title").render())

    asyncio.run(scenario())


def test_source_type_validation_and_ssh_compatibility(tmp_path):
    file = tmp_path / "config.toml"
    file.write_text('[servers.remote]\nhost="host"\nuser="user"\nroot="/srv"\ndomains=["projects"]\n')
    assert load_configs(file).select().type == "ssh"
    file.write_text('[servers.bad]\ntype="other"\nroot="/srv"\ndomains=["projects"]\n')
    with pytest.raises(ConfigurationError, match="server.type"):
        load_configs(file)
