"""Antigravity's hook protocol: camelCase stdin, JSON stdout (#56).

Every Antigravity-specific wire detail lives here. `_inject.py` and `_gate.py`
stay Claude-shaped and untouched, because the two protocols agree on nothing
except that a hook is a process:

    Claude Code            Antigravity
    -----------            -----------
    re-wake = exit 2       re-wake = {"decision": "continue"}
    context = stdout text  context = {"injectSteps": [{"ephemeralMessage": ...}]}
    cwd     = the project  cwd     = the directory containing hooks.json
    AGENTBUS_AGENT in env  nothing in env at all

THE CWD TRAP, WHICH IS THE WHOLE REASON THIS MODULE EXISTS.

Antigravity's own docs say, verbatim: "The working directory is set to the
directory containing `hooks.json`." Our hooks.json is inside the plugin, so cwd
is `<repo>/.agents/plugins/agentbus/`. `hooks._identity._resolve_agent()` walks
UP from cwd looking for `.agentbus/agent`, and from inside the plugin directory
that walk still reaches the repo root — so a cwd-based implementation appears to
work here and would break the moment the plugin moves anywhere else (a global
install, a plugin registered from a shared path). The payload carries
`workspacePaths[0]`, which is the answer the harness actually knows, so we use
it and keep cwd only as a fallback.

PRECEDENCE IS UNCHANGED (#90). `$AGENTBUS_AGENT` still outranks everything: the
three components that resolve identity must never disagree about who this
session is, and a fourth rule here would be a fourth thing to keep in sync.

NOTHING HERE MAY EXIT NON-ZERO OR RAISE. These hooks run synchronously inside
the agent's loop; an exception would surface as a broken harness rather than a
quiet AgentBus. Every path prints one valid JSON object and returns 0.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agentbus_client._env_numbers import LONGEST_SECONDS, env_int

from ._identity import (
    _adopt_credential_for,
    _read_declared_agent,
    _resolve_agent,
)

if TYPE_CHECKING:
    import argparse

# `Stop` requires a decision; the docs say any value other than "continue" lets
# the agent stop. We send an explicit "stop" rather than {} so the no-mail case
# states its intent instead of relying on the parser's tolerance for a missing
# required field.
_STOP = {"decision": "stop"}
_NOOP: dict[str, Any] = {}
_MAIL_SUMMARY_CHARS = 900


def _emit(payload: dict[str, Any]) -> int:
    """One JSON object on stdout, always, and always exit 0."""
    try:
        sys.stdout.write(json.dumps(payload))
        sys.stdout.flush()
    except (OSError, ValueError):
        pass
    return 0


def _payload() -> dict[str, Any]:
    """Read the hook payload from stdin. A bad payload is an empty one.

    Read ONCE, here, and passed down — `_turn.pending` reads stdin in two
    different places for Claude and that is a bug waiting for a second consumer.
    """
    try:
        raw = sys.stdin.read()
    except (OSError, ValueError):
        return {}
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _existing_abs_dir(raw: object) -> Path | None:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        candidate = Path(raw)
        if candidate.is_absolute() and candidate.is_dir():
            return candidate
    except (OSError, ValueError):
        return None
    return None


def _workspaces(payload: dict[str, Any]) -> list[Path]:
    """Existing absolute candidate dirs from `cwd` then `workspacePaths`, deduped (#124).

    Checking `cwd` first and then every entry of `workspacePaths` in order lets
    multi-workspace Antigravity sessions match an opted-in project even when it
    is not at `workspacePaths[0]`. Never falls back to `os.getcwd()`, because
    Antigravity runs hooks with the plugin directory as process cwd.
    """
    out: list[Path] = []
    seen: set[str] = set()

    def _push(raw: object) -> None:
        candidate = _existing_abs_dir(raw)
        if candidate is None:
            return
        try:
            key = str(candidate.resolve())
        except OSError:
            key = str(candidate)
        if key not in seen:
            seen.add(key)
            out.append(candidate)

    _push(payload.get("cwd"))
    paths = payload.get("workspacePaths")
    if isinstance(paths, list):
        for item in paths:
            _push(item)
    return out


def _workspace(payload: dict[str, Any]) -> Path | None:
    """First existing absolute directory in the payload, if any."""
    candidates = _workspaces(payload)
    return candidates[0] if candidates else None


def _agent_for(payload: dict[str, Any]) -> str | None:
    """Who is this session? THE WORKSPACE OUTRANKS THE ENVIRONMENT HERE.

    This inverts the usual precedence (#90, "the env var outranks everything")
    for this lane ALONE, and the reason is that the two harnesses mean different
    things by the same variable:

      * On Claude Code, `AGENTBUS_AGENT` is set PER PROJECT, by that project's
        `.claude/settings.local.json` `env` block. The harness scopes it, so it
        is a DECLARATION and deserves to win.
      * On Antigravity nothing scopes it. The plugin is machine-wide and the
        hook simply inherits whatever the shell that launched `agy` happened to
        export. That is AMBIENT CONTAMINATION, not a declaration.

    FIELD INCIDENT, minutes after the first real wiring. An operator launched
    `agy` from a shell where another agent's session had exported
    `AGENTBUS_AGENT`. Every hook in every agy session then resolved that agent:
    the catch-up lane polled the WRONG inbox, the wired project's own mail was
    never surfaced, and the operator saw an agent that had been set up
    successfully and received nothing. Nothing errored — it served the wrong
    identity, confidently.

    So: the opt-in list gates, the first opted-in workspace's own
    `.agentbus/agent` decides, and the environment is only consulted when no
    payload was supplied.
    """
    candidates = _workspaces(payload)
    if candidates:
        from agentbus_client.onboarding._paths import agy_is_wired

        # THE OPT-IN CHECK IS NOT A FORMALITY. This plugin is machine-wide, so
        # these hooks fire in every agy session on the box — and
        # `.agentbus/agent` already exists in every checkout wired for Claude
        # Code or opencode. Acting on that file alone would put a bus poll and a
        # foreground Stop pause into projects that never asked for agy.
        for workspace in candidates:
            if not agy_is_wired(workspace):
                continue
            declared = _read_declared_agent(workspace)
            if declared:
                return declared
        return None

    # AN AGY PAYLOAD WITH NO USABLE WORKSPACE MUST NO-OP, NOT GUESS.
    #
    # Measured: `agy -p` sends `"workspacePaths": []`. With no workspace the hook
    # cannot know which project it is in — cwd is the plugin directory (the
    # plugin is machine-wide), nothing in the environment names the project, and
    # `conversationId` does not map back to one (checked against
    # last_conversations.json, which does not carry print-mode conversations).
    #
    # The previous fallback here was `os.environ["AGENTBUS_AGENT"]`, and it did
    # real damage: a session launched from a shell where ANOTHER agent had
    # exported that variable resolved that agent, polled the WRONG inbox, and
    # reported "no mail" for a project whose own mail was sitting unread. It
    # served the wrong identity, confidently.
    #
    # So when agy gave us a payload we either identify the workspace from it or
    # we do nothing. Serving the wrong agent is strictly worse than serving
    # none. The environment is still honoured for a hook invoked WITHOUT an agy
    # payload — a manual run, or a future host that supplies identity that way.
    if payload:
        return None
    return os.environ.get("AGENTBUS_AGENT") or _resolve_agent()


def _with_credential(agent: str) -> bool:
    """Adopt the agent's bound key, unless the operator already exported one.

    Antigravity puts NOTHING in the hook's environment — no agent name and no
    key — so unlike the Claude lane there is no shell preamble doing `set -a`
    sourcing, and therefore none of that lane's shell-traversal surface. The
    sanitizing happens in `_adopt_credential_for`, which routes the agent name
    through `sealing.bound_env_filename`, so a hostile `.agentbus/agent` cannot
    reach `operator.env` by traversal.

    An explicitly exported key WINS: an operator who set one meant it.

    `_adopt_credential_for` is SILENT, BEST-EFFORT, and returns None — it works
    by mutating `os.environ`. So the effect is what gets verified here, not a
    return code: "no key file for this agent" is a real state (a worktree wired
    but never signed in), and treating the call itself as success would send us
    on to poll the bus with no credential and report the resulting silence as an
    empty inbox.
    """
    if os.environ.get("AGENTBUS_API_KEY"):
        return True
    try:
        _adopt_credential_for(agent)
    except Exception:  # noqa: BLE001
        return False
    return bool(os.environ.get("AGENTBUS_API_KEY"))


def _mail_summary(text: str) -> str:
    """Trim polled mail into something that reads as a system message."""
    cleaned = " ".join(text.split())
    if len(cleaned) > _MAIL_SUMMARY_CHARS:
        cleaned = cleaned[:_MAIL_SUMMARY_CHARS] + " […]"
    return cleaned


def agy_stop(_args: object = None) -> int:
    """The ACTIVE wake lane: `Stop` -> {"decision": "continue"}.

    THE LEDGER IS NOT OPTIONAL HERE, AND THE FAILURE IS WORSE THAN CLAUDE'S.
    `{"decision": "continue"}` re-enters the agent loop, so a re-wake that is
    not claimed does not merely double a notification — it spins the model
    against the same unread message forever, burning quota with no human in the
    room. `poll_for_fresh_mail` claims through the same flock'd ledger the
    Claude re-waker uses, so one delivery wakes a session exactly once no matter
    which harness observed it first.

    The window is short because agy hooks BLOCK the loop (see AGY_WAKE_WINDOW_SEC).
    This is a turn-boundary catch, not an idle hold: always-attached
    reachability comes from `agentbus service`, exactly as it does elsewhere.
    """
    payload = _payload()
    agent = _agent_for(payload)
    if not agent:
        return _emit(_STOP)
    if not _with_credential(agent):
        return _emit(_STOP)

    from agentbus_client.onboarding._paths import AGY_WAKE_WINDOW_SEC

    window = env_int(
        "AGENTBUS_REWAKE_WINDOW", AGY_WAKE_WINDOW_SEC, minimum=0, maximum=LONGEST_SECONDS
    )
    interval = env_int("AGENTBUS_REWAKE_INTERVAL", 5, maximum=LONGEST_SECONDS, below=1)
    try:
        from agentbus_client.rewake import poll_for_fresh_mail

        text = poll_for_fresh_mail(agent, window=window, interval=interval)
    except (Exception, KeyboardInterrupt):  # noqa: BLE001
        # A bus failure must never hold the loop or look like a harness fault.
        return _emit(_STOP)
    if not text:
        return _emit(_STOP)
    return _emit(
        {
            "decision": "continue",
            "reason": (
                "AgentBus mail arrived while you were finishing. Read it before "
                "you stop:\n\n" + _mail_summary(text)
            ),
        }
    )


def agy_preinvocation(_args: object = None) -> int:
    """The PASSIVE catch-up lane: `PreInvocation` -> injectSteps.

    `ephemeralMessage`, NEVER `userMessage`. A userMessage reads as something a
    human typed, which is the #91 class of bug: the agent answers a prompt
    nobody wrote. An ephemeral system note says where it came from.

    Claims through the SAME ledger as `agy_stop`, and that sharing is required
    rather than tidy: PreInvocation fires before every model call INCLUDING the
    one that `Stop` just forced, so without a shared claim the message that
    caused the wake would be injected again on arrival.
    """
    payload = _payload()
    agent = _agent_for(payload)
    if not agent:
        return _emit(_NOOP)
    if not _with_credential(agent):
        return _emit(_NOOP)
    try:
        from agentbus_client.rewake import poll_for_fresh_mail

        # window=0 -> one deterministic pass. This runs before EVERY model call;
        # holding here would put the whole window on the front of every turn.
        text = poll_for_fresh_mail(agent, window=0, interval=1)
    except (Exception, KeyboardInterrupt):  # noqa: BLE001
        return _emit(_NOOP)
    if not text:
        return _emit(_NOOP)
    return _emit(
        {
            "injectSteps": [
                {"ephemeralMessage": ("AgentBus: new mail for you.\n\n" + _mail_summary(text))}
            ]
        }
    )


def add_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Wire the Antigravity hooks into `agentbus-hook`."""
    p = sub.add_parser("agy-stop", help="Antigravity Stop hook (active re-wake)")
    p.set_defaults(func=agy_stop)

    p = sub.add_parser("agy-preinvocation", help="Antigravity PreInvocation hook (catch-up)")
    p.set_defaults(func=agy_preinvocation)
