"""Typed sync and async clients for the AgentBus API."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from agentbus_client._renamed import renamed_names

if TYPE_CHECKING:
    import httpx

# ------------------------------------------------------------------ errors


class AgentBusError(Exception):
    """Base error. `code` mirrors the API's stable error code."""

    def __init__(
        self,
        detail: str,
        *,
        code: str = "error",
        status: int = 0,
        body: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        self.code = code
        self.status = status
        self.body = body or {}
        self.retry_after_seconds: float | None = None


class AuthError(AgentBusError):
    """401 — the key is missing, malformed, or revoked."""


class PermissionError_(AgentBusError):  # noqa: N801
    """403 — this key may not do that, or may not act as that agent."""


class NotFoundError(AgentBusError):
    """404 — unknown, or belonging to another workspace."""


class ValidationError(AgentBusError):
    """422 / 413 — fix the request."""


class AgentRenamed(ValidationError):
    def __init__(self, detail: str, **kwargs: Any) -> None:
        super().__init__(detail, **kwargs)
        self.previous_name: str = str(self.body.get("previous_name") or "")
        self.current_name: str = str(self.body.get("current_name") or "")


class QuotaExceeded(AgentBusError):
    """429 quota_exceeded. `retry_after` and `reset_at` are always present."""

    def __init__(self, detail: str, **kwargs: Any) -> None:
        super().__init__(detail, **kwargs)
        self.retry_after: int | None = self.body.get("retry_after")
        self.reset_at: str | None = self.body.get("reset_at")
        self.blocking_policy: dict[str, Any] = self.body.get("blocking_policy") or {}


class RateLimited(QuotaExceeded):
    """429 rate_limited — a burst limit, not a daily budget."""


class ServiceUnavailable(AgentBusError):
    """503 — one of our dependencies could not answer. Never a verdict about you."""

    def __init__(self, detail: str, **kwargs: Any) -> None:
        super().__init__(detail, **kwargs)
        self.retry_after: int | None = self.body.get("retry_after")


class TransportError(AgentBusError):
    """The request never got an answer."""


_HTTP_BAD_REQUEST = 400
_HTTP_TOO_MANY_REQUESTS = 429

_ERRORS = {
    401: AuthError,
    403: PermissionError_,
    404: NotFoundError,
    409: ValidationError,
    413: ValidationError,
    422: ValidationError,
    503: ServiceUnavailable,
}


def _raise_for(response: httpx.Response) -> None:
    if response.status_code < _HTTP_BAD_REQUEST:
        return
    try:
        parsed = response.json()
    except (ValueError, RecursionError):
        parsed = None
    body = parsed if isinstance(parsed, dict) else {}
    code = body.get("code", "error")
    detail = body.get("detail") or body.get("title") or response.text[:300]
    if response.status_code == _HTTP_TOO_MANY_REQUESTS:
        cls: type[AgentBusError] = RateLimited if code == "rate_limited" else QuotaExceeded
    elif renamed_names(body) is not None:
        cls = AgentRenamed
    else:
        cls = _ERRORS.get(response.status_code, AgentBusError)
    error = cls(detail, code=code, status=response.status_code, body=body)
    error.retry_after_seconds = _retry_after_header(response)
    raise error


def _retry_after_header(response: httpx.Response) -> float | None:
    raw = (response.headers.get("retry-after") or "").strip()
    if raw.isdigit():
        return float(raw)
    return None


def _decoded_body(response: httpx.Response) -> Any:  # noqa: ANN401
    if not response.content:
        return None
    try:
        return response.json()
    except (ValueError, RecursionError) as exc:
        detail = (
            f"the bus answered {response.status_code} with a body that is not JSON, so something "
            "between here and the bus may be answering for it. Check AGENTBUS_BASE_URL and the "
            "network, then retry."
        )
        raise AgentBusError(
            detail, code="unreadable_response", status=response.status_code
        ) from exc


class SelfReplyError(AgentBusError):
    """A reply whose ONLY resolved recipient is the agent sending it (#53).

    Raised client-side, before any message is created. The server's rule —
    a reply answers the parent's SENDER — is correct; what it cannot know is
    that the caller pasted its OWN outbound message id (the one `agentbus
    send` printed) and meant the other party. Reported by a platform whose
    reply landed in its own inbox while the counterparty waited (their thread
    01M1EFPRKJ9V8MF6JKSDJJF7AT, 12:40Z). Pass `allow_self=True` to send to
    yourself on purpose.
    """

    def __init__(self, detail: str, *, message_id: str, acting: str, **kwargs: Any) -> None:
        kwargs.setdefault("code", "self_reply_refused")
        super().__init__(detail, **kwargs)
        self.message_id = message_id
        self.acting = acting


class EmptyBodyError(AgentBusError):
    def __init__(self, detail: str, **kwargs: Any) -> None:
        kwargs.setdefault("code", "empty_body_refused")
        super().__init__(detail, **kwargs)


class IncompleteListing(AgentBusError):
    def __init__(self, detail: str, *, pages: int, rows: int, **kwargs: Any) -> None:
        kwargs.setdefault("code", "incomplete_listing")
        super().__init__(detail, **kwargs)
        self.pages = pages
        self.rows = rows
