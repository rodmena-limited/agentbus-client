"""#106 (SPECS/0106): a foreground `agentbus watch` that names no agent.

The watcher takes its agent from .agentbus/agent or the environment and writes
`{agent}-{state}.pid` itself. Before the fix its argv failed the identity check,
so watch-check did not list it and _watch_pids deleted its live pidfile.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import time
from typing import TYPE_CHECKING

import pytest

from agentbus_client import cli
from agentbus_client.cli import _proc_start, _watch_argv, _watch_runtime

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

AGENT = f"zz-unnamed-{secrets.token_hex(3)}"
OTHER = f"zz-other-{secrets.token_hex(3)}"
STATE = f"watch-ws-{AGENT}.json"


@pytest.fixture
def spawn(tmp_path: Path) -> Iterator[Callable[..., subprocess.Popen[bytes]]]:
    procs: list[subprocess.Popen[bytes]] = []
    script = tmp_path / "bin" / "agentbus"
    script.parent.mkdir()
    script.write_text("import time\ntime.sleep(60)\n")

    def _spawn(*args: str) -> subprocess.Popen[bytes]:
        proc = subprocess.Popen([sys.executable, str(script), *args])
        procs.append(proc)
        time.sleep(0.3)
        return proc

    yield _spawn
    for proc in procs:
        proc.kill()
        proc.wait()


def _register(pid: int, state: str = STATE) -> Path:
    path = _watch_runtime._watch_pidfile(AGENT, state)
    path.write_text(str(pid))
    return path


@pytest.mark.parametrize(
    ("argv", "is_watch", "agent"),
    [
        (["agentbus", "watch"], True, None),
        (["agentbus", "watch", "--once"], True, None),
        (["agentbus", "--agent", "A", "watch"], True, "A"),
        (["agentbus", "--agent=A", "watch"], True, "A"),
        (["agentbus", "--json", "--api-key", "k", "--base-url=u", "watch"], True, None),
        (["agentbus", "--agent", "A", "watch", "--agent", "B"], True, "B"),
        (["agentbus", "--agent"], False, None),
        (["agentbus", "--bogus", "watch"], False, None),
        (["agentbus", "--agent", "A", "watch-status"], False, None),
        (["bash", "-c", "agentbus watch"], False, None),
    ],
)
def test_argv_grammar_with_global_options(
    argv: list[str], *, is_watch: bool, agent: str | None
) -> None:
    assert _watch_argv._parse_watch(argv) == (is_watch, agent)
    assert _watch_argv.is_unnamed_watch(argv) is (is_watch and agent is None)


def test_an_unnamed_foreground_watcher_is_listed_by_watch_check(
    spawn: Callable[..., subprocess.Popen[bytes]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proc = spawn("watch")
    path = _register(proc.pid)
    monkeypatch.setenv("AGENTBUS_AGENT", AGENT)
    assert cli.main(["watch-check", "--harness", "omo"]) == 4
    assert f"agentbus watch, pid {proc.pid} [{path.name}]" in capsys.readouterr().out
    assert path.exists()
    assert _watch_runtime._watch_pid(AGENT, STATE) == proc.pid


def test_watch_stop_stops_an_unnamed_foreground_watcher(
    spawn: Callable[..., subprocess.Popen[bytes]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    proc = spawn("watch")
    path = _register(proc.pid)
    monkeypatch.setenv("AGENTBUS_AGENT", AGENT)
    assert cli.main(["watch-stop"]) == 0
    assert proc.wait(timeout=10) != 0
    assert f"stopped watcher for {AGENT} (pid {proc.pid})" in capsys.readouterr().out
    assert not path.exists()


def test_the_global_agent_form_is_found_by_pidfile_and_scan(
    spawn: Callable[..., subprocess.Popen[bytes]],
) -> None:
    proc = spawn("--agent", AGENT, "watch")
    _register(proc.pid)
    assert _watch_runtime._watch_pids(AGENT) == {f"{AGENT}-{STATE}.pid": proc.pid}
    assert _watch_runtime._scan_watch_process(AGENT) == proc.pid


def test_a_pidfile_written_long_before_the_process_started_is_pid_reuse(
    spawn: Callable[..., subprocess.Popen[bytes]],
) -> None:
    proc = spawn("watch")
    path = _register(proc.pid)
    old = time.time() - 3600
    os.utime(path, (old, old))
    assert _watch_runtime._watch_pids(AGENT) == {}
    assert not path.exists()
    assert proc.poll() is None


def test_an_unnamed_watcher_with_an_unreadable_start_time_is_not_claimed(
    spawn: Callable[..., subprocess.Popen[bytes]], monkeypatch: pytest.MonkeyPatch
) -> None:
    proc = spawn("watch")
    path = _register(proc.pid)
    monkeypatch.setattr(_proc_start, "process_start", lambda _pid: None)
    assert _watch_runtime._pid_is_watcher(proc.pid, AGENT, path) is False


def test_a_watcher_naming_another_agent_is_not_claimed(
    spawn: Callable[..., subprocess.Popen[bytes]],
) -> None:
    proc = spawn("watch", "--agent", OTHER)
    _register(proc.pid)
    assert _watch_runtime._watch_pids(AGENT) == {}
    other_global = spawn("--agent", OTHER, "watch")
    _register(other_global.pid)
    assert _watch_runtime._watch_pids(AGENT) == {}


def test_the_scan_alone_still_needs_the_agent_in_argv(
    spawn: Callable[..., subprocess.Popen[bytes]],
) -> None:
    spawn("watch")
    assert _watch_runtime._scan_watch_process(AGENT) is None


def test_without_a_pidfile_the_identity_check_is_unchanged(
    spawn: Callable[..., subprocess.Popen[bytes]],
) -> None:
    proc = spawn("watch")
    assert _watch_runtime._pid_is_watcher(proc.pid, AGENT) is False


def test_the_ps_fallback_reads_the_same_start_time(
    spawn: Callable[..., subprocess.Popen[bytes]],
) -> None:
    proc = spawn("watch")
    linux = _proc_start._linux_start(proc.pid)
    ps = _proc_start._ps_start(proc.pid)
    assert ps is not None
    if linux is not None:
        assert abs(linux - ps) < 2
    assert time.time() - ps < 30
