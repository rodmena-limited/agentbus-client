from __future__ import annotations

from typing import Any

RENAMED_CODE = "agent_renamed"
RENAMED_PREFIX = "AGENT RENAMED:"


def renamed_names(body: object) -> tuple[str, str] | None:
    if not isinstance(body, dict) or body.get("code") != RENAMED_CODE:
        return None
    previous = body.get("previous_name")
    current = body.get("current_name")
    if not isinstance(previous, str) or not isinstance(current, str) or not current:
        return None
    return previous, current


def renamed_lines(previous: str, current: str) -> list[str]:
    return [
        f"{RENAMED_PREFIX} agent '{previous}' was renamed to '{current}'.",
        f"  This checkout still acts as '{previous}'. Point it at the new name:",
        f"      agentbus rename {current} --agent {previous}",
        "  It moves the local key files and wiring to the new name; nothing is re-registered.",
    ]


def renamed_notices(result: object) -> list[str]:
    if not isinstance(result, dict):
        return []
    raw = result.get("renamed")
    entries: list[Any] = raw if isinstance(raw, list) else [raw]
    lines = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        old, new = entry.get("from"), entry.get("to")
        if isinstance(old, str) and isinstance(new, str) and old and new:
            lines.append(f"note: '{old}' is now called '{new}'; use the new name from now on")
    return lines


def renamed_text_from_bytes(raw: bytes) -> str | None:
    import json

    try:
        names = renamed_names(json.loads(raw.decode()))
    except (ValueError, UnicodeDecodeError):
        return None
    return " ".join(line.strip() for line in renamed_lines(*names)) if names else None
