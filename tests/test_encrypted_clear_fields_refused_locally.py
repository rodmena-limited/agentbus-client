"""#105 (SPECS/0105): an encrypted workspace seals text and attachments only.

Server build ba1bf11 answers 422 when a sealed message also carries a payload,
html or headers. Client 0.9.109 sent the payload anyway and dropped html when
text was present. These tests run the real send() over httpx.MockTransport with
real age keys and count every request.
"""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from typing import TYPE_CHECKING, Any

import httpx
import pytest

from agentbus_client import cli, sealing
from agentbus_client.client import AgentBus, AgentBusError, AsyncAgentBus, ValidationError

if TYPE_CHECKING:
    from pathlib import Path

BASE = "https://bus.clear-fields.test"
PAYLOAD_REASON = "a structured payload would be stored and delivered in the clear"


class _Server:
    def __init__(self, resolve: dict[str, Any] | None, resolve_status: int = 200) -> None:
        self.resolve = resolve
        self.resolve_status = resolve_status
        self.requests: list[httpx.Request] = []

    def posts(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.requests if r.url.path == "/v1/messages"]

    def resolves(self) -> int:
        return sum(1 for r in self.requests if r.url.path == "/v1/recipients/resolve")

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/v1/recipients/resolve":
            if self.resolve_status != 200:
                return httpx.Response(
                    self.resolve_status,
                    json={"code": "permission_denied", "detail": "no", "status": 403},
                )
            return httpx.Response(200, json=self.resolve)
        return httpx.Response(200, json={"id": "m-1", "recipients": ["bob-2"]})


@pytest.fixture
def peer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    monkeypatch.setattr(sealing, "config_dir", lambda: tmp_path)
    return sealing.generate_keypair()


def _encrypted(public: str, *, external: list[str] | None = None) -> dict[str, Any]:
    return {
        "encrypted": True,
        "keys": {"bob-2": [{"public_key": public, "fingerprint": "f"}]},
        "missing_keys": [],
        "external": external or [],
    }


def _sync(server: _Server) -> AgentBus:
    bus = AgentBus(api_key="ab_sk_clear", base_url=BASE, agent="alice-1")
    bus._client.close()
    bus._client = httpx.Client(transport=httpx.MockTransport(server.handler), base_url=BASE)
    return bus


def test_payload_is_refused_before_any_post(peer: tuple[str, str]) -> None:
    server = _Server(_encrypted(peer[1]))
    with pytest.raises(ValidationError) as info:
        _sync(server).send(["bob-2"], "s", "hello", payload={"k": 1})
    assert server.posts() == []
    assert server.resolves() == 1
    assert info.value.code == "validation_error"
    assert info.value.body["field"] == "payload"
    assert PAYLOAD_REASON in info.value.detail
    assert isinstance(info.value, AgentBusError)


def test_html_beside_text_is_refused_instead_of_dropped(peer: tuple[str, str]) -> None:
    server = _Server(_encrypted(peer[1]))
    with pytest.raises(ValidationError) as info:
        _sync(server).send(["bob-2"], "s", "hello", html="<b>kept</b>")
    assert server.posts() == []
    assert info.value.body["field"] == "html"
    assert "in the clear or dropped" in info.value.detail


def test_both_fields_are_named_and_payload_leads(peer: tuple[str, str]) -> None:
    server = _Server(_encrypted(peer[1]))
    with pytest.raises(ValidationError) as info:
        _sync(server).send(["bob-2"], "s", "hello", html="<i>x</i>", payload=[1])
    assert server.posts() == []
    assert info.value.body["field"] == "payload"
    assert [e["field"] for e in info.value.body["errors"]] == ["payload", "html"]


@pytest.mark.parametrize("value", [0, False, "", [], {}])
def test_a_falsy_but_present_payload_is_still_refused(peer: tuple[str, str], value: object) -> None:
    server = _Server(_encrypted(peer[1]))
    with pytest.raises(ValidationError):
        _sync(server).send(["bob-2"], "s", "hello", payload=value)
    assert server.posts() == []


def test_plain_text_still_posts_sealed(peer: tuple[str, str]) -> None:
    server = _Server(_encrypted(peer[1]))
    _sync(server).send(["bob-2"], "s", "the secret")
    posts = server.posts()
    assert len(posts) == 1
    assert posts[0]["sealed"] is True
    assert posts[0]["payload"] is None
    assert "the secret" not in posts[0]["text"]
    assert sealing.unseal_body(posts[0]["text"], peer[0]) == "the secret"


def test_html_alone_is_sealed_as_the_body(peer: tuple[str, str]) -> None:
    server = _Server(_encrypted(peer[1]))
    _sync(server).send(["bob-2"], "s", None, html="<b>only html</b>")
    posts = server.posts()
    assert len(posts) == 1
    assert posts[0]["html"] is None
    assert posts[0]["sealed"] is True
    assert sealing.unseal_body(posts[0]["text"], peer[0]) == "<b>only html</b>"


def test_unencrypted_workspace_sends_payload_and_html_unchanged(peer: tuple[str, str]) -> None:
    server = _Server({"encrypted": False, "keys": {}, "missing_keys": [], "external": []})
    _sync(server).send(["bob-2"], "s", "hello", html="<b>h</b>", payload={"k": 1})
    posts = server.posts()
    assert len(posts) == 1
    assert posts[0]["payload"] == {"k": 1}
    assert posts[0]["html"] == "<b>h</b>"
    assert posts[0]["text"] == "hello"
    assert not posts[0].get("sealed")


def test_external_recipient_is_left_to_the_server(peer: tuple[str, str]) -> None:
    server = _Server(_encrypted(peer[1], external=["x@example.com"]))
    _sync(server).send(["x@example.com"], "s", "hello", payload={"k": 1})
    posts = server.posts()
    assert len(posts) == 1
    assert posts[0]["payload"] == {"k": 1}


def test_refused_resolve_falls_through_to_the_server(peer: tuple[str, str]) -> None:
    server = _Server(None, resolve_status=403)
    _sync(server).send(["bob-2"], "s", "hello", payload={"k": 1})
    posts = server.posts()
    assert len(posts) == 1
    assert posts[0]["payload"] == {"k": 1}


async def test_the_async_client_refuses_the_same_fields(peer: tuple[str, str]) -> None:
    server = _Server(_encrypted(peer[1]))
    bus = AsyncAgentBus(api_key="ab_sk_clear", base_url=BASE, agent="alice-1")
    await bus._client.aclose()
    bus._client = httpx.AsyncClient(transport=httpx.MockTransport(server.handler), base_url=BASE)
    try:
        with pytest.raises(ValidationError) as first:
            await bus.send(["bob-2"], "s", "hello", payload={"k": 1})
        with pytest.raises(ValidationError) as second:
            await bus.send(["bob-2"], "s", "hello", html="<b>x</b>")
        assert server.posts() == []
        assert first.value.body["field"] == "payload"
        assert second.value.body["field"] == "html"
        await bus.send(["bob-2"], "s", "fine")
        assert len(server.posts()) == 1
        assert server.posts()[0]["sealed"] is True
    finally:
        await bus._client.aclose()


def test_batch_line_with_payload_fails_that_line_only(
    peer: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server = _Server(_encrypted(peer[1]))
    bus = _sync(server)
    monkeypatch.setattr(cli._common, "_bus", lambda _a: bus)
    lines = [
        json.dumps({"to": ["bob-2"], "subject": "a", "text": "x", "payload": {"k": 1}}),
        json.dumps({"to": ["bob-2"], "subject": "b", "text": "y"}),
    ]
    monkeypatch.setattr("sys.stdin", io.StringIO("\n".join(lines) + "\n"))

    class _Args:
        stop_on_error = False
        agent = None

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = cli.cmd_send_batch(_Args())  # type: ignore[arg-type]
    out = [json.loads(line) for line in buf.getvalue().splitlines()]
    assert rc == 1
    assert out[0]["ok"] is False
    assert out[0]["error"]["type"] == "ValidationError"
    assert PAYLOAD_REASON in out[0]["error"]["message"]
    assert out[1]["ok"] is True
    assert len(server.posts()) == 1
    assert server.posts()[0]["subject"] == "b"
