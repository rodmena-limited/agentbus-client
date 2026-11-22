"""#105 (SPECS/0105): `agentbus sent` pages on the opaque `cursor`.

Production e049888 (2026-11-21) returns `cursor` as `<microseconds>.<message
id>` and documents it as opaque: send it back unchanged, stop on null.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .test_sent_verb import FakeBus, _row, _run

if TYPE_CHECKING:
    import pytest


def _token(index: int) -> str:
    return f"{1795303446306951 - index}.01M806S5RZN5K4N4BZFFKJYV{index:02d}"


class OpaqueCursorBus(FakeBus):
    """Tokens shaped like production's, mapped back to offsets server-side."""

    def sent(
        self, *, limit: int, cursor: str | None = None, agent: str | None = None
    ) -> dict[str, Any]:
        self.calls.append({"limit": limit, "cursor": cursor})
        offsets = {_token(i): i for i in range(len(self.rows) + 1)}
        start = 0 if cursor is None else offsets[cursor]
        page = self.rows[start : start + self.page_size]
        nxt = start + self.page_size
        return {
            "messages": page,
            "count": len(page),
            "cursor": _token(nxt) if nxt < len(self.rows) else None,
        }


def test_the_cursor_is_echoed_verbatim_and_null_ends_the_walk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [_row(i, "th_x") for i in range(1, 6)]
    bus = OpaqueCursorBus(rows, page_size=2)
    rc, out, err = _run(monkeypatch, bus, thread="th_none")
    assert rc == 0
    assert [c["cursor"] for c in bus.calls] == [None, _token(2), _token(4)]
    assert "incomplete" not in err
    assert "no sent messages" in out


def test_rows_from_every_page_are_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [_row(1, "th_x"), _row(2, "th_x"), _row(3, "th_a"), _row(4, "th_x"), _row(5, "th_a")]
    bus = OpaqueCursorBus(rows, page_size=2)
    rc, out, _ = _run(monkeypatch, bus, thread="th_a")
    assert rc == 0
    assert "msg_3" in out
    assert "msg_5" in out
    assert "msg_1" not in out
    assert len(bus.calls) == 3


def test_a_single_page_with_null_cursor_makes_one_call(monkeypatch: pytest.MonkeyPatch) -> None:
    bus = OpaqueCursorBus([_row(1, "th_x")], page_size=2)
    rc, _, err = _run(monkeypatch, bus, thread="th_none")
    assert rc == 0
    assert len(bus.calls) == 1
    assert "incomplete" not in err
