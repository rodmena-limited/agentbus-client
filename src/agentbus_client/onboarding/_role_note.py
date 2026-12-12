from __future__ import annotations

from typing import Any

_RENAME_HINT = "To give this agent a different name, keeping its address, inbox and history: "


def role_ignored_lines(result: dict[str, Any]) -> list[str]:
    ignored = result.get("role_ignored")
    if not isinstance(ignored, dict):
        return []
    name = (result.get("agent") or {}).get("name") or "this agent"
    line = (
        f"NOTE — your role '{ignored.get('requested')}' was NOT applied: '{name}' already "
        f"exists and keeps its stored role '{ignored.get('kept')}'. "
        f"{_RENAME_HINT}`agentbus rename <new-name>`."
    )
    return [line]


def note_unapplied_role(
    report: list[str],
    name: str | None,
    role: str | None,
    registered: str,
    result: dict[str, Any],
) -> None:
    advisory = role_ignored_lines(result)
    if advisory:
        report.extend(advisory)
        return
    if role and name and not name.startswith(f"{role}-"):
        report.append(
            f"NOTE — your --role '{role}' was NOT applied. This checkout already "
            f"DECLARES the name '{name}' (in .agentbus/agent and/or "
            f".claude/settings.local.json), and a declared name outranks a role. "
            f"If you just retired '{name}', re-registering it here has brought it "
            f"back. {_RENAME_HINT}`agentbus rename <new-name>`. To stop using it in "
            f"this checkout: `agentbus teardown`, then re-run setup."
        )
    if role and not name and not registered.startswith(f"{role}-"):
        report.append(
            f"NOTE — your --role '{role}' was NOT applied: this checkout already has "
            f"the identity '{registered}'. {_RENAME_HINT}`agentbus rename <new-name>`."
        )
