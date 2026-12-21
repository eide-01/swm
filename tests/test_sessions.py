import os
import shlex
import subprocess
from types import SimpleNamespace

import pytest

from swm.config import Config
from swm.contexts import Context
from swm.errors import InvalidContextError, SSHError
from swm.multiplexer import session_name
from swm.sessions import SessionInfo, SessionMode, attach_session, list_sessions


@pytest.fixture
def config():
    return Config("host", "user", "/project root's #1", ("dev",), frozenset())


def name(config, identifier, mode="shell"):
    context = Context.from_identifier(identifier, config.root, config.allowed_domains)
    return session_name(context, opencode=mode == "opencode")


def test_list_validates_metadata_and_preserves_undiscovered(monkeypatch, config):
    rows = [
        f"{name(config, 'dev/old')}\tdev/old\tshell\t0",
        f"{name(config, 'dev/old', 'opencode')}\tdev/old\topencode\t2",
        "foreign\tdev/old\tshell\t1",
        f"{name(config, 'dev/old')}\tdev/old\tunknown\t1",
        f"{name(config, 'dev/old')}\tdev/old\tshell\tbad",
        "other\tbad\tmetadata",
        "evil\nname\tdev/old\tshell\t1",
    ]
    monkeypatch.setattr("swm.sessions.run_ssh", lambda *_: SimpleNamespace(stdout="\n".join(rows)))
    assert list_sessions(config) == [SessionInfo("dev/old", SessionMode.SHELL, False),
                                     SessionInfo("dev/old", SessionMode.OPENCODE, True)]


def test_list_propagates_ssh_errors(monkeypatch, config):
    def fail(*args):
        raise SSHError("permission denied")
    monkeypatch.setattr("swm.sessions.run_ssh", fail)
    with pytest.raises(SSHError, match="permission denied"):
        list_sessions(config)


@pytest.mark.parametrize("diagnostic,code", [("no server running on /tmp/tmux-1/swm", 0),
    ("error connecting to /tmp/tmux-1/swm (No such file or directory)", 0),
    ("error connecting to /tmp/tmux-1/swm (Permission denied)", 1)])
def test_list_remote_server_errors(monkeypatch, config, tmp_path, diagnostic, code):
    tmux = tmp_path / "tmux"
    tmux.write_text("#!/bin/sh\nprintf '%s\\n' " + shlex.quote(diagnostic) + " >&2\nexit 1\n")
    tmux.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    def local(config, command):
        result = subprocess.run(command, shell=True, text=True, capture_output=True)
        if result.returncode:
            raise SSHError(result.stderr)
        return result
    monkeypatch.setattr("swm.sessions.run_ssh", local)
    if code:
        with pytest.raises(SSHError, match="Permission denied"):
            list_sessions(config)
    else:
        assert list_sessions(config) == []


@pytest.mark.parametrize("mode", ["shell", "opencode"])
def test_attach_is_exact_and_quotes_arguments(monkeypatch, config, mode):
    commands = []
    monkeypatch.setattr("swm.sessions.run_ssh_interactive", lambda c, cmd: commands.append(cmd) or 0)
    identifier = "dev/a'#$;x"
    assert attach_session(config, identifier, mode) == 0
    args = shlex.split(commands[0])
    assert args[-3:] == [name(config, identifier, mode), identifier, mode]
    assert 'attach-session -t "=$session"' in args[2]
    assert "new-session" not in args[2]


@pytest.mark.parametrize("metadata,status,attached", [
    ("dev/a'#$;x shell", 0, True),
    ("dev/a'#$;x opencode", 0, False),
    ("dev/other shell", 0, False),
    ("", 1, False),
])
def test_attach_checks_remote_metadata_before_attaching(tmp_path, config, metadata, status, attached):
    from swm.sessions import _ATTACH

    tmux = tmp_path / "tmux"
    tmux.write_text("""#!/bin/sh
case "$3" in
  display-message) printf '%s\\n' "$TEST_METADATA"; exit "$TEST_STATUS" ;;
  attach-session) printf '%s\\n' "$5" > "$TEST_ATTACHED" ;;
  *) exit 99 ;;
esac
""")
    tmux.chmod(0o755)
    marker = tmp_path / "attached"
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}",
           "TEST_METADATA": metadata, "TEST_STATUS": str(status), "TEST_ATTACHED": str(marker)}
    result = subprocess.run(["sh", "-c", _ATTACH, "swm-attach", "exact-name", "dev/a'#$;x", "shell"],
                            env=env, capture_output=True, text=True)
    assert (result.returncode == 0) is attached
    assert marker.exists() is attached
    if attached:
        assert marker.read_text().strip() == "=exact-name"
    else:
        assert "Managed tmux session not found" in result.stderr


def test_attach_errors(monkeypatch, config):
    monkeypatch.setattr("swm.sessions.run_ssh_interactive", lambda *_: 1)
    with pytest.raises(SSHError, match="Unable to attach"):
        attach_session(config, "dev/missing")
    with pytest.raises(ValueError):
        attach_session(config, "dev/missing", "bad;command")
    with pytest.raises(InvalidContextError):
        attach_session(config, "../bad")
