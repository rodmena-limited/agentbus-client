from __future__ import annotations

import base64
import hashlib
import secrets
import time
from typing import Any

from .errors import AgentBusError


def v2_context(
    payload: dict[str, Any], context: dict[str, str | None] | None
) -> dict[str, str | None] | None:
    if context is None or payload.get("guarantee") == "fire_and_forget":
        return None
    if payload.get("html") or payload.get("payload") is not None:
        return None
    return context


def attachment_digests(items: list[dict[str, Any]]) -> list[tuple[str, str]]:
    digests = []
    for item in items:
        filename = str(item.get("filename") or "")
        if "\r" in filename or "\n" in filename:
            msg = (
                f"attachment filename {filename!r} contains a line break, which a "
                "signature cannot cover. Rename the file and send again."
            )
            raise AgentBusError(msg, code="validation_error")
        raw = base64.b64decode(item["content_base64"])
        digests.append((hashlib.sha256(raw).hexdigest(), filename))
    return digests


def sign_fields(
    private: str,
    payload: dict[str, Any],
    over: dict[str, Any],
    *,
    sender: str,
    context: dict[str, str | None],
) -> dict[str, Any]:
    from agentbus_client import _signing

    created = int(time.time())
    nonce = secrets.token_hex(16)
    body = payload.get("text") or ""
    canonical = _signing.canonical_bytes_v2(
        sender=sender,
        to=list(over.get("to") or payload.get("to") or []),
        cc=list(over.get("cc") or payload.get("cc") or []),
        subject=over.get("subject") or payload.get("subject"),
        priority=payload.get("priority") or "normal",
        thread=context.get("thread"),
        in_reply_to=context.get("in_reply_to"),
        body_sha256=hashlib.sha256(body.encode()).hexdigest(),
        attachments=attachment_digests(payload.get("attachments") or []),
        created=created,
        nonce=nonce,
    )
    return {
        "signature": _signing.sign(private, canonical),
        "signing_key_fingerprint": _signing.fingerprint(_signing.public_from_private(private)),
        "signature_version": _signing.SIGNATURE_VERSION_V2,
        "signed_at": created,
        "signature_nonce": nonce,
    }


def signed_v2(  # noqa: PLR0913
    private: str,
    payload: dict[str, Any],
    over: dict[str, Any],
    *,
    sender: str,
    context: dict[str, str | None],
    required: bool,
) -> dict[str, Any]:
    from ._signing_policy import SigningUnavailableError

    try:
        fields = sign_fields(private, payload, over, sender=sender, context=context)
    except AgentBusError:
        raise
    except Exception as exc:
        if required:
            raise SigningUnavailableError(sender, f"signing failed ({exc})") from exc
        return payload
    return {**payload, **fields}
