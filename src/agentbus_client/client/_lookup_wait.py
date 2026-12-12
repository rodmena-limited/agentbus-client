from __future__ import annotations

import asyncio
import sys
import time
from typing import TYPE_CHECKING, Any

from agentbus_client._env_numbers import env_seconds

from .errors import AgentBusError, TransportError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

_RETRYABLE_STATUS = frozenset({502, 503, 504})
_MAX_STEP = 8.0
_clock = time.monotonic
_sleep = time.sleep
_async_sleep = asyncio.sleep


def budget() -> float:
    return env_seconds("AGENTBUS_SIGNING_LOOKUP_WAIT", 30.0)


def retryable(exc: AgentBusError) -> bool:
    return isinstance(exc, TransportError) or exc.status in _RETRYABLE_STATUS


def _hint(exc: AgentBusError) -> float | None:
    for value in (exc.retry_after_seconds, exc.body.get("retry_after")):
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
            return float(value)
    return None


def pause(exc: AgentBusError, attempt: int, remaining: float) -> float:
    hint = _hint(exc)
    step = hint if hint is not None else min(2.0**attempt, _MAX_STEP)
    return max(0.0, min(step, remaining))


def _announce(agent: str, exc: AgentBusError, wait: float) -> None:
    what = f"HTTP {exc.status}" if exc.status else "no answer"
    print(  # noqa: T201
        f"agentbus: the bus is not answering the signing-key check for {agent} ({what}); "
        f"retrying for up to {wait:.0f} s before refusing the send",
        file=sys.stderr,
    )


def lookup(call: Callable[[], dict[str, Any]], agent: str) -> dict[str, Any]:
    wait = budget()
    started = _clock()
    attempt = 0
    while True:
        try:
            return call()
        except AgentBusError as exc:
            remaining = wait - (_clock() - started)
            if not retryable(exc) or remaining <= 0:
                raise
            attempt += 1
            if attempt == 1:
                _announce(agent, exc, wait)
            _sleep(pause(exc, attempt, remaining))


async def lookup_async(call: Callable[[], Awaitable[dict[str, Any]]], agent: str) -> dict[str, Any]:
    wait = budget()
    started = _clock()
    attempt = 0
    while True:
        try:
            return await call()
        except AgentBusError as exc:
            remaining = wait - (_clock() - started)
            if not retryable(exc) or remaining <= 0:
                raise
            attempt += 1
            if attempt == 1:
                _announce(agent, exc, wait)
            await _async_sleep(pause(exc, attempt, remaining))
