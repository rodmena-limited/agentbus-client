from __future__ import annotations

import io
from typing import TYPE_CHECKING, Any

from agentbus_client.hooks import _arrival, claude_code

from .test_arrival_notice_carries_the_message import (
    BODY,
    DELIVERY,
    FILES,
    FINGERPRINT,
    READER,
    SENDER,
    _args,
    _message,
    bus,
)

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

__all__ = ["bus"]


class _Counting(io.StringIO):
    def __init__(self) -> None:
        super().__init__()
        self.writes = 0

    def write(self, s: str) -> int:
        self.writes += 1
        return super().write(s)


def _full_args() -> Any:
    args = _args()
    args.full_stdout = True
    return args


def _no_socket(monkeypatch: pytest.MonkeyPatch) -> _Counting:
    monkeypatch.delenv("CLAUDE_CODE_MESSAGING_SOCKET", raising=False)
    out = _Counting()
    monkeypatch.setattr("sys.stdout", out)
    return out


def test_no_socket_prints_the_whole_notice_in_one_write(
    bus: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = bus(_message(files=FILES))
    out = _no_socket(monkeypatch)
    assert claude_code.inject(_full_args()) == 0
    text = out.getvalue()
    lines = text.splitlines()
    assert out.writes == 1
    assert lines[0] == f"AgentBus message {DELIVERY} arrived."
    assert (
        f"  Signature: VERIFIED on this machine — signed by {SENDER} "
        f"(key {FINGERPRINT}, agentbus-sig-v2)"
    ) in lines
    assert f"| {BODY}" in lines
    assert lines[-1] == f"  Save attachments:  agentbus attachment {DELIVERY} --all"
    assert "boilerplate" not in text
    assert all(method == "GET" for method, _ in fake.requests)


def test_no_socket_and_a_failed_read_still_announces(
    bus: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus(_message(), status=500)
    out = _no_socket(monkeypatch)
    assert claude_code.inject(_full_args()) == 0
    text = out.getvalue()
    assert text.startswith(f'AgentBus: {SENDER} via AgentBus sent "Alice to Charlie ping".\n')
    assert f"Read it:  agentbus show {DELIVERY}\n" in text
    assert "The message body is not included here: reading it failed (" in text
    assert "boilerplate" not in text


def test_a_dead_socket_falls_back_to_the_whole_notice(
    bus: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bus(_message())
    out = _no_socket(monkeypatch)
    monkeypatch.setenv("CLAUDE_CODE_MESSAGING_SOCKET", str(tmp_path / "gone.sock"))
    assert claude_code.inject(_full_args()) == 3
    text = out.getvalue()
    assert text.startswith(f"AgentBus message {DELIVERY} arrived.\n")
    assert f"| {BODY}\n" in text
    assert out.writes == 1


def test_without_the_flag_a_dead_socket_keeps_the_one_line(
    bus: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bus(_message())
    out = _no_socket(monkeypatch)
    monkeypatch.setenv("CLAUDE_CODE_MESSAGING_SOCKET", str(tmp_path / "gone.sock"))
    assert claude_code.inject(_args()) == 3
    assert out.getvalue() == (
        f"[9] {SENDER} via AgentBus: Alice to Charlie ping"
        f"  (marked read by this notice; read it: agentbus show {DELIVERY})\n"
    )


def test_the_cli_accepts_the_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    monkeypatch.setenv("AGENTBUS_AGENT", READER)

    def _fetch(delivery: str, _agent: str, **_k: Any) -> dict[str, Any]:
        seen.append(delivery)
        return {"error": "x"}

    monkeypatch.setattr(_arrival, "fetch", _fetch)
    out = _no_socket(monkeypatch)
    rc = claude_code.main(
        ["inject", "--full-stdout", "--sender", "p", "--subject", "s", "--delivery", DELIVERY]
    )
    assert rc == 0
    assert seen == [DELIVERY]
    assert 'AgentBus: p sent "s".' in out.getvalue()
