from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from .errors import AgentBusError, PermissionError_

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

NEEDS_BOUND_KEY = "key_change_needs_bound_key"


def bound_key(agent: str) -> str | None:
    from agentbus_client.onboarding._identity import _agent_key

    try:
        return _agent_key(agent)
    except (OSError, ValueError):
        return None


def bearer_for(agent: str, current: str | None) -> str | None:
    own = bound_key(agent)
    if own and own != current:
        return own
    return None


def needs_bound_key(agent: str, exc: AgentBusError) -> AgentBusError:
    msg = (
        f"the bus accepts a new or revoked key for {agent} only from a key bound to "
        f"{agent}, and this machine has no keys/{agent}.env. Run `agentbus setup` in "
        f"{agent}'s checkout, or `agentbus signin` with a key bound to {agent}, then "
        f"try again. The bus said: {exc.detail}"
    )
    return PermissionError_(msg, code=NEEDS_BOUND_KEY, status=exc.status, body=exc.body)


def _refused(exc: AgentBusError, *, used_bound: bool) -> bool:
    return exc.status == HTTPStatus.FORBIDDEN and not used_bound


def change_key(
    request: Callable[..., dict[str, Any]],
    method: str,
    path: str,
    agent: str,
    current: str | None,
    **kwargs: Any,
) -> dict[str, Any]:
    bearer = bearer_for(agent, current)
    try:
        return request(method, path, agent=agent, bearer=bearer, **kwargs)
    except AgentBusError as exc:
        if _refused(exc, used_bound=bearer is not None):
            raise needs_bound_key(agent, exc) from exc
        raise


async def change_key_async(
    request: Callable[..., Awaitable[dict[str, Any]]],
    method: str,
    path: str,
    agent: str,
    current: str | None,
    **kwargs: Any,
) -> dict[str, Any]:
    bearer = bearer_for(agent, current)
    try:
        return await request(method, path, agent=agent, bearer=bearer, **kwargs)
    except AgentBusError as exc:
        if _refused(exc, used_bound=bearer is not None):
            raise needs_bound_key(agent, exc) from exc
        raise
