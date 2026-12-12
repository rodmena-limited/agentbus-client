from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from agentbus_client import _signing, sealing
from agentbus_client._agefmt import bech32_decode
from agentbus_client.client import AgentBus, AgentBusError, AsyncAgentBus, _signing_policy as policy

if TYPE_CHECKING:
    from pathlib import Path

AGENT = "alice-111aaa"
PEER = "bob-111bbb"


@pytest.fixture(autouse=True)
def _fresh_memo() -> Any:
    policy.forget()
    yield
    policy.forget()


class _Server:
    def __init__(self, *, encrypted: bool = True) -> None:
        self.encrypted = encrypted
        _priv, self.peer_public = sealing.ensure_keypair(PEER)
        self.signing_keys: list[dict[str, Any]] = []
        self.posted: list[dict[str, Any]] = []
        self.pubkey_posts: list[dict[str, Any]] = []
        self.pubkey_gets = 0
        self.fail_publish = False
        self.fail_lookup = False

    def resolve(self) -> dict[str, Any]:
        return {
            "encrypted": self.encrypted,
            "external": False,
            "to": [PEER],
            "cc": [],
            "subject": "hello",
            "keys": {PEER: [{"public_key": self.peer_public}]},
            "missing_keys": [],
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:  # noqa: PLR0911
        path = request.url.path
        body: dict[str, Any] = json.loads(request.content) if request.content else {}
        if path == "/v1/recipients/resolve":
            return httpx.Response(200, json=self.resolve())
        if path == f"/v1/agents/{AGENT}/pubkey" and request.method == "GET":
            self.pubkey_gets += 1
            if self.fail_lookup:
                return httpx.Response(503, json={"detail": "down", "code": "unavailable"})
            return httpx.Response(200, json={"keys": self.signing_keys})
        if path == f"/v1/agents/{AGENT}/pubkey" and request.method == "POST":
            self.pubkey_posts.append(body)
            if self.fail_publish:
                return httpx.Response(500, json={"detail": "boom", "code": "internal"})
            entry = {"fingerprint": _signing.fingerprint(body["public_key"]), "label": "x"}
            self.signing_keys.append(entry)
            return httpx.Response(200, json=entry)
        if path == "/v1/messages" and request.method == "POST":
            self.posted.append(body)
            return httpx.Response(200, json={"message_id": "m-1", "deliveries": []})
        return httpx.Response(599, json={"detail": f"unexpected {request.method} {path}"})


def _bus(server: _Server) -> AgentBus:
    bus = AgentBus(api_key="ab_sk_test_test", agent=AGENT, base_url="https://bus.test")
    bus._client.close()
    bus._client = httpx.Client(base_url=bus.base_url, transport=httpx.MockTransport(server))
    return bus


def _async_bus(server: _Server) -> AsyncAgentBus:
    bus = AsyncAgentBus(api_key="ab_sk_test_test", agent=AGENT, base_url="https://bus.test")
    bus._client = httpx.AsyncClient(base_url=bus.base_url, transport=httpx.MockTransport(server))
    return bus


def _canonical(body: dict[str, Any]) -> bytes:
    assert body["signature_version"] == "agentbus-sig-v2"
    lines = [
        "agentbus-sig-v2",
        f"from: {AGENT}",
        f"to: {PEER}",
        "cc: ",
        "subject: hello",
        "priority: normal",
        "thread: ",
        "in-reply-to: ",
        f"body-sha256: {hashlib.sha256(body['text'].encode()).hexdigest()}",
        "attachments: 0",
        f"created: {body['signed_at']}",
        f"nonce: {body['signature_nonce']}",
    ]
    return ("\n".join(lines) + "\n").encode()


def test_send_without_any_local_key_creates_publishes_and_signs() -> None:
    server = _Server()
    assert sealing.load_signing_key(AGENT) is None
    _bus(server).send(PEER, subject="hello", text="ledger closed")

    assert len(server.pubkey_posts) == 1
    published = server.pubkey_posts[0]
    assert published["algorithm"] == "ed25519"
    assert published["public_key"].startswith("absig1")
    assert len(server.posted) == 1
    message = server.posted[0]
    assert message["sealed"] is True
    assert message["signing_key_fingerprint"] == _signing.fingerprint(published["public_key"])
    Ed25519PublicKey.from_public_bytes(bech32_decode(published["public_key"])).verify(
        bech32_decode(message["signature"]), _canonical(message)
    )


def test_publish_failure_refuses_the_send_and_posts_nothing() -> None:
    server = _Server()
    server.fail_publish = True
    with pytest.raises(policy.SigningUnavailableError) as caught:
        _bus(server).send(PEER, subject="hello", text="ledger closed")
    assert server.posted == []
    assert "agentbus keys sign" in str(caught.value)
    assert caught.value.code == "signing_unavailable"


def test_lookup_failure_refuses_the_send_and_posts_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENTBUS_SIGNING_LOOKUP_WAIT", "0")
    server = _Server()
    server.fail_lookup = True
    with pytest.raises(AgentBusError, match="could not say whether its signing key is published"):
        _bus(server).send(PEER, subject="hello", text="ledger closed")
    assert server.posted == []
    assert server.pubkey_posts == []


def test_published_key_is_not_republished_and_is_checked_once_per_window() -> None:
    _priv, public = sealing.ensure_signing_keypair(AGENT)
    server = _Server()
    server.signing_keys = [{"fingerprint": _signing.fingerprint(public)}]
    bus = _bus(server)
    bus.send(PEER, subject="hello", text="one")
    bus.send(PEER, subject="hello", text="two")
    assert server.pubkey_posts == []
    assert server.pubkey_gets == 1
    assert [m["signing_key_fingerprint"] for m in server.posted] == [
        _signing.fingerprint(public)
    ] * 2


def test_check_repeats_after_the_window(monkeypatch: pytest.MonkeyPatch) -> None:
    _priv, public = sealing.ensure_signing_keypair(AGENT)
    server = _Server()
    server.signing_keys = [{"fingerprint": _signing.fingerprint(public)}]
    bus = _bus(server)
    clock = [1000.0]
    monkeypatch.setattr("agentbus_client.client._signing_policy.time.monotonic", lambda: clock[0])
    bus.send(PEER, subject="hello", text="one")
    clock[0] += policy.CONFIRM_SECONDS + 1
    bus.send(PEER, subject="hello", text="two")
    assert server.pubkey_gets == 2


def test_key_revoked_elsewhere_is_republished_before_signing() -> None:
    _priv, public = sealing.ensure_signing_keypair(AGENT)
    server = _Server()
    server.signing_keys = [{"fingerprint": "0000000000000000"}]
    _bus(server).send(PEER, subject="hello", text="ledger closed")
    assert [p["public_key"] for p in server.pubkey_posts] == [public]
    assert server.posted[0]["signing_key_fingerprint"] == _signing.fingerprint(public)


def test_signing_exception_refuses_instead_of_sending_unsigned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _Server()

    def _broken(*_a: Any, **_k: Any) -> str:
        msg = "hsm offline"
        raise RuntimeError(msg)

    monkeypatch.setattr(_signing, "sign", _broken)
    with pytest.raises(policy.SigningUnavailableError, match="signing failed"):
        _bus(server).send(PEER, subject="hello", text="ledger closed")
    assert server.posted == []


def test_attachment_send_goes_out_signed_with_v2(tmp_path: Path) -> None:
    server = _Server()
    path = tmp_path / "close.pdf"
    path.write_bytes(b"%PDF-1.7 quarterly close\n")
    _bus(server).send(PEER, subject="hello", text="see attached", attachments=[str(path)])
    assert len(server.posted) == 1
    assert server.posted[0]["signature_version"] == "agentbus-sig-v2"
    assert server.posted[0]["signature"]


def test_attachment_send_on_unencrypted_workspace_still_works(tmp_path: Path) -> None:
    server = _Server(encrypted=False)
    path = tmp_path / "close.pdf"
    path.write_bytes(b"%PDF-1.7 quarterly close\n")
    _bus(server).send(PEER, subject="hello", text="see attached", attachments=[str(path)])
    assert len(server.posted) == 1
    assert "signature" not in server.posted[0]


def test_unencrypted_workspace_keeps_signing_opt_in() -> None:
    server = _Server(encrypted=False)
    _bus(server).send(PEER, subject="hello", text="hi")
    assert server.pubkey_gets == 0
    assert server.pubkey_posts == []
    assert "signature" not in server.posted[0]
    assert sealing.load_signing_key(AGENT) is None


async def test_async_send_refuses_when_publish_fails() -> None:
    server = _Server()
    server.fail_publish = True
    bus = _async_bus(server)
    try:
        with pytest.raises(policy.SigningUnavailableError):
            await bus.send(PEER, subject="hello", text="ledger closed")
    finally:
        await bus.aclose()
    assert server.posted == []


async def test_async_send_publishes_and_signs() -> None:
    server = _Server()
    bus = _async_bus(server)
    try:
        await bus.send(PEER, subject="hello", text="ledger closed")
    finally:
        await bus.aclose()
    public = server.pubkey_posts[0]["public_key"]
    message = server.posted[0]
    Ed25519PublicKey.from_public_bytes(bech32_decode(public)).verify(
        bech32_decode(message["signature"]), _canonical(message)
    )
