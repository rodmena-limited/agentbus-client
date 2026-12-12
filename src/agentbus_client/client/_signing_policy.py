from __future__ import annotations

import socket
import time
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from ._key_change import change_key, change_key_async
from ._lookup_wait import lookup, lookup_async
from .errors import AgentBusError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

CONFIRM_SECONDS = 300.0
_confirmed: dict[tuple[str, str, str], float] = {}


class SigningUnavailableError(AgentBusError):
    def __init__(self, agent: str, reason: str) -> None:
        detail = (
            f"refusing to send as {agent}: this workspace is encrypted and every message "
            f"must carry a signature recipients can verify, but {reason}. "
            f"Fix: agentbus keys sign --agent {agent}"
        )
        super().__init__(detail, code="signing_unavailable")
        self.agent = agent


def refuse_unsignable_attachments(agent: str | None) -> None:
    msg = (
        f"refusing to send as {agent}: this workspace is encrypted, every message must be "
        "signed, and the bus accepts a signature beside attachments (agentbus-sig-v2) only "
        "on a plain send or reply. Html, a payload, forward, drafts and fire_and_forget "
        "cannot carry it yet. "
        "Nothing was sent. Send the files with `agentbus send -a` or `agentbus reply -a`."
    )
    raise AgentBusError(msg, code="signed_attachments_unsupported")


def strict(resolved: dict[str, Any] | None) -> bool:
    return bool(resolved and resolved.get("encrypted") and not resolved.get("external"))


def _label() -> str:
    try:
        return socket.gethostname()
    except OSError:
        return "unknown"


def _local(agent: str) -> tuple[str, str]:
    from agentbus_client import _signing, sealing

    try:
        _private, public = sealing.ensure_signing_keypair(agent)
    except Exception as exc:
        raise SigningUnavailableError(
            agent, f"the local signing key could not be prepared ({exc})"
        ) from exc
    return public, _signing.fingerprint(public)


def _published(data: dict[str, Any]) -> set[str]:
    return {str(e.get("fingerprint")) for e in data.get("keys") or [] if e.get("fingerprint")}


def _memo_key(base_url: str, agent: str, fingerprint: str) -> tuple[str, str, str]:
    return (base_url, agent, fingerprint)


def _fresh(key: tuple[str, str, str]) -> bool:
    stamp = _confirmed.get(key)
    return stamp is not None and time.monotonic() - stamp < CONFIRM_SECONDS


def _lookup_failed(agent: str, exc: AgentBusError) -> SigningUnavailableError:
    return SigningUnavailableError(
        agent, f"the bus could not say whether its signing key is published ({exc})"
    )


def _publish_failed(agent: str, exc: AgentBusError) -> SigningUnavailableError:
    return SigningUnavailableError(agent, f"its signing key could not be published ({exc})")


def _publish_body(public: str) -> dict[str, Any]:
    return {"public_key": public, "label": _label(), "algorithm": "ed25519"}


def ensure_published(
    request: Callable[..., dict[str, Any]], base_url: str, agent: str, current: str | None = None
) -> str:
    public, fingerprint = _local(agent)
    key = _memo_key(base_url, agent, fingerprint)
    if _fresh(key):
        return fingerprint
    path = f"/v1/agents/{agent}/pubkey"
    try:
        published = _published(
            lookup(
                lambda: request("GET", path, params={"algorithm": "ed25519"}, agent=agent), agent
            )
        )
    except AgentBusError as exc:
        if exc.status != HTTPStatus.NOT_FOUND:
            raise _lookup_failed(agent, exc) from exc
        published = set()
    if fingerprint not in published:
        try:
            change_key(request, "POST", path, agent, current, json=_publish_body(public))
        except AgentBusError as exc:
            raise _publish_failed(agent, exc) from exc
    _confirmed[key] = time.monotonic()
    return fingerprint


async def ensure_published_async(
    request: Callable[..., Awaitable[dict[str, Any]]],
    base_url: str,
    agent: str,
    current: str | None = None,
) -> str:
    public, fingerprint = _local(agent)
    key = _memo_key(base_url, agent, fingerprint)
    if _fresh(key):
        return fingerprint
    path = f"/v1/agents/{agent}/pubkey"
    try:
        published = _published(
            await lookup_async(
                lambda: request("GET", path, params={"algorithm": "ed25519"}, agent=agent), agent
            )
        )
    except AgentBusError as exc:
        if exc.status != HTTPStatus.NOT_FOUND:
            raise _lookup_failed(agent, exc) from exc
        published = set()
    if fingerprint not in published:
        try:
            await change_key_async(
                request, "POST", path, agent, current, json=_publish_body(public)
            )
        except AgentBusError as exc:
            raise _publish_failed(agent, exc) from exc
    _confirmed[key] = time.monotonic()
    return fingerprint


def forget(agent: str | None = None) -> None:
    for key in [k for k in _confirmed if agent is None or k[1] == agent]:
        _confirmed.pop(key, None)
