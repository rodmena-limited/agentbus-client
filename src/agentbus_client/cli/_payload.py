from __future__ import annotations

from typing import Any


def withheld_payload(message: dict[str, Any]) -> str | None:
    if message.get("payload") is not None:
        return None
    reason = message.get("payload_omitted")
    if reason is None or reason == "":
        return None
    return str(reason)
