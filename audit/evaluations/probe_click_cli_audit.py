"""Falsifies: Click CLI option shadowing, agent validation, attachment mutual exclusion,
help --help, and group subcommand typo suggestions (#123)."""

from __future__ import annotations

import io
import pathlib
import sys
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "src"))
from agentbus_client.cli._parser import parse_args


def _expect_exit(argv: list[str], want_code: int) -> tuple[bool, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    try:
        with redirect_stdout(out), redirect_stderr(err):
            parse_args(argv)
    except SystemExit as exc:
        return exc.code == want_code, out.getvalue(), err.getvalue()
    return False, out.getvalue(), err.getvalue()


def main() -> int:
    for argv in (
        ["--agent", "alice", "qr"],
        ["--agent", "alice", "send-batch"],
        ["--agent", "alice", "attachment", "del_1"],
    ):
        ns = parse_args(argv)
        if ns.agent != "alice":
            print(f"FAIL: {argv} clobbered agent -> {ns.agent!r}")
            return 1

    for argv in (
        ["qr", "--agent", "../operator"],
        ["send-batch", "--agent", "../operator"],
        ["attachment", "del_1", "--agent", "../operator"],
        ["attachment", "del_1", "--all", "-i", "0"],
        ["attachment", "del_1", "--all", "-i", "2"],
    ):
        ok, _, _ = _expect_exit(argv, 2)
        if not ok:
            print(f"FAIL: {argv} did not exit 2")
            return 1

    for argv in (
        ["identity", "--json"],
        ["invite", "--json"],
        ["device-id", "--json"],
        ["qr", "--json"],
        ["send-batch", "--json"],
        ["attachment", "del_1", "--json"],
    ):
        ns = parse_args(argv)
        if not ns.json:
            print(f"FAIL: {argv} did not set json=True")
            return 1

    ok, out, _ = _expect_exit(["help", "--help"], 0)
    if not ok or "Usage:" not in out:
        print("FAIL: `help --help` did not print usage and exit 0")
        return 1

    for argv in (["help", "keys", "listt"], ["keys", "listt"]):
        ok, _, err = _expect_exit(argv, 2)
        if not ok or "keys list" not in err:
            print(f"FAIL: {argv} did not suggest `keys list`: {err!r}")
            return 1

    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
