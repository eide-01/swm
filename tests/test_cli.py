from pathlib import Path

import pytest
from typer.testing import CliRunner
import subprocess

from d11_workspace_manager.cli import app
from d11_workspace_manager.contexts import Context
from d11_workspace_manager.tui import LaunchRequest


def write_config(path: Path) -> Path:
    path.write_text('[server]\nhost="d11"\nuser="miche"\nroot="/srv/d11"\n[domains]\nallowed=["projects"]\n[discovery]\nexclude=[]\n')
    return path


def test_list_json_is_stable(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("d11_workspace_manager.cli.discover_contexts", lambda _: [Context.from_identifier("projects/demo", "/srv/d11", ("projects",))])
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "list", "--json"])
    assert result.exit_code == 0
    assert result.stdout == '[{"domain": "projects", "name": "demo", "relative_path": "projects/demo", "remote_path": "/srv/d11/projects/demo"}]\n'


def test_cli_returns_nonzero_for_bad_config(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["--config", str(tmp_path / "missing.toml"), "list"])
    assert result.exit_code != 0


def test_inspect_only_reports_shallow_indicators(monkeypatch, tmp_path: Path) -> None:
    item = Context.from_identifier("projects/demo", "/srv/d11", ("projects",))
    monkeypatch.setattr("d11_workspace_manager.cli.discover_contexts", lambda _: [item])
    from d11_workspace_manager.inspection import ContextInspection
    monkeypatch.setattr("d11_workspace_manager.cli.inspect_context", lambda *_: ContextInspection(item, True, True, True))
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "inspect", "projects/demo"])
    assert result.exit_code == 0
    assert "compose: yes" in result.stdout and "git: yes" in result.stdout
    assert "package.json" not in result.stdout and "technologies" not in result.stdout


def test_tui_runs_selected_command_after_app_exits(monkeypatch, tmp_path: Path) -> None:
    item = Context.from_identifier("projects/demo", "/srv/d11", ("projects",))
    seen = {}

    class FakeWorkspaceApp:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def run(self):
            return LaunchRequest(item, lambda config, context: seen.setdefault("launch", (config, context)) or 0)

    monkeypatch.setattr("d11_workspace_manager.tui.WorkspaceApp", FakeWorkspaceApp)
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "tui"])

    assert result.exit_code == 0
    assert seen["launch"][1] == item


@pytest.mark.parametrize("identifier", [".", "projects", "projects/demo"])
@pytest.mark.parametrize(("command", "operation"), [("open", "open_shell"), ("opencode", "launch_opencode")])
def test_cli_launches_each_discovered_level(monkeypatch, tmp_path: Path, identifier: str, command: str, operation: str) -> None:
    item = Context.from_identifier(identifier, "/srv", ("projects",))
    seen = []
    monkeypatch.setattr("d11_workspace_manager.cli.discover_contexts", lambda _: [item])
    monkeypatch.setattr(f"d11_workspace_manager.cli.{operation}", lambda _config, context, **options: seen.append(context))
    config_path = write_config(tmp_path / "c.toml")
    config_path.write_text(config_path.read_text().replace('/srv/d11', '/srv'))
    result = CliRunner().invoke(app, ["--config", str(config_path), command, identifier])
    assert result.exit_code == 0
    assert seen == [item]


@pytest.mark.parametrize("command", ["open", "opencode"])
def test_cli_multiple_terminals(monkeypatch, tmp_path, command):
    from d11_workspace_manager.multiplexer import Layout
    item = Context.from_identifier("projects/demo", "/srv/d11", ("projects",))
    seen = []
    monkeypatch.setattr("d11_workspace_manager.cli.discover_contexts", lambda _: [item])
    operation = "open_shell" if command == "open" else "launch_opencode"
    monkeypatch.setattr(f"d11_workspace_manager.cli.{operation}", lambda _, context, **options: seen.append((context, options)))
    args = ["--config", str(write_config(tmp_path / "c.toml")), command, "projects/demo", "-n", "3", "--layout", "windows"]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert seen == [(item, {"terminals": 3, "layout": Layout.WINDOWS})]


def test_cli_rejects_out_of_range_terminal_count(tmp_path):
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "open", "projects/demo", "-n", "0"])
    assert result.exit_code == 2
