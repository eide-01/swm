import os
import shutil
import socket
import subprocess

import pytest

from swm.config import Config
from swm.contexts import Context
from swm.multiplexer import build_tmux_command
from swm import sessions


@pytest.mark.skipif(not shutil.which('tmux'), reason='tmux not installed')
def test_manual_session_real_tmux(tmp_path, monkeypatch):
    socket_dir = tmp_path / 'sockets'
    socket_dir.mkdir()
    try:
        with socket.socket(socket.AF_UNIX) as probe:
            probe.bind(str(socket_dir / 'probe'))
    except OSError:
        pytest.skip('UNIX sockets unavailable')
    folder = tmp_path / "outside # ' space"
    folder.mkdir()
    config = Config('', '', str(tmp_path / 'root'), (), frozenset(), type='local', project_depth=0)
    context = Context.from_path(str(folder), config.root, ())
    env = {**os.environ, 'TMUX_TMPDIR': str(socket_dir), 'HOME': str(tmp_path), 'SHELL': '/bin/sh', 'TERM': 'xterm'}
    env.pop('TMUX', None)
    monkeypatch.setattr(sessions, 'run_ssh', lambda _, command: subprocess.run(['sh', '-c', command], env=env, capture_output=True, text=True, check=True))
    try:
        subprocess.run(['sh', '-c', build_tmux_command(context, attach=False)], env=env, check=True)
        assert [(s.identifier, s.mode) for s in sessions.list_sessions(config)] == [(str(folder), 'shell')]
        subprocess.run(['sh', '-c', build_tmux_command(context, attach=False)], env=env, check=True)
        assert len(sessions.list_sessions(config)) == 1
    finally:
        subprocess.run(['tmux', '-L', 'swm', 'kill-server'], env=env, capture_output=True)
