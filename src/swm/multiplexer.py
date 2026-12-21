"""Build remote tmux commands; no local tmux installation is needed."""

from __future__ import annotations

import hashlib
import re
import shlex
from enum import Enum

from .config import valid_agent
from .contexts import Context

SOCKET = "swm"


class Layout(str, Enum):
    PANES = "panes"
    WINDOWS = "windows"


def session_name(context: Context, *, opencode: bool = False, agent: str | None = None) -> str:
    """Generate a stable, safe name, even for similar directory names."""
    label = re.sub(r"[^a-zA-Z0-9_-]", "-", context.identifier).strip("-") or "root"
    digest = hashlib.sha256(context.remote_path.encode()).hexdigest()[:16]
    mode = agent or ("opencode" if opencode else "shell")
    if mode != "shell" and not valid_agent(mode):
        raise ValueError("invalid agent name")
    return f"{label[:48]}-{digest}-{mode}"


_SETUP = """set -eu
session=$1
start_dir=$2
count=$3
layout=$4
mode=$5
attach=$6
identifier=$7
mux() { tmux -L swm "$@"; }

if ! command -v tmux >/dev/null 2>&1; then
    echo "tmux is required on the remote server (sudo apt install tmux)." >&2
    exit 127
fi
if ! command -v flock >/dev/null 2>&1; then
    echo "flock is required on the remote server (install util-linux)." >&2
    exit 127
fi

# A kernel lock is released on interruption, unlike a persistent lock directory.
# Never remove lock files: waiters must continue to lock the same inode.
lock_dir=${HOME:?HOME is required}/.cache/swm/locks
mkdir -p "$lock_dir"
exec 9>"$lock_dir/$session.lock"
flock -x 9

if ! mux has-session -t "=$session" 2>/dev/null; then
    if [ "$mode" != shell ]; then
        if ! "${SHELL:-/bin/bash}" -ic "command -v $mode >/dev/null 2>&1" </dev/null; then
            echo "$mode is not available on the remote server." >&2
            exit 127
        fi
        agent_command='exec "${SHELL:-/bin/bash}" -ic "exec '"$mode"'"'
        mux new-session -d -s "$session" -c "$start_dir" "$agent_command" ';' set-option -t "$session" @swm_identifier "$identifier" ';' set-option -t "$session" @swm_mode "$mode"
    else
        mux new-session -d -s "$session" -c "$start_dir" ';' set-option -t "$session" @swm_identifier "$identifier" ';' set-option -t "$session" @swm_mode "$mode"
    fi
fi
# Repair metadata after an interrupted or older setup on the swm socket.
mux set-option -t "$session" @swm_identifier "$identifier"
mux set-option -t "$session" @swm_mode "$mode"

if [ "$count" -gt 1 ]; then
    if [ "$layout" = panes ]; then
        target="=$session:"
        panes=$(mux list-panes -t "$target" -F '#{pane_id}')
        current=$(printf '%s\n' "$panes" | wc -l)
        while [ "$current" -lt "$count" ]; do
            # Rebalance only when growing; an already sufficient workspace keeps
            # its user-customized layout. A failed split/layout stops before attach.
            new_pane=$(mux split-window -d -P -F '#{pane_id}' -t "$target" -c "$start_dir")
            current=$((current + 1))
            case "$current" in
                2) preset=even-horizontal ;;
                3) preset=main-vertical ;;
                4) preset=tiled ;;
            esac
            if ! mux select-layout -t "$target" "$preset" >/dev/null; then
                mux kill-pane -t "$new_pane"
                echo "Unable to arrange tmux panes; window may be too small." >&2
                exit 1
            fi
            if [ "$current" -eq 4 ]; then
                # tiled is size-dependent: reject anything other than a 2x2 grid.
                if ! mux list-panes -t "$target" -F '#{pane_left} #{pane_top}' | awk '
                    { x[$1]=1; y[$2]=1; cell[$1 SUBSEP $2]=1; n++ }
                    END {
                        for (i in x) nx++
                        for (i in y) ny++
                        for (i in cell) nc++
                        exit !(n == 4 && nx == 2 && ny == 2 && nc == 4)
                    }'; then
                    mux kill-pane -t "$new_pane"
                    echo "tmux window is too small for a 2x2 pane layout." >&2
                    exit 1
                fi
            fi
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
flock -u 9
exec 9>&-
if [ "$attach" = yes ]; then
    exec tmux -L swm attach-session -t "=$session"
fi
"""


def build_tmux_command(
    context: Context,
    *,
    terminals: int = 1,
    layout: Layout = Layout.PANES,
    opencode: bool = False,
    agent: str | None = None,
    attach: bool = True,
) -> str:
    """Create or resume a workspace containing at least the requested terminals."""
    if not 1 <= terminals <= 4:
        raise ValueError("terminals must be between 1 and 4")
    layout = Layout(layout)
    mode = agent or ("opencode" if opencode else "shell")
    if mode != "shell" and not valid_agent(mode):
        raise ValueError("invalid agent name")
    # tmux expands formats in start directories; escape literal hash characters.
    start_dir = context.remote_path.replace("#", "##")
    return shlex.join([
        "sh", "-c", _SETUP, "swm-tmux", session_name(context, agent=mode),
        start_dir, str(terminals), layout.value, mode,
        "yes" if attach else "no", context.identifier,
    ])
