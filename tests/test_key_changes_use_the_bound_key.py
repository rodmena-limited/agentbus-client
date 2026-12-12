from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any

import httpx
import pytest

from agentbus_client import _signing, sealing
from agentbus_client.cli import _keys
from agentbus_client.client import AgentBus, AgentBusError, AsyncAgentBus, _signing_policy as policy
from agentbus_client.client._key_change import NEEDS_BOUND_KEY
from agentbus_client.onboarding._identity import _keys_dir

AGENT = "carol-116aaa"
PEER = "dave-116bbb"
OPERATOR = "ab_sk_operator_unbound"
BOUND = "ab_sk_carol_bound"


@pytest.fixture(autouse=True)
def _fresh_memo() -> Any:
    policy.forget()
    yield
    policy.forget()


def _write_bound_key(value: str = BOUND) -> None:
    keys = _keys_dir()
    keys.mkdir(parents=True, exist_ok=True)
    (keys / sealing.bound_env_filename(AGENT)).write_text(f"export AGENTBUS_API_KEY={value}\n")


def _fingerprint(public: str) -> str:
    if public.startswith("age1"):
        return sealing.fingerprint(public)
    return _signing.fingerprint(public)


def _refusal() -> httpx.Response:
    return httpx.Response(
        403, json={"detail": "key changes need a bound key", "code": "permission_denied"}
    )


class _Server:
    def __init__(self) -> None:
        _priv, self.peer_public = sealing.ensure_keypair(PEER)
        self.changes: list[tuple[str, str, str]] = []
        self.reads: list[str] = []
        self.keys: list[dict[str, Any]] = []
        self.posted: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:  # noqa: PLR0911
        path = request.url.path
        bearer = request.headers.get("authorization", "").removeprefix("Bearer ")
        if path == "/v1/recipients/resolve":
            return httpx.Response(
                200,
                json={
                    "encrypted": True,
                    "external": False,
                    "to": [PEER],
                    "cc": [],
                    "subject": "s",
                    "keys": {PEER: [{"public_key": self.peer_public}]},
                    "missing_keys": [],
                },
            )
        if path.startswith(f"/v1/agents/{AGENT}/pubkey") and request.method == "GET":
            self.reads.append(bearer)
            return httpx.Response(200, json={"keys": self.keys})
        if path.startswith(f"/v1/agents/{AGENT}/pubkey"):
            self.changes.append((request.method, path, bearer))
            if bearer != BOUND:
                return _refusal()
            if request.method == "DELETE":
                return httpx.Response(200, json={"revoked": True})
            body = json.loads(request.content)
            entry = {"fingerprint": _fingerprint(body["public_key"])}
            self.keys.append(entry)
            return httpx.Response(200, json=entry)
        if path == "/v1/messages" and request.method == "POST":
            self.posted.append(json.loads(request.content))
            return httpx.Response(200, json={"message_id": "m-1", "deliveries": []})
        return httpx.Response(599, json={"detail": f"unexpected {request.method} {path}"})


def _bus(server: _Server, key: str = OPERATOR) -> AgentBus:
    bus = AgentBus(api_key=key, agent=AGENT, base_url="https://bus.test")
    bus._client.close()
    bus._client = httpx.Client(base_url=bus.base_url, transport=httpx.MockTransport(server))
    return bus


def _sign_args() -> argparse.Namespace:
    return argparse.Namespace(label=None, json=True)


def test_keys_sign_publishes_with_the_bound_key_when_the_cli_holds_another(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _write_bound_key()
    server = _Server()
    assert _keys._keys_sign(_bus(server), _sign_args(), AGENT, None) == 0
    assert [(m, b) for m, _p, b in server.changes] == [("POST", BOUND)]
    assert json.loads(capsys.readouterr().out)["algorithm"] == "ed25519"


def test_keys_sign_without_a_bound_key_says_what_the_bus_needs() -> None:
    server = _Server()
    with pytest.raises(AgentBusError) as caught:
        _keys._keys_sign(_bus(server), _sign_args(), AGENT, None)
    assert caught.value.code == NEEDS_BOUND_KEY
    assert caught.value.status == 403
    assert f"keys/{AGENT}.env" in str(caught.value)
    assert "agentbus setup" in str(caught.value)
    assert [b for _m, _p, b in server.changes] == [OPERATOR]


def test_a_client_already_holding_the_bound_key_sends_it_unchanged() -> None:
    _write_bound_key()
    server = _Server()
    assert _keys._keys_sign(_bus(server, key=BOUND), _sign_args(), AGENT, None) == 0
    assert [b for _m, _p, b in server.changes] == [BOUND]


def test_a_refusal_of_the_bound_key_itself_is_not_rewritten() -> None:
    _write_bound_key("ab_sk_carol_stale")
    server = _Server()
    with pytest.raises(AgentBusError) as caught:
        _keys._keys_sign(_bus(server), _sign_args(), AGENT, None)
    assert caught.value.code == "permission_denied"
    assert [b for _m, _p, b in server.changes] == ["ab_sk_carol_stale"]


def test_keys_rotate_publishes_with_the_bound_key() -> None:
    _write_bound_key()
    server = _Server()
    args = argparse.Namespace(label=None, json=True, yes=True)
    assert _keys._keys_rotate(_bus(server), args, AGENT, None) == 0
    assert [(m, b) for m, _p, b in server.changes] == [("POST", BOUND)]


def test_keys_revoke_uses_the_bound_key() -> None:
    _write_bound_key()
    server = _Server()
    server.keys.append({"fingerprint": "f00dfeedf00dfeed", "algorithm": "ed25519"})
    args = argparse.Namespace(yes=True, fingerprint="f00dfeedf00dfeed", reason=None, json=True)
    assert _keys._keys_revoke(_bus(server), args, AGENT, None) == 0
    assert server.changes == [("DELETE", f"/v1/agents/{AGENT}/pubkey/f00dfeedf00dfeed", BOUND)]


def test_the_send_path_publishes_with_the_bound_key_and_reads_with_its_own() -> None:
    _write_bound_key()
    server = _Server()
    _bus(server).send(to=PEER, subject="s", text="hello")
    assert [(m, b) for m, _p, b in server.changes] == [("POST", BOUND)]
    assert set(server.reads) == {OPERATOR}
    assert server.posted[0]["signature"]


def test_the_send_path_without_a_bound_key_refuses_and_names_the_fix() -> None:
    server = _Server()
    with pytest.raises(AgentBusError) as caught:
        _bus(server).send(to=PEER, subject="s", text="hello")
    assert caught.value.code == "signing_unavailable"
    assert "agentbus setup" in str(caught.value)
    assert server.posted == []


def test_the_async_send_path_publishes_with_the_bound_key() -> None:
    _write_bound_key()
    server = _Server()

    async def _run() -> None:
        bus = AsyncAgentBus(api_key=OPERATOR, agent=AGENT, base_url="https://bus.test")
        await bus._client.aclose()
        bus._client = httpx.AsyncClient(
            base_url=bus.base_url, transport=httpx.MockTransport(server)
        )
        await bus.send(to=PEER, subject="s", text="hello")
        await bus._client.aclose()

    asyncio.run(_run())
    assert [(m, b) for m, _p, b in server.changes] == [("POST", BOUND)]
    assert server.posted[0]["signature"]
