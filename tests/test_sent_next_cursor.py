"""#105 (SPECS/0105): `agentbus sent` pages on the opaque `next_cursor`.

The announced contract: GET /v1/sent returns next_cursor, null on the last
page, and the client sends it back verbatim as `cursor`. Production ba1bf11
still returned the old timestamp `cursor` on 2026-11-21, so a page without the
`next_cursor` key keeps the legacy path.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .test_sent_verb import FakeBus, _row, _run

if TYPE_CHECKING:
    import pytest


class NextCursorBus(FakeBus):
    """Opaque tokens that are not integers, plus a stale legacy `cursor`."""

    def sent(
        self, *, limit: int, cursor: str | None = None, agent: str | None = None
    ) -> dict[str, Any]:
        self.calls.append({"limit": limit, "cursor": cursor})
        start = 0 if cursor is None else int(cursor.removeprefix("opaque-"))
        page = self.rows[start : start + self.page_size]
        nxt = start + self.page_size
        return {
            "messages": page,
            "count": len(page),
            "next_cursor": f"opaque-{nxt}" if nxt < len(self.rows) else None,
            "cursor": "2026-11-21T04:25:40.328345Z",
        }


def test_next_cursor_is_echoed_verbatim_and_null_ends_the_walk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [_row(i, "th_x") for i in range(1, 6)]
    bus = NextCursorBus(rows, page_size=2)
    rc, out, err = _run(monkeypatch, bus, thread="th_none")
    assert rc == 0
    assert [c["cursor"] for c in bus.calls] == [None, "opaque-2", "opaque-4"]
    assert "incomplete" not in err
    assert "no sent messages" in out


def test_rows_from_every_next_cursor_page_are_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [_row(1, "th_x"), _row(2, "th_x"), _row(3, "th_a"), _row(4, "th_x"), _row(5, "th_a")]
    bus = NextCursorBus(rows, page_size=2)
    rc, out, _ = _run(monkeypatch, bus, thread="th_a")
    assert rc == 0
    assert "msg_3" in out
    assert "msg_5" in out
    assert "msg_1" not in out
    assert len(bus.calls) == 3


def test_a_null_next_cursor_wins_over_a_legacy_cursor(monkeypatch: pytest.MonkeyPatch) -> None:
    bus = NextCursorBus([_row(1, "th_x")], page_size=2)
    rc, _, err = _run(monkeypatch, bus, thread="th_none")
    assert rc == 0
    assert len(bus.calls) == 1
    assert "incomplete" not in err


def test_a_page_without_next_cursor_keeps_the_legacy_cursor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [_row(i, "th_x") for i in range(1, 5)]
    bus = FakeBus(rows, page_size=2)
    _run(monkeypatch, bus, thread="th_none")
    assert [c["cursor"] for c in bus.calls] == [None, "2"]
