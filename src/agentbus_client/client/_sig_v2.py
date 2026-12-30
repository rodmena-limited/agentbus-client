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
    if context is None:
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


def resolved_list(over: dict[str, Any], payload: dict[str, Any], key: str) -> list[str]:
    """Return `over[key]` when explicitly present and not None, else `payload.get(key)`.

    Preserves explicit empty lists such as `over["cc"] == []` when the server's
    reply resolver deduplicates a cc recipient that is already in `to` (#124).
    """
    val = over[key] if key in over and over[key] is not None else payload.get(key)
    return list(val or [])


def resolved_str(over: dict[str, Any], payload: dict[str, Any], key: str) -> str | None:
    """Return `over[key]` when explicitly present and not None, else `payload.get(key)`."""
    val = over[key] if key in over and over[key] is not None else payload.get(key)
    return None if val is None else str(val)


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
        to=resolved_list(over, payload, "to"),
        cc=resolved_list(over, payload, "cc"),
        subject=resolved_str(over, payload, "subject"),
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
