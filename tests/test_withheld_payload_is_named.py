"""#110 (SPECS/0110): a payload the server withheld is not "no payload".

Server build d4b9693 (#439) answers a row whose payload is nested too deeply
with payload null and payload_omitted "depth" (agentbus-8dc08d, message
01M80WGXYEDGJ3ZW5DYP1GQ1B9).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from agentbus_client import cli
from agentbus_client.cli import _payload, _read, _sigline

if TYPE_CHECKING:
    from collections.abc import Callable


def _delivery(**extra: Any) -> dict[str, Any]:
    return {"text_body": "body text", "attachments": [], **extra}


def _thread(message: dict[str, Any]) -> dict[str, Any]:
    base = {
        "id": "msg_1",
        "sender_display": "alice",
        "sender_address": "alice@x",
        "created_at": "2026-11-22T00:00:00Z",
        "text_body": "body text",
    }
    return {
        "thread": {"id": "th_1", "subject": "s", "state": "open"},
        "messages": [{**base, **message}],
    }


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ({"payload": None, "payload_omitted": "depth"}, "depth"),
        ({"payload_omitted": "size"}, "size"),
        ({"payload": {"k": 1}, "payload_omitted": "depth"}, None),
        ({"payload": None, "payload_omitted": None}, None),
        ({"payload": None, "payload_omitted": ""}, None),
        ({"payload": None}, None),
        ({}, None),
    ],
)
def test_withheld_payload_three_states(message: dict[str, Any], expected: str | None) -> None:
    assert _payload.withheld_payload(message) == expected


def _out(fn: Callable[[], object], capsys: pytest.CaptureFixture[str]) -> str:
    fn()
    return capsys.readouterr().out


def test_show_names_the_withheld_payload(capsys: pytest.CaptureFixture[str]) -> None:
    withheld = _delivery(payload=None, payload_omitted="depth")
    out = _out(lambda: _read._print_content(withheld), capsys)
    assert "-- payload: withheld by the server (depth); its content is not shown" in out
    assert "null" not in out


def test_show_says_nothing_when_there_is_no_payload(capsys: pytest.CaptureFixture[str]) -> None:
    out = _out(lambda: _read._print_content(_delivery(payload=None)), capsys)
    assert "payload" not in out


def test_show_prints_a_present_payload_unchanged(capsys: pytest.CaptureFixture[str]) -> None:
    out = _out(lambda: _read._print_content(_delivery(payload={"k": 1})), capsys)
    assert '-- payload:\n{\n  "k": 1\n}' in out
    assert "withheld" not in out


def test_thread_names_the_withheld_payload(capsys: pytest.CaptureFixture[str]) -> None:
    out = _out(
        lambda: cli._render_thread(_thread({"payload": None, "payload_omitted": "depth"})),
        capsys,
    )
    assert "carries a structured payload the server withheld (depth)" in out


def test_thread_without_payload_mentions_none(capsys: pytest.CaptureFixture[str]) -> None:
    out = _out(lambda: cli._render_thread(_thread({"payload": None})), capsys)
    assert "message msg_1" in out
    assert "payload" not in out


def test_signature_line_counts_the_withheld_payload() -> None:
    lines = _sigline._unsigned_lines(_delivery(payload=None, payload_omitted="depth"))
    assert lines[0].startswith(
        "Signed:  no — this message carries a structured payload the server withheld (depth)"
    )


def test_signature_line_without_payload_is_unchanged() -> None:
    lines = _sigline._unsigned_lines(_delivery(payload=None))
    assert lines[0] == ("Signed:  no — there is no signature here to verify. This is NOT a failed")
