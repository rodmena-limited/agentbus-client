from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any

import httpx
import pytest

from agentbus_client import sealing
from agentbus_client.client import AgentBus, AsyncAgentBus, _lookup_wait, _signing_policy as policy

if TYPE_CHECKING:
    from collections.abc import Iterator

AGENT = "gina-117aaa"
PEER = "hugo-117bbb"


class _Server:
    def __init__(self, failures: list[Any]) -> None:
        _priv, self.peer_public = sealing.ensure_keypair(PEER)
        self.failures = list(failures)
        self.gets = 0
        self.posted: list[dict[str, Any]] = []
        self.published: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body: dict[str, Any] = json.loads(request.content) if request.content else {}
        if path == "/v1/recipients/resolve":
            return httpx.Response(
                200,
                json={
                    "encrypted": True,
                    "external": False,
                    "to": [PEER],
                    "cc": [],
                    "subject": "hello",
                    "keys": {PEER: [{"public_key": self.peer_public}]},
                    "missing_keys": [],
                },
            )
        if path == f"/v1/agents/{AGENT}/pubkey" and request.method == "GET":
            self.gets += 1
            if self.failures:
                failure = self.failures.pop(0)
                if isinstance(failure, Exception):
                    raise failure
                response: httpx.Response = failure
                return response
            return httpx.Response(200, json={"keys": []})
        if path == f"/v1/agents/{AGENT}/pubkey" and request.method == "POST":
            self.published.append(body)
            return httpx.Response(200, json={"fingerprint": "f"})
        if path == "/v1/messages":
            self.posted.append(body)
            return httpx.Response(200, json={"message_id": "m-1", "deliveries": []})
        return httpx.Response(599, json={"detail": f"unexpected {request.method} {path}"})


def _down(status: int = 503, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, text="no healthy upstream", headers=headers or {})


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    async def async_sleep(self, seconds: float) -> None:
        self.sleep(seconds)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Clock]:
    fake = _Clock()
    monkeypatch.setenv("AGENTBUS_SDK_RESILIENCE", "0")
    monkeypatch.delenv("AGENTBUS_SIGNING_LOOKUP_WAIT", raising=False)
    monkeypatch.setattr(_lookup_wait, "_clock", lambda: fake.now)
    monkeypatch.setattr(_lookup_wait, "_sleep", fake.sleep)
    monkeypatch.setattr(_lookup_wait, "_async_sleep", fake.async_sleep)
    policy.forget()
    yield fake
    policy.forget()


def _bus(server: _Server) -> AgentBus:
    bus = AgentBus(api_key="ab_sk_test_test", agent=AGENT, base_url="https://bus.test")
    bus._client.close()
    bus._client = httpx.Client(base_url=bus.base_url, transport=httpx.MockTransport(server))
    return bus


def test_a_send_goes_through_once_the_bus_comes_back(
    clock: _Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    server = _Server([_down(), _down(502), _down(504)])
    _bus(server).send(PEER, subject="hello", text="after the deploy")
    assert server.gets == 4
    assert clock.sleeps == [2.0, 4.0, 8.0]
    assert len(server.posted) == 1
    assert server.posted[0]["signature"]
    assert len(server.published) == 1
    err = capsys.readouterr().err
    assert err.count("not answering the signing-key check") == 1
    assert "HTTP 503" in err


def test_the_send_is_refused_when_the_bus_stays_down_past_the_budget(clock: _Clock) -> None:
    server = _Server([_down()] * 100)
    with pytest.raises(policy.SigningUnavailableError) as caught:
        _bus(server).send(PEER, subject="hello", text="never sent")
    assert "could not say whether its signing key is published" in str(caught.value)
    assert server.posted == []
    assert server.published == []
    assert clock.now == pytest.approx(30.0)
    assert server.gets == 6


def test_the_budget_follows_the_environment(clock: _Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTBUS_SIGNING_LOOKUP_WAIT", "0")
    server = _Server([_down()])
    with pytest.raises(policy.SigningUnavailableError):
        _bus(server).send(PEER, subject="hello", text="x")
    assert server.gets == 1
    assert clock.sleeps == []


def test_retry_after_from_the_server_sets_the_wait(clock: _Clock) -> None:
    server = _Server([_down(headers={"Retry-After": "5"})])
    _bus(server).send(PEER, subject="hello", text="x")
    assert clock.sleeps == [5.0]
    assert len(server.posted) == 1


def test_no_answer_at_all_is_waited_out_too(clock: _Clock) -> None:
    server = _Server([httpx.ConnectError("connection reset during deploy")])
    _bus(server).send(PEER, subject="hello", text="x")
    assert server.gets == 2
    assert len(server.posted) == 1


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_other_failures_are_not_retried(clock: _Clock, status: int) -> None:
    server = _Server([httpx.Response(status, json={"detail": "no", "code": "nope"})])
    with pytest.raises(policy.SigningUnavailableError):
        _bus(server).send(PEER, subject="hello", text="x")
    assert server.gets == 1
    assert clock.sleeps == []
    assert server.posted == []


def test_not_found_still_means_publish_without_waiting(clock: _Clock) -> None:
    server = _Server([httpx.Response(404, json={"detail": "no keys", "code": "not_found"})])
    _bus(server).send(PEER, subject="hello", text="x")
    assert clock.sleeps == []
    assert len(server.published) == 1
    assert len(server.posted) == 1


def test_the_async_client_waits_out_a_deploy_and_refuses_past_the_budget(clock: _Clock) -> None:
    async def _send(server: _Server) -> None:
        bus = AsyncAgentBus(api_key="ab_sk_test_test", agent=AGENT, base_url="https://bus.test")
        await bus._client.aclose()
        bus._client = httpx.AsyncClient(
            base_url=bus.base_url, transport=httpx.MockTransport(server)
        )
        try:
            await bus.send(PEER, subject="hello", text="x")
        finally:
            await bus._client.aclose()

    recovering = _Server([_down(), _down()])
    asyncio.run(_send(recovering))
    assert clock.sleeps == [2.0, 4.0]
    assert len(recovering.posted) == 1

    policy.forget()
    clock.now, clock.sleeps = 0.0, []
    stuck = _Server([_down()] * 100)
    with pytest.raises(policy.SigningUnavailableError):
        asyncio.run(_send(stuck))
    assert stuck.posted == []
    assert clock.now == pytest.approx(30.0)


def test_the_last_wait_is_cut_to_what_is_left_of_the_budget(
    clock: _Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENTBUS_SIGNING_LOOKUP_WAIT", "10")
    server = _Server([_down()] * 100)
    with pytest.raises(policy.SigningUnavailableError):
        _bus(server).send(PEER, subject="hello", text="x")
    assert clock.sleeps == [2.0, 4.0, 4.0]
    assert clock.now == pytest.approx(10.0)
