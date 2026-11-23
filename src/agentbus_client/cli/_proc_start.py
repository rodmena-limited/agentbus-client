from __future__ import annotations

import contextlib
import os
import subprocess
import time
from pathlib import Path

PIDFILE_SLACK_SECONDS = 2.0
_ETIME_FIELDS = (2, 3)


def _linux_start(pid: int) -> float | None:
    with contextlib.suppress(OSError, ValueError, IndexError):
        stat = Path(f"/proc/{pid}/stat").read_text()
        ticks = int(stat.rsplit(")", 1)[1].split()[19])
        for line in Path("/proc/stat").read_text().splitlines():
            if line.startswith("btime "):
                return int(line.split()[1]) + ticks / os.sysconf("SC_CLK_TCK")
    return None


def _elapsed_seconds(text: str) -> int | None:
    days = 0
    if "-" in text:
        head, text = text.split("-", 1)
        if not head.isdigit():
            return None
        days = int(head)
    parts = text.split(":")
    if len(parts) not in _ETIME_FIELDS or not all(p.isdigit() for p in parts):
        return None
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + int(part)
    return days * 86400 + seconds


def _ps_start(pid: int) -> float | None:
    try:
        out = subprocess.run(
            ["ps", "-o", "etime=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    elapsed = _elapsed_seconds(out)
    return None if elapsed is None else time.time() - elapsed


def process_start(pid: int) -> float | None:
    if Path("/proc/stat").exists():
        return _linux_start(pid)
    return _ps_start(pid)


def started_before(pid: int, pidfile: Path) -> bool:
    start = process_start(pid)
    if start is None:
        return False
    try:
        written = pidfile.stat().st_mtime
    except OSError:
        return False
    return start <= written + PIDFILE_SLACK_SECONDS
