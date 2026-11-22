from __future__ import annotations

from typing import Any

from .errors import ValidationError

_CLEAR_FIELD_REASONS = {
    "payload": (
        "this workspace is encrypted and only the text body and attachments are "
        "sealed, so a structured payload would be stored and delivered in the "
        "clear. Remove `payload` and put that content inside the sealed body."
    ),
    "html": (
        "this workspace is encrypted and only the text body and attachments are "
        "sealed, so html sent beside text would be stored in the clear or "
        "dropped. Send the content as text, or send html with no text and it "
        "is sealed as the body."
    ),
}


def _refuse_clear_fields(payload: dict[str, Any]) -> None:
    clear = []
    if payload.get("payload") is not None:
        clear.append("payload")
    if payload.get("text") and payload.get("html"):
        clear.append("html")
    if not clear:
        return
    field = clear[0]
    raise ValidationError(
        _CLEAR_FIELD_REASONS[field],
        code="validation_error",
        body={
            "code": "validation_error",
            "field": field,
            "errors": [{"field": name, "message": _CLEAR_FIELD_REASONS[name]} for name in clear],
            "detail": _CLEAR_FIELD_REASONS[field],
        },
    )
