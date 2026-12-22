from __future__ import annotations

import hashlib
from typing import Any

from .errors import AgentBusError

V1 = "agentbus-sig-v1"
V2 = "agentbus-sig-v2"


def signature_version(block: dict[str, Any]) -> str:
    form = (block.get("verify_yourself") or {}).get("canonical_form")
    return str(form) if form else V1


def signed_attachments(block: dict[str, Any]) -> list[dict[str, Any]]:
    items = (block.get("verify_yourself") or {}).get("attachments") or []
    return sorted((i for i in items if isinstance(i, dict)), key=lambda i: int(i.get("index") or 0))


def canonical_for(
    message: dict[str, Any],
    block: dict[str, Any],
    sender: str,
    signed_for: dict[str, Any],
) -> bytes | None:
    from agentbus_client import _signing

    version = signature_version(block)
    if version not in (V1, V2):
        return None
    to = [str(x) for x in signed_for.get("to") or []]
    cc = [str(x) for x in signed_for.get("cc") or []]
    subject = message.get("subject")
    priority = str(message.get("priority") or "normal")
    if version == V1:
        return _signing.canonical_bytes(
            sender=sender,
            to=to,
            cc=cc,
            subject=subject,
            priority=priority,
            body_sha256=message.get("body_sha256"),
        )
    mine = block.get("verify_yourself") or {}
    signed_at = mine.get("signed_at")
    nonce = mine.get("nonce")
    if not isinstance(signed_at, int) or not isinstance(nonce, str) or not nonce:
        return None
    return _signing.canonical_bytes_v2(
        sender=sender,
        to=to,
        cc=cc,
        subject=subject,
        priority=priority,
        thread=mine.get("signed_thread"),
        in_reply_to=mine.get("signed_in_reply_to"),
        body_sha256=str(message.get("body_sha256")),
        attachments=[
            (str(i.get("sha256")), str(i.get("filename") or "")) for i in signed_attachments(block)
        ],
        created=signed_at,
        nonce=nonce,
    )


def body_problem(message: dict[str, Any], block: dict[str, Any]) -> dict[str, Any] | None:
    expected = message.get("body_sha256")
    verdict = "unverifiable"
    if not expected:
        reason = (
            "cannot check: this server did not return `body_sha256` for "
            "this copy of the message, so there is nothing to verify the "
            "signature against. This is NOT a failed signature. Upgrade "
            "the server, or verify through a recipient's delivery id."
        )
    elif message.get("sealed_opened"):
        reason = (
            "cannot check: the body was already unsealed, and the signature covers the "
            "stored bytes. This is NOT a failed signature. Pass the delivery as stored: "
            "read(delivery_id, raw=True)."
        )
    else:
        received = hashlib.sha256((message.get("text_body") or "").encode()).hexdigest()
        if received == expected:
            return None
        verdict = "invalid"
        reason = (
            "the body is not the one that was signed: the bus reports sha256 "
            f"{expected} and the body it sent hashes to {received}"
        )
    return {
        "verified": False,
        "verdict": verdict,
        "reason": reason,
        "platform_said": block.get("state"),
    }


def cannot_check(block: dict[str, Any]) -> dict[str, Any]:
    version = signature_version(block)
    reason = (
        "cannot check: the message is signed with agentbus-sig-v2 but this server "
        "did not return its signed_at and nonce. This is NOT a failed signature."
    )
    if version != V2:
        reason = (
            f"cannot check: the message is signed with {version!r}, a format this client "
            "does not know. This is NOT a failed signature. Upgrade the client: "
            "uv tool install --refresh rodmena-agentbus@latest"
        )
    return {
        "verified": False,
        "verdict": "unverifiable",
        "reason": reason,
        "platform_said": block.get("state"),
    }


def check_stored_hash(content: bytes, expected: str, delivery_id: str, index: int) -> None:
    actual = hashlib.sha256(content).hexdigest()
    if actual != expected.lower():
        msg = (
            f"attachment {index} on delivery {delivery_id} does not match the sha256 its "
            f"sender signed: signed {expected}, received {actual}. Nothing was written. "
            "Ask the sender to send it again."
        )
        raise AgentBusError(msg, code="attachment_hash_mismatch")
