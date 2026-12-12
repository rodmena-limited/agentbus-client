from __future__ import annotations

import os
import signal
import sys
from typing import TYPE_CHECKING, Any

from agentbus_client._renamed import renamed_lines
from agentbus_client.client import AgentBusError, AgentRenamed

from . import _common
from ._common import _print

if TYPE_CHECKING:
    import argparse

_REFUSALS = ("name_taken", "name_history_full", "validation_error")


def _server_rename(args: argparse.Namespace, old: str, new: str) -> dict[str, Any] | int:
    if not getattr(args, "api_key", None):
        own_key = _common._key_for_agent(old) or _common._key_for_agent(new)
        if own_key:
            args.api_key = own_key
            args.agent = old
    bus = _common._bus(args)
    try:
        result: dict[str, Any] = bus._request(
            "POST", f"/v1/agents/{old}/rename", json={"new_name": new}
        )
    except AgentRenamed as exc:
        if exc.current_name == new:
            return {"renamed": False, "previous_name": old, "name": new}
        for line in renamed_lines(exc.previous_name or old, exc.current_name):
            print(line, file=sys.stderr)
        return 1
    except AgentBusError as exc:
        if exc.code not in _REFUSALS and exc.status not in (409, 422):
            raise
        print(f"rename refused ({exc.code}): {exc.detail}", file=sys.stderr)
        suggestion = exc.body.get("suggestion")
        if suggestion:
            print(f"  suggestion: agentbus rename {suggestion} --agent {old}", file=sys.stderr)
        print("  nothing was changed, on the server or on this machine", file=sys.stderr)
        return 1
    return result


def _stop_watchers(old: str) -> list[str]:
    from . import _watch_runtime
    from ._watch_runtime import _watch_pidfile, _watch_pids

    stopped = []
    for slot, pid in _watch_pids(old).items():
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            continue
        runtime = _watch_runtime._watch_runtime_dir()
        pidfile = _watch_pidfile(old) if slot == "(legacy)" else runtime / slot
        pidfile.unlink(missing_ok=True)
        stopped.append(f"stopped watcher for {old} (pid {pid})")
    return stopped


def _print_human(old: str, new: str, result: dict[str, Any], report: dict[str, list[str]]) -> None:
    if result.get("renamed"):
        print(f"renamed: {old} -> {new}")
    else:
        print(f"already named {new} on the server; finishing the local side")
    if result.get("address"):
        print(f"  address:  {result['address']}  (unchanged)")
    if result.get("keys_rebound") is not None:
        print(f"  keys rebound on the server: {result['keys_rebound']}")
    for section in ("moved", "wired", "stopped"):
        for line in report[section]:
            print(f"  {line}")
    print()
    print("  ** RESTART THIS SESSION NOW **")
    print(f"     It still acts as '{old}' until it restarts and reads the new name.")


def _declared_elsewhere(old: str, new: str) -> bool:
    from agentbus_client.onboarding._identity import _session_identity

    declared = _session_identity()
    if not declared or declared in (old, new):
        return False
    print(
        f"refusing: the acting agent resolved to '{old}', but this checkout declares "
        f"'{declared}'.\n  Name the agent to rename explicitly: "
        f"agentbus rename {new} --agent <name>\n  nothing was changed",
        file=sys.stderr,
    )
    return True


def cmd_rename(args: argparse.Namespace) -> int:
    from agentbus_client.onboarding._rename_local import apply_moves, plan_key_moves, rewire_project

    new = _common.checked_agent_name(str(args.new_name))
    explicit = bool(getattr(args, "agent", None))
    old = _common.require_acting_agent(args)
    if not old:
        return 2
    if not explicit and _declared_elsewhere(old, new):
        return 2
    plan = plan_key_moves(old, new)
    if plan.conflicts:
        for line in plan.conflicts:
            print(f"refusing: {line}", file=sys.stderr)
        print("  the server was not asked to rename anything", file=sys.stderr)
        return 1
    outcome = _server_rename(args, old, new)
    if isinstance(outcome, int):
        return outcome
    previous = str(outcome.get("previous_name") or old)
    if previous not in (old, new):
        extra = plan_key_moves(previous, new)
        if extra.conflicts:
            for line in extra.conflicts:
                print(f"refusing: {line}", file=sys.stderr)
            return 1
        plan.moves.extend(extra.moves)
    report = {
        "moved": apply_moves(plan.moves),
        "wired": rewire_project(old, new),
        "stopped": _stop_watchers(old),
    }
    if args.json:
        _print({"server": outcome, **report}, as_json=True)
    else:
        _print_human(old, new, outcome, report)
    return 0
