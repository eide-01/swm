import os
import shlex
import socket
import shutil
import subprocess
import tempfile

import pytest

from d11_workspace_manager.contexts import Context
from d11_workspace_manager.multiplexer import Layout, SOCKET, build_tmux_command, session_name


def test_names_are_stable_distinct_and_tmux_safe():
    a = Context.from_identifier("projects/a-b", "/srv", ("projects",))
    b = Context.from_identifier("projects/a.b", "/srv", ("projects",))
    assert session_name(a) == session_name(a)
    assert session_name(a) != session_name(b)
    assert session_name(a) != session_name(a, opencode=True)
    assert session_name(a) != session_name(Context.from_identifier(a.identifier, "/other", ("projects",)))
    assert not any(c in session_name(b) for c in ".: /")


def test_path_is_passed_as_literal_argument():
    context = Context.from_identifier("projects/o'neil", "/srv space", ("projects",))
    assert shlex.split(build_tmux_command(context))[5] == "/srv space/projects/o'neil"


@pytest.mark.parametrize("count", [0, 4])
def test_invalid_count(count):
    context = Context.from_identifier(".", "/srv", ("projects",))
    with pytest.raises(ValueError):
        build_tmux_command(context, terminals=count)


def test_missing_tmux_is_reported(tmp_path):
    context = Context.from_identifier(".", "/srv", ("projects",))
    result = subprocess.run(["/bin/sh", "-c", build_tmux_command(context).replace("sh -c", "/bin/sh -c", 1)], env={**os.environ, "PATH": str(tmp_path)}, capture_output=True, text=True)
    assert result.returncode == 127
    assert "tmux is required" in result.stderr


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux not installed")
@pytest.mark.parametrize("layout", list(Layout))
def test_real_tmux_reuses_session_and_preserves_terminals(tmp_path, layout):
    # Isolate test sockets and never touch any real user sessions.
    socket_dir = tempfile.TemporaryDirectory(prefix="d11-")
    # Some restricted development sandboxes block UNIX sockets entirely.
    try:
        with socket.socket(socket.AF_UNIX) as server, socket.socket(socket.AF_UNIX) as client:
            address = os.path.join(socket_dir.name, "probe")
            server.bind(address)
            server.listen()
            client.connect(address)
    except PermissionError:
        socket_dir.cleanup()
        pytest.skip("UNIX sockets are blocked in this environment")
    env = {**os.environ, "TMUX_TMPDIR": socket_dir.name, "SHELL": "/bin/sh", "HOME": str(tmp_path)}
    env.pop("TMUX", None)
    root = tmp_path / "workspace"
    root.mkdir()
    context = Context.from_identifier(".", str(root), ("projects",))
    session = session_name(context)
    def mux(*args):
        return subprocess.check_output(["tmux", "-L", SOCKET, *args], env=env, text=True).strip()
    def launch(count):
        subprocess.run(["sh", "-c", build_tmux_command(context, terminals=count, layout=layout, attach=False)], env=env, check=True)
    def terminals():
        if layout == Layout.PANES:
            return mux("list-panes", "-t", f"={session}:", "-F", "#{pane_id}").splitlines()
        return mux("list-windows", "-t", f"={session}", "-F", "#{window_id}").splitlines()
    try:
        launch(1)
        original = terminals()
        launch(3)
        expanded = terminals()
        assert len(expanded) == 3 and set(original) <= set(expanded)
        launch(2)
        assert terminals() == expanded
        launch(3)
        assert terminals() == expanded
        assert set(mux("list-panes", "-s", "-t", f"={session}:", "-F", "#{pane_current_path}").splitlines()) == {str(root)}
    finally:
        subprocess.run(["tmux", "-L", SOCKET, "kill-server"], env=env, capture_output=True)
        socket_dir.cleanup()


@pytest.mark.parametrize("layout", list(Layout))
def test_remote_setup_script_is_idempotent_with_mock_tmux(tmp_path, layout):
    fake = tmp_path / "tmux"
    fake.write_text("""#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path
state_file = Path(os.environ["MUX_TEST_STATE"])
state = json.loads(state_file.read_text()) if state_file.exists() else {}
assert sys.argv[1:3] == ["-L", "d11-workspace"]
command, *args = sys.argv[3:]
if command == "has-session":
    sys.exit(0 if state else 1)
if command == "new-session":
    state = {"panes": 1, "windows": 1, "directory": args[args.index("-c") + 1]}
elif command == "list-panes":
    print("\\n".join(f"%{i}" for i in range(state["panes"])))
elif command == "list-windows":
    print("\\n".join(f"@{i}" for i in range(state["windows"])))
elif command == "split-window":
    assert args[args.index("-c") + 1] == state["directory"]
    state["panes"] += 1
elif command == "new-window":
    assert args[args.index("-c") + 1] == state["directory"]
    state["windows"] += 1
elif command == "select-layout":
    assert args[-1] == "tiled"
elif command == "attach-session":
    state["attached"] = True
else:
    raise AssertionError(command)
state_file.write_text(json.dumps(state))
""")
    fake.chmod(0o755)
    state_file = tmp_path / "state.json"
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "MUX_TEST_STATE": str(state_file)}
    context = Context.from_identifier("projects/o'neil", "/srv space", ("projects",))
    for count in (1, 3, 2, 3):
        subprocess.run(["sh", "-c", build_tmux_command(context, terminals=count, layout=layout)], env=env, check=True)
    import json
    state = json.loads(state_file.read_text())
    assert state[layout.value] == 3
    assert state["directory"] == context.remote_path
    assert state["attached"]
