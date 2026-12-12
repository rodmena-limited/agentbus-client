from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
import time
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from agentbus_client import _signing, sealing
from agentbus_client._agefmt import bech32_decode
from agentbus_client.client import AgentBus, AgentBusError, AsyncAgentBus, _signing_policy as policy

if TYPE_CHECKING:
    from pathlib import Path

AGENT = "erin-113aaa"
PEER = "frank-113bbb"
ORIGINAL = "msg-original-1"


@pytest.fixture(autouse=True)
def _fresh_memo() -> Any:
    policy.forget()
    yield
    policy.forget()


class _Server:
    def __init__(self, *, encrypted: bool = True) -> None:
        self.encrypted = encrypted
        _priv, self.peer_public = sealing.ensure_keypair(PEER)
        self.keys: list[dict[str, Any]] = []
        self.posted: list[tuple[str, dict[str, Any]]] = []

    def _resolved(self, subject: str) -> dict[str, Any]:
        return {
            "encrypted": self.encrypted,
            "external": False,
            "to": [PEER],
            "cc": [],
            "subject": subject,
            "keys": {PEER: [{"public_key": self.peer_public}]},
            "missing_keys": [],
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body: dict[str, Any] = json.loads(request.content) if request.content else {}
        if path == "/v1/recipients/resolve":
            return httpx.Response(200, json=self._resolved(body.get("subject") or ""))
        if path == "/v1/recipients/resolve-reply":
            return httpx.Response(200, json=self._resolved("Re: hand-back"))
        if path == f"/v1/agents/{AGENT}/pubkey" and request.method == "GET":
            return httpx.Response(200, json={"keys": self.keys})
        if path == f"/v1/agents/{AGENT}/pubkey" and request.method == "POST":
            entry = {"fingerprint": _signing.fingerprint(body["public_key"])}
            self.keys.append(entry)
            return httpx.Response(200, json=entry)
        if path in {"/v1/messages", f"/v1/messages/{ORIGINAL}/reply"}:
            self.posted.append((path, body))
            return httpx.Response(200, json={"message_id": "m-1", "deliveries": []})
        return httpx.Response(599, json={"detail": f"unexpected {request.method} {path}"})


def _bus(server: _Server) -> AgentBus:
    bus = AgentBus(api_key="ab_sk_test_test", agent=AGENT, base_url="https://bus.test")
    bus._client.close()
    bus._client = httpx.Client(base_url=bus.base_url, transport=httpx.MockTransport(server))
    return bus


def _files(tmp_path: Path) -> list[str]:
    first = tmp_path / "bid.pdf"
    first.write_bytes(b"%PDF-1.7 bid hand-back\n" * 40)
    second = tmp_path / "expected.sha256"
    second.write_bytes(b"0" * 64 + b"  bid.pdf\n")
    return [str(first), str(second)]


def _independent_canonical(body: dict[str, Any], *, in_reply_to: str, subject: str) -> bytes:
    lines = [
        "agentbus-sig-v2",
        f"from: {AGENT}",
        f"to: {PEER}",
        "cc: ",
        f"subject: {subject}",
        "priority: normal",
        f"thread: {body.get('thread_id') or ''}",
        f"in-reply-to: {in_reply_to}",
        f"body-sha256: {hashlib.sha256(body['text'].encode()).hexdigest()}",
        f"attachments: {len(body.get('attachments') or [])}",
    ]
    for index, item in enumerate(body.get("attachments") or []):
        digest = hashlib.sha256(base64.b64decode(item["content_base64"])).hexdigest()
        lines.append(f"attachment: {index} {digest} {item['filename']}")
    lines.append(f"created: {body['signed_at']}")
    lines.append(f"nonce: {body['signature_nonce']}")
    return ("\n".join(lines) + "\n").encode()


def _verify_independently(body: dict[str, Any], canonical: bytes) -> None:
    public = sealing.load_signing_key(AGENT)
    assert public is not None
    raw_key = bech32_decode(_signing.public_from_private(public).lower())
    raw_sig = bech32_decode(body["signature"].lower())
    Ed25519PublicKey.from_public_bytes(raw_key).verify(raw_sig, canonical)


def _assert_v2_fields(body: dict[str, Any]) -> None:
    assert body["signature_version"] == "agentbus-sig-v2"
    assert isinstance(body["signed_at"], int)
    assert abs(body["signed_at"] - time.time()) < 60
    assert re.fullmatch(r"[0-9a-f]{32}", body["signature_nonce"])


def test_a_send_with_two_attachments_verifies_against_the_server_canonical_form(
    tmp_path: Path,
) -> None:
    server = _Server()
    _bus(server).send(
        PEER, subject="hand-back", text="files attached", attachments=_files(tmp_path)
    )
    path, body = server.posted[0]
    assert path == "/v1/messages"
    _assert_v2_fields(body)
    assert body["sealed"] is True
    assert [a["filename"] for a in body["attachments"]] == ["bid.pdf", "expected.sha256"]
    canonical = _independent_canonical(body, in_reply_to="", subject="hand-back")
    _verify_independently(body, canonical)


def test_the_signature_covers_the_sealed_bytes_not_the_plaintext(tmp_path: Path) -> None:
    server = _Server()
    files = _files(tmp_path)
    _bus(server).send(PEER, subject="hand-back", text="files attached", attachments=files)
    _path, body = server.posted[0]
    sent = base64.b64decode(body["attachments"][0]["content_base64"])
    with open(files[0], "rb") as fh:  # noqa: PTH123
        plain = fh.read()
    assert sent != plain
    swapped = dict(body)
    swapped["attachments"] = [
        {**body["attachments"][0], "content_base64": base64.b64encode(plain).decode()},
        body["attachments"][1],
    ]
    with pytest.raises(Exception):  # noqa: B017, PT011
        _verify_independently(
            body, _independent_canonical(swapped, in_reply_to="", subject="hand-back")
        )


def test_a_reply_with_attachments_signs_the_path_id_and_an_empty_thread(tmp_path: Path) -> None:
    server = _Server()
    _bus(server).reply(ORIGINAL, "returned with files", attachments=_files(tmp_path))
    path, body = server.posted[0]
    assert path == f"/v1/messages/{ORIGINAL}/reply"
    _assert_v2_fields(body)
    canonical = _independent_canonical(body, in_reply_to=ORIGINAL, subject="Re: hand-back")
    assert b"\nthread: \n" in canonical
    _verify_independently(body, canonical)


def test_a_tampered_attachment_does_not_verify(tmp_path: Path) -> None:
    server = _Server()
    _bus(server).send(
        PEER, subject="hand-back", text="files attached", attachments=_files(tmp_path)
    )
    _path, body = server.posted[0]
    tampered = dict(body)
    tampered["attachments"] = [
        {**body["attachments"][0], "content_base64": base64.b64encode(b"other bytes").decode()},
        body["attachments"][1],
    ]
    with pytest.raises(Exception):  # noqa: B017, PT011
        _verify_independently(
            body, _independent_canonical(tampered, in_reply_to="", subject="hand-back")
        )


def test_every_send_gets_a_fresh_nonce(tmp_path: Path) -> None:
    server = _Server()
    bus = _bus(server)
    files = _files(tmp_path)
    bus.send(PEER, subject="hand-back", text="one", attachments=files)
    bus.send(PEER, subject="hand-back", text="two", attachments=files)
    nonces = {body["signature_nonce"] for _p, body in server.posted}
    assert len(nonces) == 2


def test_a_text_only_send_signs_with_v2() -> None:
    server = _Server()
    _bus(server).send(PEER, subject="hello", text="no files")
    _path, body = server.posted[0]
    _assert_v2_fields(body)
    canonical = _independent_canonical(body, in_reply_to="", subject="hello")
    assert b"\nattachments: 0\ncreated: " in canonical
    _verify_independently(body, canonical)


def test_a_text_only_reply_signs_with_v2() -> None:
    server = _Server()
    _bus(server).reply(ORIGINAL, "plain reply")
    _path, body = server.posted[0]
    _assert_v2_fields(body)
    _verify_independently(
        body, _independent_canonical(body, in_reply_to=ORIGINAL, subject="Re: hand-back")
    )


def test_a_fire_and_forget_send_stays_on_v1() -> None:
    server = _Server()
    _bus(server).send(PEER, subject="beat", text="tick", guarantee="fire_and_forget")
    _path, body = server.posted[0]
    assert body["signature"]
    assert "signature_version" not in body
    assert "signature_nonce" not in body


def test_fire_and_forget_with_attachments_is_refused_on_an_encrypted_workspace(
    tmp_path: Path,
) -> None:
    server = _Server()
    with pytest.raises(AgentBusError) as caught:
        _bus(server).send(
            PEER,
            subject="hand-back",
            text="x",
            attachments=_files(tmp_path),
            guarantee="fire_and_forget",
        )
    assert caught.value.code == "signed_attachments_unsupported"
    assert server.posted == []


def test_a_filename_with_a_line_break_is_refused_before_anything_is_sent(tmp_path: Path) -> None:
    server = _Server()
    bad = tmp_path / "bid\nforged.pdf"
    bad.write_bytes(b"%PDF")
    with pytest.raises(AgentBusError) as caught:
        _bus(server).send(PEER, subject="hand-back", text="x", attachments=[str(bad)])
    assert "line break" in str(caught.value)
    assert server.posted == []


def test_an_unencrypted_workspace_signs_attachments_with_v2_too(tmp_path: Path) -> None:
    sealing.ensure_signing_keypair(AGENT)
    server = _Server(encrypted=False)
    _bus(server).send(PEER, subject="hand-back", text="plain", attachments=_files(tmp_path))
    _path, body = server.posted[0]
    _assert_v2_fields(body)
    assert "sealed" not in body or not body["sealed"]
    _verify_independently(body, _independent_canonical(body, in_reply_to="", subject="hand-back"))


def test_the_async_client_signs_attachments_with_v2(tmp_path: Path) -> None:
    server = _Server()
    files = _files(tmp_path)

    async def _run() -> None:
        bus = AsyncAgentBus(api_key="ab_sk_test_test", agent=AGENT, base_url="https://bus.test")
        await bus._client.aclose()
        bus._client = httpx.AsyncClient(
            base_url=bus.base_url, transport=httpx.MockTransport(server)
        )
        await bus.send(PEER, subject="hand-back", text="files attached", attachments=files)
        await bus._client.aclose()

    asyncio.run(_run())
    _path, body = server.posted[0]
    _assert_v2_fields(body)
    _verify_independently(body, _independent_canonical(body, in_reply_to="", subject="hand-back"))
