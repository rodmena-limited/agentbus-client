from __future__ import annotations

import contextlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from ._atomic_write import write_text_atomic
from ._paths import _git_root_or_none, _keys_dir, _load_json, _signin_state_path

_AGENT_LINE = re.compile(r"^(\s*(?:export\s+)?AGENTBUS_AGENT=).*$")
_KEY_LINE = re.compile(r"^\s*(?:export\s+)?AGENTBUS_API_KEY=(.*)$")


@dataclass(frozen=True)
class FileMove:
    label: str
    source: Path
    target: Path
    content: str


@dataclass(frozen=True)
class MovePlan:
    moves: list[FileMove]
    conflicts: list[str]


def _env_for(text: str, new: str) -> str:
    lines = [_AGENT_LINE.sub(lambda m: f"{m.group(1)}{new}", line) for line in text.splitlines()]
    return "\n".join(lines) + ("\n" if text.endswith("\n") or not text else "")


def _api_key(text: str) -> str | None:
    for line in text.splitlines():
        match = _KEY_LINE.match(line)
        if match:
            return match.group(1).strip().strip("'\"") or None
    return None


def _read(path: Path) -> str | None:
    try:
        return path.read_text()
    except FileNotFoundError:
        return None


def _plan_pair(
    plan: MovePlan, label: str, source: Path, target: Path, *, env_for: str | None
) -> None:
    src_text = _read(source)
    dst_text = _read(target)
    if src_text is None:
        if dst_text is not None and env_for is not None:
            wanted = _env_for(dst_text, env_for)
            if wanted != dst_text:
                plan.moves.append(FileMove(label, target, target, wanted))
        return
    content = _env_for(src_text, env_for) if env_for is not None else src_text
    if dst_text is not None:
        same = (
            _api_key(src_text) == _api_key(dst_text)
            if env_for is not None
            else src_text.strip() == dst_text.strip()
        )
        if not same:
            plan.conflicts.append(
                f"{label}: {target} already exists and holds a DIFFERENT key than "
                f"{source}. Nothing was moved. Decide which one this agent keeps, move "
                "the other aside, then re-run."
            )
            return
    plan.moves.append(FileMove(label, source, target, content))


def _superseded_pairs(old: str, new: str) -> list[tuple[Path, Path]]:
    from agentbus_client import sealing

    old_slug, new_slug = sealing.agent_slug(old), sealing.agent_slug(new)
    directory = _keys_dir()
    if not directory.is_dir():
        return []
    shape = re.compile(rf"sealing-{re.escape(old_slug)}(-[0-9a-f]{{16}})?\.key\.superseded")
    pairs = []
    for path in sorted(directory.iterdir()):
        match = shape.fullmatch(path.name)
        if match:
            suffix = match.group(1) or ""
            pairs.append((path, directory / f"sealing-{new_slug}{suffix}.key.superseded"))
    return pairs


def plan_key_moves(old: str, new: str) -> MovePlan:
    from agentbus_client import sealing

    plan = MovePlan([], [])
    if sealing.agent_slug(old) == sealing.agent_slug(new):
        return plan
    keys = _keys_dir()
    _plan_pair(
        plan,
        "bound key",
        keys / sealing.bound_env_filename(old),
        keys / sealing.bound_env_filename(new),
        env_for=new,
    )
    _plan_pair(plan, "sealing key", sealing.key_path(old), sealing.key_path(new), env_for=None)
    _plan_pair(
        plan,
        "signing key",
        sealing.signing_key_path(old),
        sealing.signing_key_path(new),
        env_for=None,
    )
    for source, target in _superseded_pairs(old, new):
        _plan_pair(plan, "superseded sealing key", source, target, env_for=None)
    return plan


def apply_moves(moves: list[FileMove]) -> list[str]:
    done = []
    for move in moves:
        write_text_atomic(move.target, move.content, private=True)
        if move.source != move.target:
            move.source.unlink(missing_ok=True)
            done.append(f"{move.label}: {move.source} -> {move.target}")
        else:
            done.append(f"{move.label}: {move.target} now names the new agent")
    return done


def _rewire_agent_file(old: str, new: str, notes: list[str]) -> None:
    root = _git_root_or_none() or Path.cwd()
    path = root / ".agentbus" / "agent"
    current = (_read(path) or "").strip()
    if current == old:
        write_text_atomic(path, f"{new}\n")
        notes.append(f"wired: {path} -> {new}")
    elif current == new:
        notes.append(f"wired: {path} (already {new})")
    elif current:
        notes.append(f"left alone: {path} names '{current}', not '{old}'")


def _rewire_settings(old: str, new: str, notes: list[str]) -> None:
    from ._atomic_write import _dump_json
    from ._identity import _project_claude_dir

    path = _project_claude_dir() / "settings.local.json"
    if not path.exists():
        return
    data = _load_json(path)
    env = data.get("env")
    if not isinstance(env, dict):
        return
    current = env.get("AGENTBUS_AGENT")
    if current == old:
        env["AGENTBUS_AGENT"] = new
        _dump_json(path, data)
        notes.append(f"wired: {path} env.AGENTBUS_AGENT -> {new}")
    elif current == new:
        notes.append(f"wired: {path} (already {new})")
    elif current:
        notes.append(f"left alone: {path} names '{current}', not '{old}'")


def _rewire_signin_default(old: str, new: str, notes: list[str]) -> None:
    path = _signin_state_path()
    with contextlib.suppress(OSError, ValueError):
        state = json.loads(path.read_text())
        if isinstance(state, dict) and state.get("default_agent") == old:
            state["default_agent"] = new
            write_text_atomic(path, json.dumps(state) + "\n", private=True)
            notes.append(f"signin default: {path} -> {new}")


def rewire_project(old: str, new: str) -> list[str]:
    notes: list[str] = []
    if old == new:
        return notes
    _rewire_settings(old, new, notes)
    _rewire_signin_default(old, new, notes)
    _rewire_agent_file(old, new, notes)
    return notes
