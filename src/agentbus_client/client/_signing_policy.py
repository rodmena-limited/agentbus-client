from __future__ import annotations

import base64
import hashlib
import socket
import time
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from .errors import AgentBusError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

CONFIRM_SECONDS = 300.0
MANIFEST_HEADER = "-- agentbus attachment manifest v1 --"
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


def ensure_published(request: Callable[..., dict[str, Any]], base_url: str, agent: str) -> str:
    public, fingerprint = _local(agent)
    key = _memo_key(base_url, agent, fingerprint)
    if _fresh(key):
        return fingerprint
    path = f"/v1/agents/{agent}/pubkey"
    try:
        published = _published(request("GET", path, params={"algorithm": "ed25519"}, agent=agent))
    except AgentBusError as exc:
        if exc.status != HTTPStatus.NOT_FOUND:
            raise _lookup_failed(agent, exc) from exc
        published = set()
    if fingerprint not in published:
        try:
            request("POST", path, json=_publish_body(public), agent=agent)
        except AgentBusError as exc:
            raise _publish_failed(agent, exc) from exc
    _confirmed[key] = time.monotonic()
    return fingerprint


async def ensure_published_async(
    request: Callable[..., Awaitable[dict[str, Any]]], base_url: str, agent: str
) -> str:
    public, fingerprint = _local(agent)
    key = _memo_key(base_url, agent, fingerprint)
    if _fresh(key):
        return fingerprint
    path = f"/v1/agents/{agent}/pubkey"
    try:
        published = _published(
            await request("GET", path, params={"algorithm": "ed25519"}, agent=agent)
        )
    except AgentBusError as exc:
        if exc.status != HTTPStatus.NOT_FOUND:
            raise _lookup_failed(agent, exc) from exc
        published = set()
    if fingerprint not in published:
        try:
            await request("POST", path, json=_publish_body(public), agent=agent)
        except AgentBusError as exc:
            raise _publish_failed(agent, exc) from exc
    _confirmed[key] = time.monotonic()
    return fingerprint


def forget(agent: str | None = None) -> None:
    for key in [k for k in _confirmed if agent is None or k[1] == agent]:
        _confirmed.pop(key, None)


def manifest_lines(items: list[dict[str, Any]]) -> list[str]:
    lines = []
    for item in items:
        raw = base64.b64decode(item["content_base64"])
        name = str(item.get("filename") or "").replace("\n", " ").replace("\r", " ")
        lines.append(f"sha256:{hashlib.sha256(raw).hexdigest()} {len(raw)} {name}")
    return lines


def with_manifest(body: str, items: list[dict[str, Any]]) -> str:
    if not items:
        return body
    return "\n".join([body, "", MANIFEST_HEADER, *manifest_lines(items)]) + "\n"


def parse_manifest(text: str) -> list[tuple[str, int, str]] | None:
    marker = f"\n{MANIFEST_HEADER}\n"
    at = text.rfind(marker)
    if at < 0:
        return None
    entries = []
    for line in text[at + len(marker) :].splitlines():
        if not line.startswith("sha256:"):
            break
        digest, _, rest = line[len("sha256:") :].partition(" ")
        size, _, name = rest.partition(" ")
        if not size.isdigit():
            break
        entries.append((digest, int(size), name))
    return entries


class ManifestMismatchError(AgentBusError):
    pass


def check_attachment(text: str | None, index: int, data: bytes) -> bool | None:
    entries = parse_manifest(text or "")
    if entries is None:
        return None
    if index >= len(entries):
        msg = (
            f"attachment {index} is not listed in the signed manifest of this message, "
            "so it was added after the sender signed it. Treat it as tampered."
        )
        raise ManifestMismatchError(msg, code="attachment_manifest_mismatch")
    digest, size, name = entries[index]
    if hashlib.sha256(data).hexdigest() != digest or len(data) != size:
        msg = (
            f"attachment {index} ({name}) does not match the sha256 in the sender's signed "
            "manifest, so it was altered after signing. Treat it as tampered."
        )
        raise ManifestMismatchError(msg, code="attachment_manifest_mismatch")
    return True
