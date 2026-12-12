from __future__ import annotations

import socket
import time
from typing import TYPE_CHECKING, Any, Protocol

from agentbus_client.client import AgentBus

if TYPE_CHECKING:
    from collections.abc import Callable

_DELAYS = (0.0, 0.4, 1.0)


class _KeyBus(Protocol):
    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]: ...


def _label() -> str:
    try:
        return socket.gethostname()
    except OSError:
        return "unknown"


def _post_with_retry(
    bus: _KeyBus, agent: str, body: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    last = ""
    for wait in _DELAYS:
        if wait:
            time.sleep(wait)
        try:
            return bus._request("POST", f"/v1/agents/{agent}/pubkey", json=body), ""
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
    return None, last


def publish_sealing_key(bus: _KeyBus, name: str) -> tuple[bool, str]:
    from agentbus_client import sealing

    try:
        _private, public = sealing.ensure_keypair(name)
    except Exception as exc:  # noqa: BLE001
        return False, f"sealing key: !!! could not be prepared ({exc}). Fix: agentbus keys rotate"
    del _private
    published, error = _post_with_retry(bus, name, {"public_key": public})
    if published is None:
        return False, (
            f"sealing key: !!! PUBLISH FAILED after {len(_DELAYS)} attempts ({error}). "
            f"Peers cannot seal to '{name}'. Fix: agentbus keys rotate"
        )
    return True, (
        f"sealing key: {sealing.key_path(name)} (0600) registered as "
        f"{(published or {}).get('fingerprint')}"
    )


def publish_signing_key(bus: _KeyBus, name: str) -> tuple[bool, str]:
    from agentbus_client import _signing, sealing

    try:
        _private, public = sealing.ensure_signing_keypair(name)
    except Exception as exc:  # noqa: BLE001
        return False, f"signing key: !!! could not be prepared ({exc}). Fix: agentbus keys sign"
    del _private
    body = {"public_key": public, "label": _label(), "algorithm": "ed25519"}
    published, error = _post_with_retry(bus, name, body)
    if published is None:
        return False, (
            f"signing key: !!! PUBLISH FAILED after {len(_DELAYS)} attempts ({error}). "
            f"On this encrypted workspace '{name}' cannot send until it is published. "
            f"Fix: agentbus keys sign --agent {name}"
        )
    return True, (
        f"signing key: {sealing.signing_key_path(name)} (0600) published as "
        f"{_signing.fingerprint(public)}"
    )


def workspace_encrypted(bus: _KeyBus) -> bool:
    return bool(bus._request("GET", "/v1/workspace/pubkeys").get("encrypted"))


def publish_agent_keys(
    base_url: str | None,
    name: str,
    report: list[str],
    factory: Callable[..., Any] = AgentBus,
) -> bool:
    from ._identity import _agent_key

    bound_key = _agent_key(name)
    if not bound_key:
        report.append(
            f"keys: !!! no bound key for '{name}' in the keys directory, so its sealing and "
            "signing keys were not published. They are published only with the agent's own "
            "bound key. Re-run setup once the bound key exists."
        )
        return True
    try:
        bus = factory(api_key=bound_key, base_url=base_url, agent=name)
        encrypted = workspace_encrypted(bus)
    except Exception as exc:  # noqa: BLE001
        report.append(
            f"keys: !!! could not ask the bus whether this workspace is encrypted "
            f"({type(exc).__name__}: {exc}). On an encrypted workspace the first send "
            f"publishes the signing key or refuses. To publish both keys now, re-run setup."
        )
        return True
    if not encrypted:
        report.append("sealing and signing keys: not required (workspace is not encrypted)")
        return True
    sealing_ok, sealing_line = publish_sealing_key(bus, name)
    report.append(sealing_line)
    signing_ok, signing_line = publish_signing_key(bus, name)
    report.append(signing_line)
    return sealing_ok and signing_ok
