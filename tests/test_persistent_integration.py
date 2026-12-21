"""Local tmux end-to-end coverage; never contacts a remote host or user socket."""
import fcntl
import os
import pty
import shlex
import shutil
import signal
import socket
import subprocess
import struct
import termios
import time

import pytest

from swm.config import Config
from swm.contexts import Context
from swm.multiplexer import SOCKET, build_tmux_command, session_name
from swm import sessions


@pytest.mark.skipif(not shutil.which("tmux"), reason="tmux not installed")
def test_persistent_projects_and_real_attach(tmp_path, monkeypatch):
    socket_dir = tmp_path / "sockets"
    socket_dir.mkdir()
    try:
        with socket.socket(socket.AF_UNIX) as probe:
            probe.bind(str(socket_dir / "probe"))
    except OSError as error:
        pytest.skip(f"UNIX sockets unavailable: {error}")
    root = tmp_path / "root 'quoted;$#"
    for name in ("one", "two"):
        (root / "projects" / name).mkdir(parents=True)
    env = {**os.environ, "TMUX_TMPDIR": str(socket_dir), "HOME": str(tmp_path),
           "SHELL": "/bin/sh", "TERM": "xterm"}
    env.pop("TMUX", None)
    fake = tmp_path / "opencode"
    fake.write_text("#!/bin/sh\nexec sleep 60\n")
    fake.chmod(0o755)
    env["PATH"] = f"{tmp_path}:{env['PATH']}"
    config = Config("unused", "unused", str(root), ("projects",), frozenset())
    contexts = [Context.from_identifier(f"projects/{name}", str(root), ("projects",)) for name in ("one", "two")]
    def mux(*args):
        return subprocess.check_output(["tmux", "-L", SOCKET, *args], env=env, text=True).strip()
    def local_ssh(_config, command):
        return subprocess.run(["sh", "-c", command], env=env, capture_output=True, text=True, check=True)
    monkeypatch.setattr(sessions, "run_ssh", local_ssh)
    def wait_for(predicate):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(.05)
        pytest.fail("timed out waiting for tmux state")
    child = None
    fd = None
    try:
        assert sessions.list_sessions(config) == []
        # Repeat competing creation/growth requests against the same session.
        for _ in range(3):
            commands = [build_tmux_command(contexts[0], terminals=3, attach=False)] * 6
            workers = [subprocess.Popen(["sh", "-c", command], env=env) for command in commands]
            assert all(worker.wait(timeout=20) == 0 for worker in workers)
        for context, opencode in ((contexts[1], False), (contexts[0], True)):
            subprocess.run(["sh", "-c", build_tmux_command(context, opencode=opencode, attach=False)], env=env, check=True)
        name = session_name(contexts[0])
        assert len(mux("list-panes", "-t", f"={name}:", "-F", "#{pane_id}").splitlines()) == 3
        assert set(mux("list-panes", "-s", "-t", f"={name}:", "-F", "#{pane_current_path}").splitlines()) == {contexts[0].remote_path}
        found = sessions.list_sessions(config)
        assert {(s.identifier, s.mode.value, s.attached) for s in found} == {
            ("projects/one", "shell", False), ("projects/two", "shell", False), ("projects/one", "opencode", False)}
        # A long-running process in a pane must retain its PID through both attachments.
        mux("send-keys", "-t", f"={name}:0.0", "exec sleep 60", "Enter")
        wait_for(lambda: mux("display-message", "-p", "-t", f"={name}:0.0", "#{pane_current_command}") == "sleep")
        pid = mux("display-message", "-p", "-t", f"={name}:0.0", "#{pane_pid}")
        command = shlex.join(["sh", "-c", sessions._ATTACH, "swm-attach", name, contexts[0].identifier, "shell"])
        for _ in range(2):
            child, fd = pty.fork()
            if child == 0:
                os.execvpe("sh", ["sh", "-c", command], env)
            fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
            time.sleep(.2)
            if os.waitpid(child, os.WNOHANG)[0]:
                child = None
                pytest.fail(f"attach exited: {os.read(fd, 4096)!r}")
            wait_for(lambda: any(s.identifier == "projects/one" and s.mode.value == "shell" and s.attached for s in sessions.list_sessions(config)))
            mux("detach-client", "-s", f"={name}")
            os.waitpid(child, 0)
            child = None
            os.close(fd)
            fd = None
            wait_for(lambda: not next(s.attached for s in sessions.list_sessions(config) if s.identifier == "projects/one" and s.mode.value == "shell"))
            assert mux("display-message", "-p", "-t", f"={name}:0.0", "#{pane_pid}") == pid
            os.kill(int(pid), 0)
    finally:
        if child:
            os.kill(child, signal.SIGTERM)
            os.waitpid(child, 0)
        if fd is not None:
            os.close(fd)
        subprocess.run(["tmux", "-L", SOCKET, "kill-server"], env=env, capture_output=True)
