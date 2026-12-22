import asyncio
from contextlib import nullcontext
from subprocess import CompletedProcess

import pytest
from textual.command import CommandList, CommandPalette
from textual.widgets import Static
from typer.testing import CliRunner

from swm.cli import app as cli_app
from swm.config import Config
from swm.tui import WorkspaceApp


VALID = '[server]\nhost="host"\nuser="user"\nroot="/srv"\n[domains]\nallowed=["projects"]\n'


@pytest.fixture(autouse=True)
def disable_status_refresh(monkeypatch):
    monkeypatch.setattr(WorkspaceApp, '_schedule_system_refresh', lambda self: None)


def test_cli_passes_selected_config_path(monkeypatch, tmp_path):
    path = tmp_path / "custom config.toml"
    path.write_text(VALID)
    seen = []

    class FakeApp:
        def __init__(self, config, **kwargs):
            seen.append(kwargs["config_path"])

        def run(self):
            return None

    monkeypatch.setattr("swm.tui.WorkspaceApp", FakeApp)
    result = CliRunner().invoke(cli_app, ["--config", str(path), "tui"])
    assert result.exit_code == 0, result.output
    assert seen == [path]


@pytest.mark.parametrize(("visual", "editor", "expected"), [
    ('visual --wait', 'other', ['visual', '--wait']),
    ('', 'editor --wait', ['editor', '--wait']),
    ('', '', ['nano']),
])
def test_editor_selection_and_validation(monkeypatch, tmp_path, visual, editor, expected):
    path = tmp_path / 'config with spaces.toml'
    path.write_text(VALID)
    monkeypatch.setenv('VISUAL', visual)
    monkeypatch.setenv('EDITOR', editor)
    calls = []
    monkeypatch.setattr('swm.tui.subprocess.run', lambda args, **kwargs: calls.append(args) or CompletedProcess(args, 0))
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda self: None)
    monkeypatch.setattr(WorkspaceApp, 'suspend', lambda self: nullcontext())
    config = Config('host', 'user', '/srv', ('projects',), frozenset())

    async def scenario():
        app = WorkspaceApp(config, config_path=path)
        async with app.run_test() as pilot:
            app.action_edit_configuration()
            assert calls == [expected + [str(path)]]
            assert 'Restart SWM' in str(app.query_one('#status', Static).render())
            assert app.config is config

    asyncio.run(scenario())


@pytest.mark.parametrize('case', ['invalid_toml', 'invalid_config', 'missing', 'exit', 'not_found', 'bad_editor'])
def test_editor_errors_keep_current_config(monkeypatch, tmp_path, case):
    path = tmp_path / 'config.toml'
    path.write_text(VALID)
    monkeypatch.setenv('VISUAL', '"' if case == 'bad_editor' else 'nano')
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda self: None)
    monkeypatch.setattr(WorkspaceApp, 'suspend', lambda self: nullcontext())

    def run(args, **kwargs):
        if case == 'invalid_toml':
            path.write_text('[')
        elif case == 'invalid_config':
            path.write_text('[server]\n')
        elif case == 'missing':
            path.unlink()
        elif case == 'not_found':
            raise FileNotFoundError('editor not found')
        return CompletedProcess(args, 2 if case == 'exit' else 0)

    monkeypatch.setattr('swm.tui.subprocess.run', run)
    config = Config('host', 'user', '/srv', ('projects',), frozenset())

    async def scenario():
        app = WorkspaceApp(config, config_path=path)
        async with app.run_test():
            app.action_edit_configuration()
            text = str(app.query_one('#status', Static).render())
            assert 'Configuration not applied' in text or 'Editor exited with status 2' in text
            assert app.config is config

    asyncio.run(scenario())


def test_palette_executes_editor_command(monkeypatch, tmp_path):
    path = tmp_path / 'config.toml'
    path.write_text(VALID)
    monkeypatch.setenv('VISUAL', 'nano')
    calls = []
    monkeypatch.setattr('swm.tui.subprocess.run', lambda args, **kwargs: calls.append(args) or CompletedProcess(args, 0))
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda self: None)
    monkeypatch.setattr(WorkspaceApp, 'suspend', lambda self: nullcontext())
    config = Config('host', 'user', '/srv', ('projects',), frozenset())

    async def scenario():
        app = WorkspaceApp(config, config_path=path)
        async with app.run_test() as pilot:
            await pilot.press('ctrl+p')
            await pilot.pause(0.3)
            assert isinstance(app.screen, CommandPalette)
            await pilot.press(*'edit configuration')
            await pilot.pause(0.5)
            assert app.screen.query_one(CommandList).option_count >= 1
            await pilot.press('enter')
            await pilot.pause(0.3)
            assert calls == [['nano', str(path)]]

    asyncio.run(scenario())
