"""The `agentbus` command line client."""

from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import sys
from typing import TYPE_CHECKING

from agentbus_client.client import AgentBus, AgentBusError
from agentbus_client.client.errors import TransportError

if TYPE_CHECKING:
    import argparse
    import datetime as dt
    from pathlib import Path

_MAX_LITERAL_PATH = 4096


def _parse_duration(value: str) -> dt.timedelta:
    """Parse a human duration like `24h`, `90m`, `2d`, or bare seconds into
    a timedelta.

    Accepts an integer (seconds), or a string of `<number><unit>` where unit
    is s/m/h/d (seconds/minutes/hours/days). Used for --ack-window. Raises a
    clear error on anything unparseable so a typo is caught locally, not by a
    confusing server 422.
    """
    import datetime as dt
    import re as _re

    if value is None:
        msg = "empty duration"
        raise InputError(msg)
    v = str(value).strip().lower()
    m = _re.fullmatch(r"(\d+)(s|m|h|d)?", v)
    if not m:
        msg = (
            f"invalid duration '{value}' — use seconds, or <number><unit> "
            "where unit is s/m/h/d (e.g. 90m, 2h, 3d, 3600)"
        )
        raise InputError(msg)
    num = int(m.group(1))
    unit = m.group(2) or "s"
    seconds = {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit] * num
    return dt.timedelta(seconds=seconds)


def _read_problem(exc: OSError | ValueError) -> str:
    if isinstance(exc, UnicodeDecodeError):
        return "it is not UTF-8 text"
    if isinstance(exc, OSError) and exc.strerror:
        return exc.strerror
    return str(exc)


def _read_stdin() -> str:
    advice = "Pipe UTF-8 text in, or pass the text on the command line."
    stream = sys.stdin
    if stream is None or stream.closed:
        msg = f"cannot read stdin for '@-': stdin is closed. {advice}"
        raise SystemExit(msg)
    try:
        return stream.read()
    except (OSError, ValueError) as exc:
        msg = f"cannot read stdin for '@-': {_read_problem(exc)}. {advice}"
        raise SystemExit(msg) from exc


def _read_file(value: str) -> str:
    try:
        with open(value[1:], encoding="utf-8") as handle:  # noqa: PTH123
            return handle.read()
    except (OSError, ValueError) as exc:
        msg = (
            f"cannot read {value!r}: {_read_problem(exc)}. "
            "Check the path, or pipe text that starts with @ through @-."
        )
        raise SystemExit(msg) from exc


def _read_body(value: str | None) -> str | None:
    """Support `@file` and `@-` bodies.

    A body that is *exactly* a path to a readable file is refused: sending the
    path string instead of the file contents is a mistake that silently destroys
    the message, and it has happened often enough to be worth blocking.
    """
    if value is None:
        return None
    if value == "@-":
        return _read_stdin()
    if value.startswith("@"):
        return _read_file(value)
    if os.path.isfile(value) and len(value) < _MAX_LITERAL_PATH and "\n" not in value:  # noqa: PTH113
        msg = (
            f"refusing to send the literal path '{value}'. "
            f"Use '@{value}' to send the file's contents."
        )
        raise SystemExit(msg)
    return value


def _git_remote() -> str | None:
    try:
        result = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return result.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


class InputError(ValueError):
    pass


AGENT_NAME = re.compile(r"^[A-Za-z0-9._-]+$")


def checked_agent_name(name: str) -> str:
    if not AGENT_NAME.match(name):
        msg = f"--agent {name!r}: agent names use only letters, digits, '.', '_' and '-'"
        raise InputError(msg)
    return name


def _print(data: object, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, indent=2, default=str))
        return
    if isinstance(data, list):
        for item in data:
            print(item)
    else:
        print(data)


def _resolve_env_agent() -> str | None:
    """$AGENTBUS_AGENT, with the worktree misinjection REVERSED (#161).

    The harness injects the MAIN worktree's identity into a linked worktree's
    session env. Hooks (#130), the monitor (#129) and credential adoption
    (#131) all reverse that exact signature — but the bare CLI kept trusting
    the env as the operator's word, which is how one agent spent an hour
    sending as another (three messages under the bus owner's name, one a false
    defect report against the bus itself). Right doctrine for a TYPED export;
    wrong for an injected one — and the signature distinguishes them: the
    reversal fires ONLY when this is a linked worktree declaring its own agent
    while the env holds the MAIN worktree's declared agent. A deliberate
    export of anything else still wins (#90 intact).

    An `--agent` flag never reaches here at all: explicit always outranks.
    """
    env_agent = os.environ.get("AGENTBUS_AGENT")
    if not env_agent:
        return None
    if not AGENT_NAME.match(env_agent):
        msg = (
            f"$AGENTBUS_AGENT is {env_agent!r}, which is not an agent name "
            "(letters, digits, '.', '_' and '-' only)"
        )
        raise InputError(msg)
    from agentbus_client.hooks import _identity as _hook_identity

    own = _hook_identity._worktree_identity_bleed(env_agent)
    if own:
        print(
            f"identity: env named '{env_agent}' (the MAIN worktree's, injected by "
            f"the harness); acting as '{own}', declared by THIS worktree (#161). "
            f"Pass --agent to override deliberately.",
            file=sys.stderr,
        )
        return own
    return env_agent


def _local_agent(args: argparse.Namespace, *, network: bool) -> tuple[bool, str | None]:
    env_agent = _resolve_env_agent()
    if env_agent:
        return True, env_agent
    if not (getattr(args, "api_key", None) or os.environ.get("AGENTBUS_API_KEY")):
        from agentbus_client.onboarding._identity import _session_identity

        declared = _session_identity()
        if declared or not network:
            return True, declared
    return not network, None


def _agent_from_server(bus: AgentBus) -> str | None:
    try:
        answer = bus.whoami()
    except TransportError:
        raise
    except AgentBusError:
        return None
    name = (answer.get("agent") or {}).get("name") if isinstance(answer, dict) else None
    return str(name) if name else None


def acting_agent(
    args: argparse.Namespace, bus: AgentBus | None = None, *, network: bool = True
) -> str | None:
    explicit = getattr(args, "agent", None)
    if explicit:
        return checked_agent_name(str(explicit))
    if bus is None:
        settled, local = _local_agent(args, network=network)
        if settled:
            return local
        try:
            bus = _bus(args)
        except (SystemExit, AgentBusError, ValueError):
            return None
    if bus.agent:
        return str(bus.agent)
    if not network:
        return None
    return _agent_from_server(bus)


NO_ACTING_AGENT = (
    "no acting agent: nothing here says which agent this is.\n"
    "  checked: --agent, $AGENTBUS_AGENT, this checkout's .agentbus/agent and\n"
    "           .claude/settings.local.json, the signin default, and the server's\n"
    "           answer for the key in use\n"
    "  fix:     pass --agent NAME, or run `agentbus setup <harness>` in this checkout"
)


def require_acting_agent(args: argparse.Namespace, bus: AgentBus | None = None) -> str | None:
    agent = acting_agent(args, bus)
    if not agent:
        print(NO_ACTING_AGENT, file=sys.stderr)
    return agent


def _key_for_agent(agent: str) -> str | None:
    """The agent's own stored key, if one exists (keys/<agent>.env).

    REG-8b (round-3.5 re-audit): the agent name is sanitized through
    sealing.bound_env_filename before path join, so `../operator` cannot
    reach into <config>/operator.env from an attacker-controllable source
    ($AGENTBUS_AGENT, .agentbus/agent). This function is called from _bus()
    on the env-reversal path — exactly the code that consumes a hostile
    checkout's declared identity.
    """
    from agentbus_client import sealing
    from agentbus_client.identity import config_dir

    with contextlib.suppress(OSError, ValueError):
        key_file = config_dir() / "keys" / sealing.bound_env_filename(agent)
        if not key_file.exists():
            return None
        for raw in key_file.read_text().splitlines():
            entry = raw.strip().removeprefix("export ")
            key, _, value = entry.partition("=")
            if key.strip() == "AGENTBUS_API_KEY" and value.strip():
                return value.strip().strip("'\"")
    return None


def _bus(args: argparse.Namespace) -> AgentBus:
    api_key = args.api_key or os.environ.get("AGENTBUS_API_KEY")
    explicit_agent = checked_agent_name(str(args.agent)) if args.agent else None
    agent = explicit_agent or _resolve_env_agent()
    # #161's credential half: when the identity was reversed out of the env,
    # the env's key is the MAIN agent's BOUND key — using it guarantees "this
    # key may act only as <main>". The reversed agent's own key file wins over
    # the injected env key (an explicit --api-key still outranks everything).
    if (
        not args.api_key
        and agent
        and not explicit_agent
        and agent != os.environ.get("AGENTBUS_AGENT")
    ):
        own_key = _key_for_agent(agent)
        if own_key:
            api_key = own_key
    if not api_key:
        # signin stored it once; every verb honours that, not just setup.
        from agentbus_client.onboarding import resolve_credentials

        stored_key, stored_agent = resolve_credentials(preferred_agent=agent)
        if stored_key:
            api_key = stored_key
            agent = agent or stored_agent
        else:
            from agentbus_client.onboarding import explain_refusal

            why = explain_refusal(agent)
            if why:
                msg = f"error: {why}"
                raise SystemExit(msg)
    return AgentBus(api_key=api_key, base_url=args.base_url, agent=agent)


def _print_qr(payload: str) -> bool:
    """Render a QR to the terminal.

    LAZY IMPORT, and it is not a style choice. david measured `import segno` at
    49ms — more than this entire client's startup — and every `agentbus send`,
    `inbox` and hook invocation would have paid it for a feature almost nobody
    calls. It is imported here, inside the one command that needs it.
    """
    from agentbus_client.qr import render

    return render(payload)


def _cfg_dir() -> Path:
    """The one config dir. See onboarding._config_dir for why this is central."""
    from agentbus_client.identity import config_dir

    return config_dir()


def _as_message_id(bus: AgentBus, ident: str) -> str:
    """Accept a DELIVERY id where a MESSAGE id is required.

    Every surface an agent reads — the inbox listing, the session-start
    greeting, the re-waker output — prints `agentbus show <DELIVERY_ID>`, so
    pasting that into `reply` is the natural move and used to fail with a bare
    `not_found` that gave no hint the id was the wrong KIND. Resolution happens
    HERE rather than server-side: the reply route is guarded by a
    `message_participant` rule that runs in a dependency and rejects an
    unknown message id before any handler code, deliberately, so that the
    write path is no more of an existence oracle than the read path.
    """
    try:
        delivery = bus.read(ident)
    except AgentBusError:
        return ident  # not a delivery of ours; let the server speak
    resolved = delivery.get("message_id")
    return str(resolved) if resolved else ident


def _client_version() -> str:
    from agentbus_client import __version__

    return str(__version__)


def _harden_if_possible(path: Path) -> None:
    """0600 on a retired private key, exactly as on the live one.

    A superseded key opens the same mail the current one did; leaving it
    world-readable would make rotation a downgrade in secrecy, which is the
    opposite of the point.
    """
    import contextlib
    import stat

    with contextlib.suppress(OSError):
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)
