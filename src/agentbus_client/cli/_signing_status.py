from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from agentbus_client.client import AgentBusError

if TYPE_CHECKING:
    from agentbus_client.client import AgentBus


def local_signing_fingerprint(agent: str) -> str | None:
    from agentbus_client import _signing, sealing

    try:
        private = sealing.load_signing_key(agent)
        return _signing.fingerprint(_signing.public_from_private(private)) if private else None
    except (OSError, ValueError):
        return None


def published_signing_fingerprints(bus: AgentBus, agent: str) -> set[str] | None:
    try:
        data = bus._request("GET", f"/v1/agents/{agent}/pubkey", params={"algorithm": "ed25519"})
    except AgentBusError as exc:
        if exc.status == HTTPStatus.NOT_FOUND:
            return set()
        return None
    return {str(e["fingerprint"]) for e in data.get("keys") or [] if e.get("fingerprint")}


def signing_status(bus: AgentBus, agent: str, *, encrypted: bool) -> dict[str, Any]:
    local = local_signing_fingerprint(agent)
    published = published_signing_fingerprints(bus, agent)
    if published is None:
        state = "unknown"
    elif local is None:
        state = "no_local_key"
    elif local in published:
        state = "published"
    else:
        state = "not_published"
    return {
        "this_machine": local,
        "published": sorted(published or []),
        "state": state,
        "required": encrypted,
    }


def print_signing_status(status: dict[str, Any], agent: str) -> None:
    state = status["state"]
    if state == "published":
        print(f"signing:   {status['this_machine']} (this machine, published)")
        return
    if state == "unknown":
        print("signing:   could not ask the bus which signing keys are published")
        return
    if state == "no_local_key" and not status["required"]:
        return
    print()
    if state == "no_local_key":
        print(f"  UNSIGNED — this machine holds no signing key for {agent}. This workspace is")
        print("  encrypted, so every message must be signed; the next send creates and")
        print("  publishes one, and refuses to send if it cannot.")
    else:
        print(f"  SIGNING KEY NOT PUBLISHED — this machine signs as {status['this_machine']},")
        print("  which is not among the published keys, so recipients cannot verify")
        print(f"  your messages. Published: {', '.join(status['published']) or '(none)'}")
    print(f"  Fix it now:  agentbus keys sign --agent {agent}")
