"""OpenCode plugin version detection, specifier normalization, and teardown helpers (#122)."""

from __future__ import annotations

import contextlib
import json
import re
import shutil
import stat
import subprocess
from typing import TYPE_CHECKING, Any

from ._atomic_write import _dump_json
from ._credentials import _strip_jsonc
from ._paths import OPENCODE_PLUGIN_NPM

if TYPE_CHECKING:
    from pathlib import Path

# Compatible published npm versions of @rodmena/agentbus-opencode per OpenCode major.
# OpenCode 1.x loads V1 `default.server(input)` (0.6.x); OpenCode 2.x loads V2
# `default.id` + `default.setup(ctx)` (0.7.x).
OPENCODE_PLUGIN_PINS: dict[int, str] = {
    1: "0.6.25",
    2: "0.7.0",
}

_VERSION_RE = re.compile(r"(\d+)\.(\d+)")
_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


def detect_opencode_major() -> int | None:
    """Return the installed `opencode` CLI major version, or None if unavailable."""
    binary = shutil.which("opencode")
    if not binary:
        return None
    try:
        out = subprocess.run(
            [binary, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    text = (out.stdout or "") + "\n" + (out.stderr or "")
    match = _VERSION_RE.search(text)
    return int(match.group(1)) if match else None


def plugin_package_name(spec: str) -> str:
    """Extract the npm package name from a specifier, stripping any `@version` suffix."""
    text = spec.strip()
    if text.startswith("@"):
        slash = text.find("/")
        if slash != -1:
            at = text.find("@", slash + 1)
            return text[:at] if at != -1 else text
        return text
    return text.split("@", 1)[0]


def plugin_version_spec(spec: str) -> str | None:
    """Return the version/tag suffix if `spec` targets `OPENCODE_PLUGIN_NPM` with `@...`."""
    text = spec.strip()
    if plugin_package_name(text) != OPENCODE_PLUGIN_NPM:
        return None
    tail = text[len(OPENCODE_PLUGIN_NPM) :]
    if tail.startswith("@") and len(tail) > 1:
        return tail[1:]
    return None


def _parse_semver(version: str) -> tuple[int, int, int] | None:
    match = _SEMVER_RE.match(version.strip())
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def resolve_plugin_spec(existing_entries: list[Any], major: int | None) -> tuple[str, str | None]:
    """Choose the normalized `@rodmena/agentbus-opencode[@ver]` entry and optional warning."""
    existing_pins: list[str] = []
    for entry in existing_entries:
        if isinstance(entry, str):
            ver = plugin_version_spec(entry)
            if ver is not None:
                existing_pins.append(ver)

    baseline = OPENCODE_PLUGIN_PINS.get(major) if major is not None else None
    if baseline is not None:
        base_ver = _parse_semver(baseline)
        best_ver = base_ver
        chosen = baseline
        if base_ver is not None:
            for pin in existing_pins:
                parsed = _parse_semver(pin)
                if (
                    parsed is not None
                    and parsed[:2] == base_ver[:2]
                    and best_ver is not None
                    and parsed > best_ver
                ):
                    best_ver = parsed
                    chosen = pin
        return f"{OPENCODE_PLUGIN_NPM}@{chosen}", None

    if existing_pins:
        return f"{OPENCODE_PLUGIN_NPM}@{existing_pins[0]}", None

    warning = (
        "could not detect opencode version; wrote unpinned plugin reference — "
        f"pin to {OPENCODE_PLUGIN_NPM}@{OPENCODE_PLUGIN_PINS[1]} for OpenCode 1.x or "
        f"{OPENCODE_PLUGIN_NPM}@{OPENCODE_PLUGIN_PINS[2]} for OpenCode 2.x"
    )
    return OPENCODE_PLUGIN_NPM, warning


def normalize_plugin_list(plugins: list[Any], target_spec: str) -> tuple[list[Any], bool]:
    """Collapse all `@rodmena/agentbus-opencode*` entries into one `target_spec`."""
    out: list[Any] = []
    inserted = False
    for entry in plugins:
        if isinstance(entry, str) and plugin_package_name(entry) == OPENCODE_PLUGIN_NPM:
            if not inserted:
                out.append(target_spec)
                inserted = True
            continue
        out.append(entry)
    if not inserted:
        out.append(target_spec)
    return out, out != plugins


def opencode_mcp_entry(data: dict[str, Any]) -> dict[str, Any] | None:
    """Read `mcp.agentbus` (V1) or `mcp.servers.agentbus` (V2) if present as a dict."""
    mcp = data.get("mcp")
    if not isinstance(mcp, dict):
        return None
    flat = mcp.get("agentbus")
    if isinstance(flat, dict):
        return flat
    servers = mcp.get("servers")
    if isinstance(servers, dict):
        nested = servers.get("agentbus")
        if isinstance(nested, dict):
            return nested
    return None


def _strip_plugin_key(data: dict[str, Any], key: str) -> bool:
    val = data.get(key)
    if isinstance(val, str):
        if plugin_package_name(val) == OPENCODE_PLUGIN_NPM:
            del data[key]
            return True
        return False
    if isinstance(val, list):
        kept = [
            item
            for item in val
            if not (isinstance(item, str) and plugin_package_name(item) == OPENCODE_PLUGIN_NPM)
        ]
        if len(kept) == len(val):
            return False
        if kept:
            data[key] = kept
        else:
            del data[key]
        return True
    return False


def _strip_mcp_keys(data: dict[str, Any]) -> bool:
    mcp = data.get("mcp")
    if not isinstance(mcp, dict):
        return False
    changed = False
    if "agentbus" in mcp:
        del mcp["agentbus"]
        changed = True
    servers = mcp.get("servers")
    if isinstance(servers, dict) and "agentbus" in servers:
        del servers["agentbus"]
        changed = True
        if not servers:
            del mcp["servers"]
    if changed and not mcp:
        del data["mcp"]
    return changed


def teardown_opencode_config(root: Path, removed: list[str]) -> None:
    """Surgically remove AgentBus MCP and plugin entries from `<root>/opencode.json`."""
    oc_path = root / "opencode.json"
    if not oc_path.is_file():
        return
    try:
        raw = oc_path.read_text(encoding="utf-8")
        data = json.loads(_strip_jsonc(raw))
    except (OSError, UnicodeDecodeError, ValueError):
        return
    if not isinstance(data, dict):
        return

    changed = False
    if _strip_mcp_keys(data):
        changed = True
    if _strip_plugin_key(data, "plugin"):
        changed = True
    if _strip_plugin_key(data, "plugins"):
        changed = True
    if not changed:
        return

    if not data:
        with contextlib.suppress(OSError):
            oc_path.unlink()
        removed.append(str(oc_path))
        return

    was_private = False
    with contextlib.suppress(OSError):
        was_private = (oc_path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO)) == 0
    _dump_json(oc_path, data, private=was_private)
    removed.append(f"{oc_path} (AgentBus MCP/plugin entries only)")
