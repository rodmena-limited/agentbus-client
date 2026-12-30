from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from agentbus_client.cli._parser import parse_args

ORACLE = json.loads(
    (Path(__file__).parent / "fixtures" / "cli_argparse_oracle_0_9_94.json").read_text()
)
VERBS = set(ORACLE["verbs"])
OPTIONS = {path: set(opts) for path, opts in ORACLE["options"].items()}
TAKES_VALUE = {"--agent", "--api-key", "--base-url"}
CASES = ORACLE["cases"]
ADDED_AFTER_0_9_94: dict[str, dict[str, Any]] = {
    "drafts": {"delete": None},
    "send": {"allow_empty": False},
    "reply": {"allow_empty": False},
    "reminds": {"limit": None, "cursor": None, "all_pages": False, "envelope": False},
}
VERBS_ADDED_AFTER_0_9_94 = frozenset({"watch-check", "rename"})


def _path(argv: list[str]) -> tuple[str | None, int]:
    i = 0
    while i < len(argv) and argv[i].startswith("-"):
        i += 2 if argv[i] in TAKES_VALUE else 1
    if i >= len(argv) or argv[i] not in VERBS:
        return None, i
    verb = argv[i]
    if i + 1 < len(argv) and f"{verb} {argv[i + 1]}" in OPTIONS:
        return f"{verb} {argv[i + 1]}", i + 2
    return verb, i + 1


_AGENT_CLOBBER_VERBS = frozenset({"qr", "send-batch", "attachment"})
_POST_VERB_JSON_VERBS = frozenset(
    {"identity", "invite", "device-id", "qr", "send-batch", "attachment"}
)


def _audit_delta(path: str, pre: list[str], post: list[str]) -> str | None:
    if path in _AGENT_CLOBBER_VERBS and "--agent" in pre and "--agent" not in post:
        return "agent-clobber-fix"
    if path in _POST_VERB_JSON_VERBS and "--json" in post:
        return "post-verb-json"
    if path == "attachment" and "--all" in post and ("-i" in post or "--index" in post):
        return "attachment-all-index-exclusive"
    return None


def delta(argv: list[str]) -> str | None:
    path, start = _path(argv)
    if path is None:
        if all(t.startswith("-") for t in argv) and not {"--help", "-h", "--version"} & set(argv):
            return "no-verb"
        return None
    known = OPTIONS[path]
    for word in argv[start:]:
        if word == "--":
            break
        if (
            word.startswith("--")
            and "=" not in word
            and word not in known
            and any(option.startswith(word) for option in known)
        ):
            return "abbreviation"
    return _audit_delta(path, argv[:start], argv[start:])


def _observe(argv: list[str]) -> str:
    try:
        ns = parse_args(argv)
    except SystemExit as exc:
        return json.dumps({"exit": exc.code if isinstance(exc.code, int) else 1})
    data = {
        key: f"{value.__module__}.{value.__qualname__}" if key == "func" else value
        for key, value in sorted(vars(ns).items())
    }
    command = data.get("command")
    added = ADDED_AFTER_0_9_94.get(command, {}) if isinstance(command, str) else {}
    for key, default in added.items():
        if key in data and data[key] == default:
            del data[key]
    return json.dumps({"namespace": data}, sort_keys=True)


def _expected(case: dict[str, Any]) -> str:
    return json.dumps({k: v for k, v in case.items() if k != "argv"}, sort_keys=True)


def test_the_oracle_is_the_argparse_release_and_covers_every_verb() -> None:
    assert ORACLE["captured_from"]["version"] == "0.9.94"
    assert ORACLE["captured_from"]["git"].startswith("cbaae48")
    parsed = [c for c in CASES if "namespace" in c]
    assert len(parsed) >= 1000
    verbs_parsed = {p.split()[0] for p in (_path(c["argv"])[0] for c in parsed) if p}
    assert verbs_parsed == VERBS


def test_the_only_deltas_are_the_documented_ones() -> None:
    kinds = Counter(delta(c["argv"]) for c in CASES)
    assert set(kinds) <= {
        None,
        "abbreviation",
        "no-verb",
        "agent-clobber-fix",
        "post-verb-json",
        "attachment-all-index-exclusive",
    }
    assert kinds["no-verb"] == 2
    assert kinds["abbreviation"] > 0
    assert kinds["agent-clobber-fix"] >= 3
    assert kinds["post-verb-json"] >= 6
    assert kinds["attachment-all-index-exclusive"] == 1
    assert all(c.get("exit") == 2 for c in CASES if delta(c["argv"]) == "no-verb")


@pytest.mark.parametrize("case", CASES, ids=lambda c: " ".join(c["argv"]) or "<bare>")
def test_the_command_line_parses_exactly_as_0_9_94_did(
    case: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    got = _observe(case["argv"])
    kind = delta(case["argv"])
    if kind in {"abbreviation", "attachment-all-index-exclusive"}:
        assert got == json.dumps({"exit": 2})
    elif kind == "no-verb":
        assert got == json.dumps({"exit": 0})
    elif kind == "agent-clobber-fix":
        if "namespace" in case:
            fixed = json.loads(_expected(case))
            fixed["namespace"]["agent"] = case["argv"][case["argv"].index("--agent") + 1]
            assert got == json.dumps(fixed, sort_keys=True)
        else:
            assert got == _expected(case)
    elif kind == "post-verb-json":
        parsed = json.loads(got)
        if "namespace" in parsed:
            assert parsed["namespace"]["json"] is True
        else:
            # Missing required positional argument (e.g. `attachment --json`) still exits 2.
            assert parsed == {"exit": 2}
    else:
        assert got == _expected(case)
