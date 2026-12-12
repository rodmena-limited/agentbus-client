from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from agentbus_client import _signing, sealing
from agentbus_client._agefmt import bech32_decode
from agentbus_client.client import AgentBus, AsyncAgentBus, _signing_policy as policy

AGENT = "ivy-113ccc"
PEER = "jon-113ddd"
DRAFT = "dr-1"


@pytest.fixture(autouse=True)
def _fresh_memo() -> Any:
    policy.forget()
    yield
    policy.forget()


class _Server:
    def __init__(self, *, encrypted: bool = True, draft: dict[str, Any] | None = None) -> None:
        self.encrypted = encrypted
        _priv, self.peer_public = sealing.ensure_keypair(PEER)
        self.keys: list[dict[str, Any]] = []
        self.posted: list[tuple[str, dict[str, Any]]] = []
        self.draft = draft or {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body: dict[str, Any] = json.loads(request.content) if request.content else {}
        if path == "/v1/recipients/resolve":
            return httpx.Response(
                200,
                json={
                    "encrypted": self.encrypted,
                    "external": False,
                    "to": list(body.get("to") or []),
                    "cc": [],
                    "subject": body.get("subject") or "",
                    "keys": {PEER: [{"public_key": self.peer_public}]},
                    "missing_keys": [],
                },
            )
        if path == f"/v1/agents/{AGENT}/pubkey" and request.method == "GET":
            return httpx.Response(200, json={"keys": self.keys})
        if path == f"/v1/agents/{AGENT}/pubkey" and request.method == "POST":
            entry = {"fingerprint": _signing.fingerprint(body["public_key"])}
            self.keys.append(entry)
            return httpx.Response(200, json=entry)
        if path == f"/v1/drafts/{DRAFT}" and request.method == "GET":
            return httpx.Response(200, json=self.draft)
        if request.method == "POST" and path in {
            "/v1/messages",
            "/v1/reminders",
            f"/v1/drafts/{DRAFT}/send",
        }:
            self.posted.append((path, body))
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(599, json={"detail": f"unexpected {request.method} {path}"})


def _bus(server: _Server) -> AgentBus:
    bus = AgentBus(api_key="ab_sk_test_test", agent=AGENT, base_url="https://bus.test")
    bus._client.close()
    bus._client = httpx.Client(base_url=bus.base_url, transport=httpx.MockTransport(server))
    return bus


def _canonical(
    body: dict[str, Any], *, to: str, subject: str, thread: str = "", priority: str = "normal"
) -> bytes:
    lines = [
        "agentbus-sig-v2",
        f"from: {AGENT}",
        f"to: {to}",
        "cc: ",
        f"subject: {subject}",
        f"priority: {priority}",
        f"thread: {thread}",
        "in-reply-to: ",
        f"body-sha256: {hashlib.sha256(body['text'].encode()).hexdigest()}",
        "attachments: 0",
        f"created: {body['signed_at']}",
        f"nonce: {body['signature_nonce']}",
    ]
    return ("\n".join(lines) + "\n").encode()


def _verify(body: dict[str, Any], canonical: bytes) -> None:
    assert body["signature_version"] == "agentbus-sig-v2"
    private = sealing.load_signing_key(AGENT)
    assert private is not None
    public = bech32_decode(_signing.public_from_private(private).lower())
    Ed25519PublicKey.from_public_bytes(public).verify(
        bech32_decode(body["signature"].lower()), canonical
    )


def test_a_targeted_reminder_is_signed_over_the_sealed_text() -> None:
    server = _Server()
    _bus(server).remind("check the bid", target=PEER, subject="bid due", delay=60)
    path, body = server.posted[0]
    assert path == "/v1/reminders"
    assert body["sealed"] is True
    assert body["text"] != "check the bid"
    _verify(body, _canonical(body, to=PEER, subject="bid due"))


def test_a_reminder_without_a_subject_signs_the_reminder_placeholder() -> None:
    server = _Server()
    _bus(server).remind("ping", target=PEER, delay=60)
    _path, body = server.posted[0]
    assert body["subject"] == ""
    _verify(body, _canonical(body, to=PEER, subject="(reminder)"))


def test_a_self_reminder_carries_no_signature() -> None:
    server = _Server()
    _bus(server).remind("note to self", delay=60)
    _path, body = server.posted[0]
    assert "signature" not in body
    assert "signature_version" not in body


def test_a_draft_send_signs_the_drafts_thread_recipients_and_subject() -> None:
    draft = {
        "recipients": [PEER],
        "subject": "hand-back",
        "text_body": "draft",
        "thread_id": "th-9",
    }
    server = _Server(draft=draft)
    _bus(server).send_draft(DRAFT)
    path, body = server.posted[0]
    assert path == f"/v1/drafts/{DRAFT}/send"
    assert set(body) == {
        "text",
        "sealed",
        "signature",
        "signing_key_fingerprint",
        "signature_version",
        "signed_at",
        "signature_nonce",
    }
    _verify(body, _canonical(body, to=PEER, subject="hand-back", thread="th-9"))


def test_a_draft_without_a_thread_signs_an_empty_thread() -> None:
    draft = {"recipients": [PEER], "subject": "hand-back", "text_body": "draft"}
    server = _Server(draft=draft)
    _bus(server).send_draft(DRAFT)
    _path, body = server.posted[0]
    _verify(body, _canonical(body, to=PEER, subject="hand-back"))


def test_a_fire_and_forget_send_signs_with_v2() -> None:
    server = _Server()
    _bus(server).send(PEER, subject="beat", text="tick", guarantee="fire_and_forget")
    _path, body = server.posted[0]
    assert body["guarantee"] == "fire_and_forget"
    _verify(body, _canonical(body, to=PEER, subject="beat"))


def test_the_async_client_signs_reminders_and_drafts_the_same_way() -> None:
    draft = {"recipients": [PEER], "subject": "hand-back", "text_body": "draft", "thread_id": "t"}
    server = _Server(draft=draft)

    async def _run() -> None:
        bus = AsyncAgentBus(api_key="ab_sk_test_test", agent=AGENT, base_url="https://bus.test")
        await bus._client.aclose()
        bus._client = httpx.AsyncClient(
            base_url=bus.base_url, transport=httpx.MockTransport(server)
        )
        try:
            await bus.remind("ping", target=PEER, delay=60)
            await bus.send_draft(DRAFT)
        finally:
            await bus._client.aclose()

    asyncio.run(_run())
    (_p1, reminder), (_p2, sent) = server.posted
    _verify(reminder, _canonical(reminder, to=PEER, subject="(reminder)"))
    _verify(sent, _canonical(sent, to=PEER, subject="hand-back", thread="t"))
