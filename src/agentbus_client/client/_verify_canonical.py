from __future__ import annotations

import hashlib
from typing import Any

from .errors import AgentBusError

V2 = "agentbus-sig-v2"


def signature_version(block: dict[str, Any]) -> str:
    form = (block.get("verify_yourself") or {}).get("canonical_form")
    return V2 if form == V2 else "agentbus-sig-v1"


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

    to = [str(x) for x in signed_for.get("to") or []]
    cc = [str(x) for x in signed_for.get("cc") or []]
    subject = message.get("subject")
    priority = str(message.get("priority") or "normal")
    if signature_version(block) != V2:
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


def missing_v2_fields(block: dict[str, Any]) -> dict[str, Any]:
    return {
        "verified": False,
        "verdict": "unverifiable",
        "reason": (
            "cannot check: the message is signed with agentbus-sig-v2 but this server "
            "did not return its signed_at and nonce. This is NOT a failed signature."
        ),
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
