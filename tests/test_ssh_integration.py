"""Real SSH coverage against a disposable loopback sshd, never the user's server."""
import os
import pwd
import shlex
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest

from swm.config import Config
from swm.contexts import Context
from swm.multiplexer import SOCKET, build_tmux_command, session_name
from swm.ssh import run_ssh


def _program(name):
    return shutil.which(name) or (f"/usr/sbin/{name}" if Path(f"/usr/sbin/{name}").is_file() else None)


def test_isolated_ssh_tmux_quoting_and_persistence(tmp_path, monkeypatch):
    programs = {name: _program(name) for name in ("sshd", "ssh", "ssh-keygen", "tmux", "flock")}
    missing = [name for name, path in programs.items() if not path]
    if missing:
        pytest.skip(f"isolated SSH integration requires: {', '.join(missing)}")
    if os.geteuid() == 0:
        pytest.skip("isolated SSH integration requires an unprivileged user")
    user = pwd.getpwuid(os.getuid()).pw_name
    keys = tmp_path / "keys"
    keys.mkdir()
    host_key, client_key = keys / "host", keys / "client"
    for key in (host_key, client_key):
        subprocess.run([programs["ssh-keygen"], "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
                       check=True, capture_output=True, timeout=10)
    authorized = keys / "authorized_keys"
    authorized.write_text(client_key.with_suffix(".pub").read_text())
    # The socket is released immediately before sshd binds; wait for its own
    # listening message before connecting, so an unrelated listener is not used.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server_config = tmp_path / "sshd_config"
    server_config.write_text(f"""Port {port}
ListenAddress 127.0.0.1
HostKey {host_key}
PidFile {tmp_path / 'sshd.pid'}
AuthorizedKeysFile {authorized}
StrictModes no
UsePAM no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
AllowUsers {user}
LogLevel INFO
""")
    log_path = tmp_path / "sshd.log"
    socket_dir = tmp_path / "sockets"
    socket_dir.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    root = tmp_path / "root 'quoted;$#"
    (root / "projects" / "one").mkdir(parents=True)
    context = Context.from_identifier("projects/one", str(root), ("projects",))
    config = Config("127.0.0.1", user, str(root), ("projects",), frozenset())
    known_hosts = tmp_path / "known_hosts"
    known_hosts.write_text(f"[127.0.0.1]:{port} " + host_key.with_suffix(".pub").read_text())
    client_config = tmp_path / "ssh_config"
    client_config.write_text(f"""Host *
    HostName 127.0.0.1
    Port {port}
    IdentityFile {client_key}
    IdentitiesOnly yes
    IdentityAgent none
    UserKnownHostsFile {known_hosts}
    GlobalKnownHostsFile /dev/null
    StrictHostKeyChecking yes
    ProxyCommand none
    ClearAllForwardings yes
""")
    wrappers = tmp_path / "bin"
    wrappers.mkdir()
    wrapper = wrappers / "ssh"
    wrapper.write_text(f"#!/bin/sh\nexec {shlex.quote(programs['ssh'])} -F {shlex.quote(str(client_config))} \"$@\"\n")
    wrapper.chmod(0o755)
    monkeypatch.setenv("PATH", f"{wrappers}:{os.environ['PATH']}")
    prefix = f"export HOME={shlex.quote(str(home))} TMUX_TMPDIR={shlex.quote(str(socket_dir))}; "
    server = None
    try:
        with log_path.open("w") as log:
            server = subprocess.Popen([programs["sshd"], "-D", "-e", "-f", str(server_config)],
                                      stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    pytest.skip(f"disposable sshd cannot start unprivileged: {log_path.read_text().strip()}")
                if "Server listening on 127.0.0.1" in log_path.read_text():
                    break
                time.sleep(.05)
            else:
                pytest.skip(f"disposable sshd did not start: {log_path.read_text().strip()}")
            def remote(command):
                return run_ssh(config, prefix + command, timeout=10).stdout.strip()
            remote(build_tmux_command(context, terminals=2, attach=False))
            name = session_name(context)
            mux = f"tmux -L {shlex.quote(SOCKET)}"
            target = shlex.quote(f"={name}:")
            paths = remote(f"{mux} list-panes -t {target} -F '#{{pane_current_path}}'").splitlines()
            assert paths == [context.remote_path, context.remote_path]
            # Each call is a new SSH connection; the detached tmux server survives it.
            pid = remote(f"{mux} display-message -p -t {shlex.quote(f'={name}:0.0')} '#{{pane_pid}}'")
            remote(build_tmux_command(context, terminals=2, attach=False))
            assert remote(f"{mux} display-message -p -t {shlex.quote(f'={name}:0.0')} '#{{pane_pid}}'") == pid
    finally:
        env = {**os.environ, "TMUX_TMPDIR": str(socket_dir)}
        env.pop("TMUX", None)
        subprocess.run([programs["tmux"], "-L", SOCKET, "kill-server"], env=env,
                       capture_output=True, timeout=5, check=False)
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
