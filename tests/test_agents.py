import os
import shlex
import shutil
import subprocess
import time
import asyncio

import pytest

from swm.config import Config
from swm.contexts import Context
from swm.launcher import launch_agent
from swm.multiplexer import SOCKET, build_tmux_command, session_name
from swm.sessions import SessionMode, attach_session, list_sessions


@pytest.mark.parametrize('agent', ['pi', 'opencode', 'codex', 'claude', 'aider'])
def test_agent_launch_uses_selected_executable(monkeypatch, agent):
    config = Config('host', 'user', '/srv', ('projects',), frozenset(), 3, agent)
    context = Context.from_identifier('projects/demo', '/srv', config.allowed_domains)
    calls = []
    monkeypatch.setattr('swm.launcher.directory_accessible', lambda *_: True)
    monkeypatch.setattr('swm.launcher.run_ssh_interactive', lambda _, command: calls.append(shlex.split(command)) or 0)
    launch_agent(config, context, terminals=3)
    assert calls[0][4] == session_name(context, agent=agent)
    assert calls[0][8] == agent
    assert len({session_name(context, agent=name) for name in ['shell', 'pi', 'opencode', 'codex', 'claude']}) == 5


def test_tui_uses_configured_panes_and_agent(monkeypatch):
    from swm.tui import WorkspaceApp
    config = Config('host', 'user', '/srv', ('projects',), frozenset(), 4, 'codex')
    item = Context.from_identifier('projects/demo', '/srv', config.allowed_domains)
    monkeypatch.setattr(WorkspaceApp, 'action_refresh', lambda _: None)
    async def scenario():
        app = WorkspaceApp(config)
        seen = []
        monkeypatch.setattr(app, '_handoff', lambda context, operation: seen.append((context, operation)))
        async with app.run_test(size=(120, 35)) as pilot:
            app._apply_refresh([item])
            assert app.query_one('#terminals').value == '4'
            assert str(app.query_one('#directory-title').render()) == 'DEFAULT:/srv'
            assert app.config.agent == 'codex'
            await pilot.press('ctrl+d')
            assert seen[0][1].func is launch_agent
            assert seen[0][1].keywords['terminals'] == 4
    asyncio.run(scenario())


def test_rejects_agent_shell_injection():
    context = Context.from_identifier('projects/demo', '/srv', ('projects',))
    with pytest.raises(ValueError):
        build_tmux_command(context, agent='pi;touch /tmp/bad')


@pytest.mark.skipif(shutil.which('tmux') is None, reason='tmux not installed')
def test_real_agent_sessions_list_attach_and_reuse(tmp_path, monkeypatch):
    root = tmp_path / 'project root'
    (root / 'projects' / 'demo').mkdir(parents=True)
    socket_dir = tmp_path / 'sockets'
    socket_dir.mkdir()
    for agent in ('pi', 'codex', 'claude', 'opencode', 'aider'):
        executable = tmp_path / agent
        executable.write_text('#!/bin/sh\nexec sleep 60\n')
        executable.chmod(0o755)
    env = {**os.environ, 'HOME': str(tmp_path), 'TMUX_TMPDIR': str(socket_dir), 'SHELL': '/bin/sh', 'PATH': f'{tmp_path}:{os.environ["PATH"]}'}
    env.pop('TMUX', None)
    config = Config('host', 'user', str(root), ('projects',), frozenset())
    context = Context.from_identifier('projects/demo', str(root), config.allowed_domains)
    def local(_, command):
        return subprocess.run(['sh', '-c', command], env=env, text=True, capture_output=True, check=True)
    monkeypatch.setattr('swm.sessions.run_ssh', local)
    try:
        for agent in ('pi', 'codex', 'claude', 'opencode', 'aider'):
            for _ in range(2):
                local(config, build_tmux_command(context, agent=agent, attach=False))
        found = list_sessions(config)
        assert {session.mode.value for session in found} == {'pi', 'codex', 'claude', 'opencode', 'aider'}
        for agent in ('pi', 'codex', 'claude', 'opencode', 'aider'):
            name = session_name(context, agent=agent)
            deadline = time.monotonic() + 5
            while True:
                command = subprocess.check_output(['tmux', '-L', SOCKET, 'display-message', '-p', '-t', f'={name}:0.0', '#{pane_current_command}'], env=env, text=True).strip()
                if command == 'sleep' or time.monotonic() >= deadline:
                    break
                time.sleep(.05)
            assert command == 'sleep'
        commands = []
        monkeypatch.setattr('swm.sessions.run_ssh_interactive', lambda _, command: commands.append(shlex.split(command)) or 0)
        for mode in (SessionMode.PI, SessionMode.CODEX, SessionMode.CLAUDE, SessionMode.OPENCODE, SessionMode("aider")):
            attach_session(config, context.identifier, mode)
            assert commands[-1][-3] == session_name(context, agent=mode.value)
    finally:
        subprocess.run(['tmux', '-L', SOCKET, 'kill-server'], env=env, capture_output=True)
