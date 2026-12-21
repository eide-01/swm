"""Build remote tmux commands; no local tmux installation is needed."""

from __future__ import annotations

import hashlib
import re
import shlex
from enum import Enum

from .contexts import Context

SOCKET = "d11-workspace"


class Layout(str, Enum):
    PANES = "panes"
    WINDOWS = "windows"


def session_name(context: Context, *, opencode: bool = False) -> str:
    """Generate a stable, safe name, even for similar directory names."""
    label = re.sub(r"[^a-zA-Z0-9_-]", "-", context.identifier).strip("-") or "root"
    digest = hashlib.sha256(context.remote_path.encode()).hexdigest()[:16]
    mode = "opencode" if opencode else "shell"
    return f"{label[:48]}-{digest}-{mode}"


_SETUP = """set -eu
session=$1
start_dir=$2
count=$3
layout=$4
mode=$5
attach=$6
mux() { tmux -L d11-workspace "$@"; }

if ! command -v tmux >/dev/null 2>&1; then
    echo "tmux is required on the remote server (sudo apt install tmux)." >&2
    exit 127
fi

if ! mux has-session -t "=$session" 2>/dev/null; then
    if [ "$mode" = opencode ]; then
        if ! "${SHELL:-/bin/bash}" -ic 'command -v opencode >/dev/null 2>&1' </dev/null; then
            echo "OpenCode is not available on the remote server." >&2
            exit 127
        fi
        mux new-session -d -s "$session" -c "$start_dir" 'exec "${SHELL:-/bin/bash}" -ic "exec opencode"' ||
            mux has-session -t "=$session"
    else
        mux new-session -d -s "$session" -c "$start_dir" ||
            mux has-session -t "=$session"
    fi
fi

if [ "$count" -gt 1 ]; then
    if [ "$layout" = panes ]; then
        target="=$session:"
        panes=$(mux list-panes -t "$target" -F '#{pane_id}')
        current=$(printf '%s\n' "$panes" | wc -l)
        while [ "$current" -lt "$count" ]; do
            mux split-window -d -t "$target" -c "$start_dir"
            mux select-layout -t "$target" tiled >/dev/null
            current=$((current + 1))
        done
    else
        windows=$(mux list-windows -t "=$session" -F '#{window_id}')
        current=$(printf '%s\n' "$windows" | wc -l)
        while [ "$current" -lt "$count" ]; do
            mux new-window -d -t "=$session:" -c "$start_dir"
            current=$((current + 1))
        done
    fi
fi
if [ "$attach" = yes ]; then
    exec tmux -L d11-workspace attach-session -t "=$session"
fi
"""


def build_tmux_command(
    context: Context,
    *,
    terminals: int = 1,
    layout: Layout = Layout.PANES,
    opencode: bool = False,
    attach: bool = True,
) -> str:
    """Create or resume a workspace containing at least the requested terminals."""
    if not 1 <= terminals <= 3:
        raise ValueError("terminals must be between 1 and 3")
    layout = Layout(layout)
    # tmux expands formats in start directories; escape literal hash characters.
    start_dir = context.remote_path.replace("#", "##")
    return shlex.join([
        "sh", "-c", _SETUP, "d11-tmux", session_name(context, opencode=opencode),
        start_dir, str(terminals), layout.value, "opencode" if opencode else "shell",
        "yes" if attach else "no",
    ])
