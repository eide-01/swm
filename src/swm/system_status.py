"""Read-only Linux system summary for local and SSH sources."""

from __future__ import annotations

from dataclasses import dataclass
import shlex

from .config import Config
from .ssh import run_ssh


@dataclass(frozen=True)
class SystemStatus:
    cpu: str = "Unavailable"
    load: str = "Unavailable"
    memory: str = "Unavailable"
    storage: str = "Unavailable"
    uptime: str = "Unavailable"
    updates: str = "Unavailable"
    events: tuple[str, ...] | None = None


def collect_system_status(config: Config, include_slow: bool = True) -> SystemStatus:
    """Collect bounded output without privileged commands or package index updates.

    Journal output is limited to the latest 100 visible entries; None means the
    journal could not be read, whereas an empty tuple means no matching entries.
    """
    root = shlex.quote(config.root)
    script = r'''export LC_ALL=C
if [ "$(uname -s 2>/dev/null)" != Linux ]; then exit 0; fi
cpu1=$(awk '/^cpu / {idle=$5+$6; total=0; for(i=2;i<=NF;i++) total+=$i; print idle, total; exit}' /proc/stat 2>/dev/null)
sleep 0.2
cpu2=$(awk '/^cpu / {idle=$5+$6; total=0; for(i=2;i<=NF;i++) total+=$i; print idle, total; exit}' /proc/stat 2>/dev/null)
awk -v a="$cpu1" -v b="$cpu2" 'BEGIN {split(a,x); split(b,y); d=y[2]-x[2]; if(d>0) printf "cpu=%.0f%%\n", 100*(1-(y[1]-x[1])/d)}'
awk '{printf "load=%s %s %s\n",$1,$2,$3; exit}' /proc/loadavg 2>/dev/null
awk '/^MemTotal:/ {t=$2} /^MemAvailable:/ {a=$2; found=1} END {if(t && found) printf "memory=%.1f / %.1f GiB\n",(t-a)/1048576,t/1048576}' /proc/meminfo 2>/dev/null
df -Pk -- ROOT 2>/dev/null | awk 'NR==2 {printf "storage=%.1f / %.1f GiB (%s)\n",$3/1048576,$2/1048576,$5}'
awk '{d=int($1/86400); h=int(($1%86400)/3600); printf "uptime=%dd %dh\n",d,h; exit}' /proc/uptime 2>/dev/null
if [ "SLOW" = yes ] && command -v apt >/dev/null 2>&1; then
  updates=$(apt list --upgradable 2>/dev/null) && printf 'updates=%s (apt, cached)\n' "$(printf '%s\n' "$updates" | awk 'NR>1 && /\[upgradable/ {n++} END {print n+0}')"
fi
if [ "SLOW" = yes ] && command -v journalctl >/dev/null 2>&1; then
  logs=$(journalctl --no-pager -p err --since '24 hours ago' -n 100 -o short-iso --quiet 2>/dev/null) && {
    printf 'events-begin\n'
    printf '%s\n' "$logs" | head -c 32768
    printf '\nevents-end\n'
  }
fi
'''.replace("ROOT", root).replace('"SLOW"', '"yes"' if include_slow else '"no"')
    output = run_ssh(config, script, timeout=15).stdout
    fields: dict[str, str] = {}
    events: list[str] | None = None
    in_events = False
    for line in output.splitlines():
        if line == "events-begin":
            events, in_events = [], True
        elif line == "events-end":
            in_events = False
        elif in_events and events is not None:
            if line.strip():
                events.append(line[:1000])
        elif "=" in line:
            key, value = line.split("=", 1)
            if key in {"cpu", "load", "memory", "storage", "uptime", "updates"} and value:
                fields[key] = value[:120]
    return SystemStatus(**fields, events=tuple(events) if events is not None and not in_events else None)
