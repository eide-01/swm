from pathlib import Path

import pytest
from typer.testing import CliRunner
import subprocess

from swm.cli import app
from swm.contexts import Context
from swm.tui import AttachRequest, LaunchRequest
from swm.sessions import SessionMode


def write_config(path: Path) -> Path:
    path.write_text('[server]\nhost="d11"\nuser="remote-user"\nroot="/srv/d11"\n[domains]\nallowed=["projects"]\n[discovery]\nexclude=[]\n')
    return path


def write_multi_config(path: Path) -> Path:
    path.write_text('default_server="alpha"\n[servers.alpha]\nhost="one"\nuser="alice"\nroot="/one"\n[servers.beta]\nhost="two"\nuser="bob"\nroot="/two"\n[domains]\nallowed=["projects"]\n')
    return path


def test_servers_lists_configured_servers_without_connecting(monkeypatch, tmp_path):
    monkeypatch.setattr("swm.cli.discover_contexts", lambda _: pytest.fail("must not connect"))
    result = CliRunner().invoke(app, ["--config", str(write_multi_config(tmp_path / "c.toml")), "servers"])
    assert result.exit_code == 0, result.output
    assert "alpha\tone\talice\t/one\tyes" in result.stdout
    assert "beta\ttwo\tbob\t/two\tno" in result.stdout


@pytest.mark.parametrize(("options", "host"), [([], "one"), (["--server", "beta"], "two")])
def test_server_selection_routes_commands(monkeypatch, tmp_path, options, host):
    seen = []
    monkeypatch.setattr("swm.cli.discover_contexts", lambda config: seen.append(config.host) or [])
    result = CliRunner().invoke(app, ["--config", str(write_multi_config(tmp_path / "c.toml")), *options, "list"])
    assert result.exit_code == 0, result.output
    assert seen == [host]


def test_unknown_server_does_not_connect(monkeypatch, tmp_path):
    monkeypatch.setattr("swm.cli.discover_contexts", lambda _: pytest.fail("must not connect"))
    result = CliRunner().invoke(app, ["--config", str(write_multi_config(tmp_path / "c.toml")), "--server", "missing", "list"])
    assert result.exit_code != 0
    assert "missing" in str(result.exception) or "missing" in result.output


def test_tui_routes_request_to_switched_server(monkeypatch, tmp_path):
    from swm.config import load_configs
    path = write_multi_config(tmp_path / "c.toml")
    switched = load_configs(path).select("beta")
    item = Context.from_identifier("projects/demo", "/two", ("projects",))
    seen = []

    class FakeWorkspaceApp:
        def __init__(self, config, **kwargs):
            assert config.host == "one"
            assert kwargs["server_name"] == "alpha"
            assert set(kwargs["servers"]) == {"alpha", "beta"}

        def run(self):
            return LaunchRequest(item, lambda config, context: seen.append((config.host, context)), config=switched)

    monkeypatch.setattr("swm.tui.WorkspaceApp", FakeWorkspaceApp)
    result = CliRunner().invoke(app, ["--config", str(path), "tui"])
    assert result.exit_code == 0, result.output
    assert seen == [("two", item)]


def test_tui_attach_routes_to_switched_server(monkeypatch, tmp_path):
    from swm.config import load_configs
    path = write_multi_config(tmp_path / "c.toml")
    switched = load_configs(path).select("beta")
    seen = []

    class FakeWorkspaceApp:
        def __init__(self, *_args, **_kwargs):
            pass

        def run(self):
            return AttachRequest("projects/gone", SessionMode.SHELL, config=switched)

    monkeypatch.setattr("swm.tui.WorkspaceApp", FakeWorkspaceApp)
    monkeypatch.setattr("swm.cli.attach_session", lambda config, identifier, mode: seen.append((config.host, identifier, mode)))
    result = CliRunner().invoke(app, ["--config", str(path), "--server", "alpha", "tui"])
    assert result.exit_code == 0, result.output
    assert seen == [("two", "projects/gone", SessionMode.SHELL)]


def test_list_json_is_stable(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("swm.cli.discover_contexts", lambda _: [Context.from_identifier("projects/demo", "/srv/d11", ("projects",))])
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "list", "--json"])
    assert result.exit_code == 0
    assert result.stdout == '[{"domain": "projects", "name": "demo", "relative_path": "projects/demo", "remote_path": "/srv/d11/projects/demo"}]\n'


def test_entrypoint_reports_invalid_toml_without_traceback(tmp_path: Path) -> None:
    import sys

    config = tmp_path / 'invalid.toml'
    config.write_text('[servers.CX33]\nroot="/srv"\nexclude=[secrets]\n')
    result = subprocess.run([sys.executable, '-m', 'swm.cli', '--config', str(config), 'servers'], capture_output=True, text=True)
    assert result.returncode == 1
    assert 'Unable to read configuration' in result.stderr
    assert 'line 3' in result.stderr
    assert 'Traceback' not in result.stderr and 'typer.exceptions.Exit' not in result.stderr


def test_cli_returns_nonzero_for_bad_config(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["--config", str(tmp_path / "missing.toml"), "list"])
    assert result.exit_code != 0


def test_inspect_only_reports_shallow_indicators(monkeypatch, tmp_path: Path) -> None:
    item = Context.from_identifier("projects/demo", "/srv/d11", ("projects",))
    monkeypatch.setattr("swm.cli.discover_contexts", lambda _: [item])
    from swm.inspection import ContextInspection
    monkeypatch.setattr("swm.cli.inspect_context", lambda *_: ContextInspection(item, True, True, True))
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "inspect", "projects/demo"])
    assert result.exit_code == 0
    assert "compose: yes" in result.stdout and "git: yes" in result.stdout
    assert "package.json" not in result.stdout and "technologies" not in result.stdout


@pytest.mark.parametrize("command", [[], ["tui"]])
def test_tui_runs_selected_command_after_app_exits(monkeypatch, tmp_path: Path, command) -> None:
    item = Context.from_identifier("projects/demo", "/srv/d11", ("projects",))
    seen = {}

    class FakeWorkspaceApp:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def run(self):
            return LaunchRequest(item, lambda config, context: seen.setdefault("launch", (config, context)) or 0)

    monkeypatch.setattr("swm.tui.WorkspaceApp", FakeWorkspaceApp)
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), *command])

    assert result.exit_code == 0
    assert seen["launch"][1] == item


@pytest.mark.parametrize("command", [[], ["tui"]])
@pytest.mark.parametrize("mode", [SessionMode.SHELL, SessionMode.OPENCODE])
def test_tui_attaches_undiscovered_session_after_exit(monkeypatch, tmp_path, mode, command):
    seen = []
    exited = False

    class FakeWorkspaceApp:
        def __init__(self, *_args, **_kwargs):
            pass

        def run(self):
            nonlocal exited
            exited = True
            return AttachRequest("projects/gone", mode)

    def attach(config, identifier, requested_mode):
        assert exited
        seen.append((identifier, requested_mode))

    monkeypatch.setattr("swm.tui.WorkspaceApp", FakeWorkspaceApp)
    monkeypatch.setattr("swm.cli.discover_contexts", lambda _: pytest.fail("discovery must not run"))
    monkeypatch.setattr("swm.cli.attach_session", attach)
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), *command])
    assert result.exit_code == 0, result.output
    assert seen == [("projects/gone", mode)]


@pytest.mark.parametrize(('command', 'operation'), [('agent', 'launch_agent'), ('open', 'open_shell'), ('opencode', 'launch_opencode')])
def test_cli_configured_default_panes(monkeypatch, tmp_path, command, operation):
    item = Context.from_identifier('projects/demo', '/srv/d11', ('projects',))
    config = write_config(tmp_path / 'c.toml')
    config.write_text(config.read_text() + '\n[workspace]\ndefault_panes=4\nagent="pi"\n')
    calls = []
    monkeypatch.setattr('swm.cli.discover_contexts', lambda _: [item])
    monkeypatch.setattr(f'swm.cli.{operation}', lambda conf, context, **options: calls.append((conf, options)))
    result = CliRunner().invoke(app, ['--config', str(config), command, 'projects/demo'])
    assert result.exit_code == 0, result.output
    assert calls[0][0].agent == 'pi'
    assert calls[0][1]['terminals'] == 4


def test_tui_cancel_does_not_launch_or_attach(monkeypatch, tmp_path):
    class FakeWorkspaceApp:
        def __init__(self, *_args, **_kwargs):
            pass

        def run(self):
            return None

    monkeypatch.setattr("swm.tui.WorkspaceApp", FakeWorkspaceApp)
    monkeypatch.setattr("swm.cli.attach_session", lambda *_: pytest.fail("attach must not run"))
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "tui"])
    assert result.exit_code == 0, result.output


def test_tui_attach_reports_error(monkeypatch, tmp_path):
    from swm.errors import SSHError

    class FakeWorkspaceApp:
        def __init__(self, *_args, **_kwargs):
            pass

        def run(self):
            return AttachRequest("projects/gone", SessionMode.SHELL)

    def fail(*_args):
        raise SSHError("session unavailable")

    monkeypatch.setattr("swm.tui.WorkspaceApp", FakeWorkspaceApp)
    monkeypatch.setattr("swm.cli.attach_session", fail)
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "tui"])
    assert result.exit_code == 1
    assert "Error: session unavailable" in result.output


@pytest.mark.parametrize("identifier", [".", "projects", "projects/demo"])
@pytest.mark.parametrize(("command", "operation"), [("open", "open_shell"), ("opencode", "launch_opencode")])
def test_cli_launches_each_discovered_level(monkeypatch, tmp_path: Path, identifier: str, command: str, operation: str) -> None:
    item = Context.from_identifier(identifier, "/srv", ("projects",))
    seen = []
    monkeypatch.setattr("swm.cli.discover_contexts", lambda _: [item])
    monkeypatch.setattr(f"swm.cli.{operation}", lambda _config, context, **options: seen.append(context))
    config_path = write_config(tmp_path / "c.toml")
    config_path.write_text(config_path.read_text().replace('/srv/d11', '/srv'))
    result = CliRunner().invoke(app, ["--config", str(config_path), command, identifier])
    assert result.exit_code == 0
    assert seen == [item]


@pytest.mark.parametrize("command", ["open", "opencode"])
@pytest.mark.parametrize("count", [1, 2, 3, 4, 9])
def test_cli_multiple_terminals(monkeypatch, tmp_path, command, count):
    from swm.multiplexer import Layout
    item = Context.from_identifier("projects/demo", "/srv/d11", ("projects",))
    seen = []
    monkeypatch.setattr("swm.cli.discover_contexts", lambda _: [item])
    operation = "open_shell" if command == "open" else "launch_opencode"
    monkeypatch.setattr(f"swm.cli.{operation}", lambda _, context, **options: seen.append((context, options)))
    args = ["--config", str(write_config(tmp_path / "c.toml")), command, "projects/demo", "-n", str(count), "--layout", "windows"]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert seen == [(item, {"terminals": count, "layout": Layout.WINDOWS})]


@pytest.mark.parametrize("command", ["open", "opencode"])
@pytest.mark.parametrize("count", ["0", "-1", "bad"])
def test_cli_rejects_out_of_range_terminal_count(tmp_path, command, count):
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), command, "projects/demo", "-n", count])
    assert result.exit_code == 2


def test_sessions_reports_managed_sessions_even_if_not_discovered(monkeypatch, tmp_path):
    from swm.sessions import SessionInfo, SessionMode
    monkeypatch.setattr("swm.cli.discover_contexts", lambda _: pytest.fail("discovery must not run"))
    monkeypatch.setattr("swm.cli.list_sessions", lambda _: [
        SessionInfo("projects/gone", SessionMode.SHELL, False),
        SessionInfo("projects/demo", SessionMode.OPENCODE, True),
    ])
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "sessions"])
    assert result.exit_code == 0
    assert "projects/gone\tshell\tdetached" in result.stdout
    assert "projects/demo\topencode\tattached" in result.stdout


def test_sessions_empty(monkeypatch, tmp_path):
    monkeypatch.setattr("swm.cli.list_sessions", lambda _: [])
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "sessions"])
    assert result.exit_code == 0
    assert "No managed sessions" in result.stdout


@pytest.mark.parametrize(("options", "expected"), [([], "shell"), (["--mode", "opencode"], "opencode"), (["--mode", "shell"], "shell")])
def test_attach_modes_without_discovery(monkeypatch, tmp_path, options, expected):
    seen = []
    monkeypatch.setattr("swm.cli.discover_contexts", lambda _: pytest.fail("discovery must not run"))
    monkeypatch.setattr("swm.sessions.run_ssh_interactive", lambda _, command: seen.append(command) or 0)
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "attach", "projects/gone", *options])
    assert result.exit_code == 0, result.output
    assert len(seen) == 1 and seen[0].endswith(f"projects/gone {expected}")


def test_attach_rejects_invalid_mode_and_identifier(monkeypatch, tmp_path):
    monkeypatch.setattr("swm.sessions.run_ssh_interactive", lambda *_: pytest.fail("SSH must not run"))
    prefix = ["--config", str(write_config(tmp_path / "c.toml")), "attach"]
    assert CliRunner().invoke(app, prefix + ["projects/demo", "--mode", "bad;command"]).exit_code == 2
    result = CliRunner().invoke(app, prefix + ["../bad"])
    assert result.exit_code == 1
    assert "Error:" in result.output


def test_attach_missing_session_reports_failure(monkeypatch, tmp_path):
    monkeypatch.setattr("swm.sessions.run_ssh_interactive", lambda *_: 1)
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "attach", "projects/missing"])
    assert result.exit_code == 1
    assert "projects/missing" in result.output and "status 1" in result.output


def test_sessions_ssh_error_reports_failure(monkeypatch, tmp_path):
    from swm.errors import SSHError
    def fail(_):
        raise SSHError("connection failed")
    monkeypatch.setattr("swm.cli.list_sessions", fail)
    result = CliRunner().invoke(app, ["--config", str(write_config(tmp_path / "c.toml")), "sessions"])
    assert result.exit_code == 1
    assert "connection failed" in result.output
