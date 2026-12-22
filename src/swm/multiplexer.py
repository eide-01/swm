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
rows=$8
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
        if [ "$current" -lt "$count" ]; then
            old_layout=$(mux display-message -p -t "$target" '#{window_layout}')
            created=""
            rollback() {
                for pane in $created; do mux kill-pane -t "$pane" || :; done
                mux select-layout -t "$target" "$old_layout" >/dev/null || :
            }
            # Restore the previous state even if an unexpected command fails.
            trap 'rollback' 0
            trap 'exit 1' HUP INT TERM
            while [ "$current" -lt "$count" ]; do
                # Split the largest available pane, then arrange every pane into
                # the requested column-first grid. Keep IDs to undo partial work.
                candidate=$(mux list-panes -t "$target" -F '#{pane_id} #{pane_width} #{pane_height}' | awk '
                    ($2 >= 3 || $3 >= 3) && $2*$3 > best {best=$2*$3; id=$1; dir=($2 >= $3 && $2 >= 3 || $3 < 3) ? "-h" : "-v"}
                    END {if (id != "") print id, dir}')
                if [ -z "$candidate" ]; then
                    echo "Unable to arrange tmux panes; window may be too small." >&2
                    exit 1
                fi
                set -- $candidate
                if ! new_pane=$(mux split-window -d -P -F '#{pane_id}' "$2" -t "$1" -c "$start_dir"); then
                    echo "Unable to create tmux pane; window may be too small." >&2
                    exit 1
                fi
                created="$new_pane $created"
                current=$((current + 1))
                size=$(mux display-message -p -t "$target" '#{window_width} #{window_height}')
                panes=$(mux list-panes -t "$target" -F '#{pane_id}')
                # Construct a tmux layout tree with equal-width columns, and
                # compute its standard 16-bit layout checksum (POSIX awk).
                new_layout=$(printf '%s\n' "$panes" | awk -v size="$size" -v rows="$rows" '
                    { sub(/^%/, "", $0); ids[NR]=$0 }
                    END {
                        split(size, dim, " "); w=dim[1]; h=dim[2]; n=NR
                        # Two panes are side by side, regardless of pane_rows.
                        if (n == 2) rows=1
                        cols=int((n-1)/rows)+1; usable=w-cols+1
                        if (usable < cols) exit 1
                        x=0; used=0; body=""
                        for (c=0; c<cols; c++) {
                            cw=int(usable/cols)+(c < usable%cols); r=(n-used < rows ? n-used : rows)
                            vh=h-r+1; if (vh < r) exit 1
                            children=""; y=0
                            for (j=0; j<r; j++) {
                                ph=int(vh/r)+(j < vh%r)
                                cell=sprintf("%dx%d,%d,%d,%s",cw,ph,x,y,ids[++used])
                                children=children (j ? "," : "") cell; y+=ph+1
                            }
                            col=(r == 1 ? children : sprintf("%dx%d,%d,0[%s]",cw,h,x,children))
                            body=body (c ? "," : "") col; x+=cw+1
                        }
                        layout=(cols == 1 ? body : sprintf("%dx%d,0,0{%s}",w,h,body))
                        chars="0123456789x,{}[]"; sum=0
                        for (i=1; i<=length(layout); i++) {
                            ch=substr(layout,i,1); pos=index(chars,ch)
                            if (pos<=10) ascii=47+pos
                            else if (ch=="x") ascii=120
                            else if (ch==",") ascii=44
                            else if (ch=="{") ascii=123
                            else if (ch=="}") ascii=125
                            else if (ch=="[") ascii=91
                            else ascii=93
                            sum=int(sum/2)+(sum%2)*32768; sum=(sum+ascii)%65536
                        }
                        printf "%04x,%s",sum,layout
                    }') || {
                    echo "Unable to arrange tmux panes; window may be too small." >&2
                    exit 1
                }
                if ! mux select-layout -t "$target" "$new_layout" >/dev/null; then
                    echo "Unable to arrange tmux panes; window may be too small." >&2
                    exit 1
                fi
            done
            trap - 0 HUP INT TERM
        fi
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
    pane_rows: int = 2,
) -> str:
    """Create or resume a workspace containing at least the requested terminals."""
    if type(terminals) is not int or terminals < 1:
        raise ValueError("terminals must be a positive integer")
    if type(pane_rows) is not int or pane_rows < 1:
        raise ValueError("pane_rows must be a positive integer")
    layout = Layout(layout)
    mode = agent or ("opencode" if opencode else "shell")
    if mode != "shell" and not valid_agent(mode):
        raise ValueError("invalid agent name")
    # tmux expands formats in start directories; escape literal hash characters.
    start_dir = context.remote_path.replace("#", "##")
    return shlex.join([
        "sh", "-c", _SETUP, "swm-tmux", session_name(context, agent=mode),
        start_dir, str(terminals), layout.value, mode,
        "yes" if attach else "no", context.identifier, str(pane_rows),
    ])
