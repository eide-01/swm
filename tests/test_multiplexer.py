import os
import shlex
import socket
import shutil
import subprocess
import tempfile
import time

import pytest

from swm.contexts import Context
from swm.multiplexer import Layout, SOCKET, build_tmux_command, session_name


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


@pytest.mark.parametrize("count", [0, -1, True])
def test_invalid_count(count):
    context = Context.from_identifier(".", "/srv", ("projects",))
    with pytest.raises(ValueError):
        build_tmux_command(context, terminals=count)


def test_missing_tmux_is_reported(tmp_path):
    context = Context.from_identifier(".", "/srv", ("projects",))
    result = subprocess.run(["/bin/sh", "-c", build_tmux_command(context).replace("sh -c", "/bin/sh -c", 1)], env={**os.environ, "PATH": str(tmp_path)}, capture_output=True, text=True)
    assert result.returncode == 127
    assert "tmux is required" in result.stderr


def test_missing_flock_is_reported(tmp_path):
    (tmp_path / "tmux").write_text("#!/bin/sh\nexit 0\n")
    (tmp_path / "tmux").chmod(0o755)
    context = Context.from_identifier(".", "/srv", ("projects",))
    command = build_tmux_command(context).replace("sh -c", "/bin/sh -c", 1)
    result = subprocess.run(["/bin/sh", "-c", command], env={**os.environ, "PATH": str(tmp_path)}, capture_output=True, text=True)
    assert result.returncode == 127
    assert "flock is required" in result.stderr


def test_missing_opencode_is_reported(tmp_path):
    fake = tmp_path / "tmux"
    fake.write_text("#!/bin/sh\nexit 1\n")
    fake.chmod(0o755)
    shell = tmp_path / "shell"
    shell.write_text("#!/bin/sh\nexit 1\n")
    shell.chmod(0o755)
    context = Context.from_identifier(".", "/srv", ("projects",))
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "HOME": str(tmp_path), "SHELL": str(shell)}
    result = subprocess.run(["sh", "-c", build_tmux_command(context, opencode=True, attach=False)], env=env, capture_output=True, text=True)
    assert result.returncode == 127
    assert "opencode is not available" in result.stderr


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
    root = tmp_path / "work 'space;$#literal"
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
        command = build_tmux_command(context, terminals=1, layout=layout, attach=False)
        workers = [subprocess.Popen(["sh", "-c", command], env=env) for _ in range(8)]
        assert all(worker.wait(timeout=20) == 0 for worker in workers)
        original = terminals()
        launch(2)
        if layout == Layout.PANES:
            coords = [tuple(map(int, line.split())) for line in mux("list-panes", "-t", f"={session}:", "-F", "#{pane_left} #{pane_top}").splitlines()]
            assert len({x for x, _ in coords}) == 2 and len({y for _, y in coords}) == 1
        command = build_tmux_command(context, terminals=3, layout=layout, attach=False)
        workers = [subprocess.Popen(["sh", "-c", command], env=env) for _ in range(8)]
        assert all(worker.wait(timeout=20) == 0 for worker in workers)
        expanded = terminals()
        assert len(expanded) == 3 and set(original) <= set(expanded)
        launch(2)
        assert terminals() == expanded
        launch(3)
        assert terminals() == expanded
        launch(4)
        expanded = terminals()
        assert len(expanded) == 4
        if layout == Layout.PANES:
            coords = [tuple(map(int, line.split())) for line in mux("list-panes", "-t", f"={session}:", "-F", "#{pane_left} #{pane_top}").splitlines()]
            assert len({x for x, _ in coords}) == len({y for _, y in coords}) == 2
            assert len(set(coords)) == 4
        launch(2)
        assert terminals() == expanded
        assert set(mux("list-panes", "-s", "-t", f"={session}:", "-F", "#{pane_current_path}").splitlines()) == {str(root)}
        assert mux("show-option", "-v", "-t", session, "@swm_identifier") == "."
        assert mux("show-option", "-v", "-t", session, "@swm_mode") == "shell"
        # OpenCode has its own persistent session; its additional terminals are shells.
        opencode = tmp_path / "opencode"
        opencode.write_text("#!/bin/sh\nexec sleep 60\n")
        opencode.chmod(0o755)
        env["PATH"] = f"{tmp_path}:{env['PATH']}"
        subprocess.run(["sh", "-c", build_tmux_command(context, terminals=3, layout=layout, opencode=True, attach=False)], env=env, check=True)
        other = session_name(context, opencode=True)
        assert mux("show-option", "-v", "-t", other, "@swm_mode") == "opencode"
        assert len(mux("list-panes", "-s", "-t", f"={other}:", "-F", "#{pane_id}").splitlines()) == 3
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            paths = set(mux("list-panes", "-s", "-t", f"={other}:", "-F", "#{pane_current_path}").splitlines())
            if paths == {str(root)}:
                break
            time.sleep(0.05)
        assert paths == {str(root)}
        assert terminals() == expanded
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
assert sys.argv[1:3] == ["-L", "swm"]
command, *args = sys.argv[3:]
if command == "has-session":
    sys.exit(0 if state else 1)
if command == "new-session":
    state = {"panes": 1, "windows": 1, "directory": args[args.index("-c") + 1]}
elif command == "set-option":
    state[args[-2]] = args[-1]
elif command == "display-message":
    print("80 24" if "window_width" in args[-1] else "original-layout")
elif command == "list-panes":
    if "pane_width" in args[-1]:
        print("\\n".join(f"%{i} 80 24" for i in range(state["panes"])))
    elif args[-1] == "#{pane_left} #{pane_top}":
        print("0 0\\n40 0\\n0 12\\n" + ("80 0" if os.environ.get("MUX_BAD_GRID") else "40 12"))
    else:
        print("\\n".join(f"%{i}" for i in range(state["panes"])))
elif command == "list-windows":
    print("\\n".join(f"@{i}" for i in range(state["windows"])))
elif command == "split-window":
    if os.environ.get("MUX_FAIL_GROWTH"):
        sys.exit(42)
    assert args[args.index("-c") + 1] == state["directory"]
    state["panes"] += 1
    print(f"%{state['panes'] - 1}")
elif command == "new-window":
    if os.environ.get("MUX_FAIL_GROWTH"):
        sys.exit(42)
    assert args[args.index("-c") + 1] == state["directory"]
    state["windows"] += 1
elif command == "select-layout":
    if os.environ.get("MUX_BAD_GRID") and args[-1] != "original-layout":
        sys.exit(1)
    state.setdefault("layouts", []).append(args[-1])
elif command == "kill-pane":
    state["panes"] -= 1
elif command == "attach-session":
    state["attached"] = True
else:
    raise AssertionError(command)
state_file.write_text(json.dumps(state))
""")
    fake.chmod(0o755)
    state_file = tmp_path / "state.json"
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "MUX_TEST_STATE": str(state_file), "HOME": str(tmp_path)}
    context = Context.from_identifier("projects/o'neil", "/srv space", ("projects",))
    subprocess.run(["sh", "-c", build_tmux_command(context, terminals=1, layout=layout)], env=env, check=True)
    failed = subprocess.run(["sh", "-c", build_tmux_command(context, terminals=3, layout=layout, attach=False)], env={**env, "MUX_FAIL_GROWTH": "1"})
    assert failed.returncode != 0
    for count in (3, 2, 3, 4, 2, 4):
        subprocess.run(["sh", "-c", build_tmux_command(context, terminals=count, layout=layout)], env=env, check=True, timeout=10)
    import json
    state = json.loads(state_file.read_text())
    assert state[layout.value] == 4
    if layout == Layout.PANES:
        assert len(state["layouts"]) >= 3
    assert state["directory"] == context.remote_path
    assert state["attached"]
    assert state["@swm_identifier"] == context.identifier
    assert state["@swm_mode"] == "shell"
    if layout == Layout.PANES:
        # Failure must not attach or leave a fourth pane that masks the error
        # on the next invocation.
        state_file.unlink()
        subprocess.run(["sh", "-c", build_tmux_command(context, terminals=3, attach=False)], env=env, check=True)
        failed = subprocess.run(["sh", "-c", build_tmux_command(context, terminals=4)], env={**env, "MUX_BAD_GRID": "1"}, capture_output=True, text=True)
        assert failed.returncode != 0
        assert "too small" in failed.stderr
        state = json.loads(state_file.read_text())
        assert state["panes"] == 3 and not state.get("attached")
        subprocess.run(["sh", "-c", build_tmux_command(context, terminals=4, attach=False)], env=env, check=True)
        assert json.loads(state_file.read_text())["panes"] == 4


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux not installed")
@pytest.mark.parametrize("count,rows,expected", [(2, 1, [1, 1]), (2, 2, [1, 1]), (2, 4, [1, 1]), (3, 2, [2, 1]), (5, 2, [2, 2, 1]), (6, 2, [2, 2, 2]), (7, 2, [2, 2, 2, 1]), (5, 3, [3, 2]), (5, 1, [1, 1, 1, 1, 1])])
def test_real_tmux_column_grid(tmp_path, count, rows, expected):
    from collections import defaultdict
    env = {**os.environ, "TMUX_TMPDIR": str(tmp_path), "HOME": str(tmp_path), "SHELL": "/bin/sh"}
    env.pop("TMUX", None)
    context = Context.from_identifier(".", str(tmp_path), ("projects",))
    target = f"={session_name(context)}:"
    def mux(*args):
        return subprocess.check_output(["tmux", "-L", SOCKET, *args], env=env, text=True).strip()
    try:
        subprocess.run(["sh", "-c", build_tmux_command(context, terminals=count, pane_rows=rows, attach=False)], env=env, check=True)
        info = mux("list-panes", "-t", target, "-F", "#{pane_left} #{pane_top} #{pane_width} #{pane_height}")
        columns = defaultdict(list)
        for line in info.splitlines():
            x, y, width, height = map(int, line.split())
            columns[x].append((y, width, height))
        assert [len(columns[x]) for x in sorted(columns)] == expected
        widths = [columns[x][0][1] for x in sorted(columns)]
        assert max(widths) - min(widths) <= 1
        window_height = int(mux("display-message", "-p", "-t", target, "#{window_height}"))
        for column in columns.values():
            assert len({width for _, width, _ in column}) == 1
            assert sum(height for _, _, height in column) + len(column) - 1 == window_height
    finally:
        subprocess.run(["tmux", "-L", SOCKET, "kill-server"], env=env, capture_output=True)


@pytest.mark.parametrize("rows", [0, -1, True, "2"])
def test_invalid_pane_rows(rows):
    context = Context.from_identifier(".", "/srv", ("projects",))
    with pytest.raises(ValueError):
        build_tmux_command(context, pane_rows=rows)


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux not installed")
def test_real_tmux_failed_growth_restores_layout_and_panes(tmp_path):
    env = {**os.environ, "TMUX_TMPDIR": str(tmp_path), "HOME": str(tmp_path), "SHELL": "/bin/sh"}
    env.pop("TMUX", None)
    context = Context.from_identifier(".", str(tmp_path), ("projects",))
    target = f"={session_name(context)}:"
    def mux(*args):
        return subprocess.check_output(["tmux", "-L", SOCKET, *args], env=env, text=True).strip()
    try:
        subprocess.run(["sh", "-c", build_tmux_command(context, terminals=3, attach=False)], env=env, check=True)
        old_layout = mux("display-message", "-p", "-t", target, "#{window_layout}")
        old_panes = set(mux("list-panes", "-t", target, "-F", "#{pane_id}").splitlines())
        result = subprocess.run(["sh", "-c", build_tmux_command(context, terminals=100, attach=False)], env=env, capture_output=True, text=True)
        assert result.returncode != 0
        assert "too small" in result.stderr
        assert mux("display-message", "-p", "-t", target, "#{window_layout}") == old_layout
        assert set(mux("list-panes", "-t", target, "-F", "#{pane_id}").splitlines()) == old_panes
    finally:
        subprocess.run(["tmux", "-L", SOCKET, "kill-server"], env=env, capture_output=True)
