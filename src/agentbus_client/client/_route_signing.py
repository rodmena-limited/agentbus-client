from __future__ import annotations

from typing import Any, Protocol

SIGNATURE_FIELDS = (
    "signature",
    "signing_key_fingerprint",
    "signature_version",
    "signed_at",
    "signature_nonce",
)
REMINDER_SUBJECT = "(reminder)"
NO_THREAD: dict[str, str | None] = {"thread": None, "in_reply_to": None}


class _Sign(Protocol):
    def __call__(
        self,
        payload: dict[str, Any],
        agent: str | None,
        resolved: dict[str, Any] | None = None,
        v2: dict[str, str | None] | None = None,
    ) -> dict[str, Any]: ...


def _carried(signed: dict[str, Any]) -> dict[str, Any]:
    return {k: signed[k] for k in SIGNATURE_FIELDS if signed.get(k) is not None}


def reminder_signed(
    sign: _Sign,
    body: dict[str, Any],
    agent: str | None,
    resolved: dict[str, Any] | None,
) -> dict[str, Any]:
    target = body.get("target")
    if not target:
        return body
    subject = body.get("subject") or REMINDER_SUBJECT
    over = {**(resolved or {}), "to": [target], "cc": [], "subject": subject}
    signed = sign(
        {"text": body.get("text"), "subject": subject, "to": [target]}, agent, over, NO_THREAD
    )
    return {**body, **_carried(signed)}


def draft_send_body(payload: dict[str, Any]) -> dict[str, Any]:
    return {"text": payload["text"], "sealed": True, **_carried(payload)}


def draft_context(draft: dict[str, Any]) -> dict[str, str | None]:
    return {"thread": draft.get("thread_id") or None, "in_reply_to": None}
