import asyncio

import pytest
from textual.widgets import Input, Select

from swm.config import Config
from swm.contexts import Context
from swm.errors import SSHError
from swm.ssh import resolve_directory
from swm.tui import PathScreen, WorkspaceApp
from swm.multiplexer import session_name
from swm.sessions import list_sessions, attach_session


def local(root):
    return Config('', '', str(root), (), frozenset(), type='local', project_depth=0)


def test_resolve_directory_local(tmp_path, monkeypatch):
    folder = tmp_path / 'a b'
    folder.mkdir()
    monkeypatch.setenv('HOME', str(tmp_path))
    assert resolve_directory(local(tmp_path), '~/a b') == str(folder)
    with pytest.raises(SSHError):
        resolve_directory(local(tmp_path), 'relative')
    with pytest.raises(SSHError):
        resolve_directory(local(tmp_path), str(tmp_path / 'missing'))
    assert Context.from_path(str(folder), str(tmp_path), ()).identifier == str(folder)


def test_modal_launch_and_cancel(tmp_path, monkeypatch):
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda _: None)
    config = local(tmp_path)
    folder = tmp_path / 'with space'
    folder.mkdir()

    async def scenario():
        app = WorkspaceApp(config)
        async with app.run_test(size=(120, 35)) as pilot:
            await pilot.press('n')
            assert isinstance(app.screen, PathScreen)
            field = app.screen.query_one('#path-input', Input)
            field.value = str(folder)
            await pilot.press('ctrl+d')
            await pilot.pause(0.3)
            assert app.return_value.context.remote_path == str(folder)
            assert app.return_value.operation.func.__name__ == 'launch_agent'
    asyncio.run(scenario())


def test_manual_session_listing_and_attach(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import swm.sessions as sessions
    config = local(tmp_path)
    path = str(tmp_path.parent / 'other path')
    context = Context.from_path(path, config.root, config.allowed_domains)
    monkeypatch.setattr(sessions, 'run_ssh', lambda *_: SimpleNamespace(stdout=f'{session_name(context)}\t{path}\tshell\t0\n'))
    assert list_sessions(config)[0].identifier == path
    seen = []
    monkeypatch.setattr(sessions, 'run_ssh_interactive', lambda _, command: seen.append(command) or 0)
    assert attach_session(config, path) == 0
    assert path in seen[0]


def test_modal_choose_source_with_keyboard(tmp_path, monkeypatch):
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda _: None)
    first = local(tmp_path)
    second = Config('example', 'user', '/remote', (), frozenset(), agent='codex', type='ssh', project_depth=0)
    async def scenario():
        app = WorkspaceApp(first, servers={'local': first, 'remote': second}, server_name='local')
        async with app.run_test(size=(120, 35)) as pilot:
            await pilot.press('n')
            select = app.screen.query_one('#path-source', Select)
            current = select.query_one('SelectCurrent')
            field = app.screen.query_one('#path-input', Input)
            assert current.styles.background == field.styles.background
            assert current.styles.border.left != field.styles.border.left
            focus_border = field.styles.border.left
            select.focus()
            await pilot.pause()
            assert current.styles.border.left == focus_border
            await pilot.press('enter', 'down', 'enter')
            assert isinstance(app.screen, PathScreen)
            assert select.value == 'remote'
            assert app.screen.active_bindings['ctrl+d'].binding.description == 'Open codex'
            assert app.screen.query_one('#path-footer').display
            assert not app.screen.query('#path-hint')
            await pilot.press('escape')
            app._switch_server('remote')
            await pilot.pause()
            assert app.screen.active_bindings['ctrl+d'].binding.description == 'Open codex'
    asyncio.run(scenario())


def test_modal_compact_layout_keeps_fields_inside_dialog(tmp_path, monkeypatch):
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda _: None)
    monkeypatch.setattr(WorkspaceApp, '_schedule_system_refresh', lambda _: None)

    async def scenario():
        app = WorkspaceApp(local(tmp_path))
        async with app.run_test(size=(40, 15)) as pilot:
            await pilot.press('n')
            await pilot.pause()
            dialog = app.screen.query_one('.dialog')
            field = app.screen.query_one('#path-input')
            footer = app.screen.query_one('#path-footer')
            assert field.region.bottom <= dialog.content_region.bottom
            assert dialog.region.bottom <= footer.region.y

    asyncio.run(scenario())


def test_modal_invalid_and_cancel(tmp_path, monkeypatch):
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda _: None)
    async def scenario():
        app = WorkspaceApp(local(tmp_path))
        async with app.run_test(size=(120, 35)) as pilot:
            await pilot.press('n')
            app.screen.query_one('#path-input', Input).value = 'relative path'
            await pilot.press('enter')
            await pilot.pause(0.2)
            assert isinstance(app.screen, PathScreen)
            assert 'absolute path' in str(app.screen.query_one('#path-error').render())
            await pilot.press('escape')
            assert not isinstance(app.screen, PathScreen)
    asyncio.run(scenario())
