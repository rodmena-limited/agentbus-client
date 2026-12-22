from __future__ import annotations

import asyncio
import copy
import hashlib
import json
from typing import Any

import httpx

from agentbus_client import _signing
from agentbus_client.client import AgentBus, AsyncAgentBus

SENDER = "grace-113aaa"
READER = "heidi-113bbb"
DELIVERY = "01DELIVERY0000000000000000"
NONCE = "0a0cd885d6e079acb4032dd902b0ac40"
SIGNED_AT = 1797061833
BODY = "sealed body bytes"
BODY_SHA = hashlib.sha256(BODY.encode()).hexdigest()
FILES = [
    {"index": 0, "sha256": hashlib.sha256(b"one").hexdigest(), "filename": "handback.pdf"},
    {"index": 1, "sha256": hashlib.sha256(b"two").hexdigest(), "filename": "expected.sha256"},
]

PRIVATE, PUBLIC = _signing.generate_keypair()
FINGERPRINT = _signing.fingerprint(PUBLIC)


def _v2_text() -> bytes:
    lines = [
        "agentbus-sig-v2",
        f"from: {SENDER}",
        f"to: {READER}",
        "cc: ",
        "subject: v2 probe send",
        "priority: normal",
        "thread: ",
        "in-reply-to: ",
        f"body-sha256: {BODY_SHA}",
        "attachments: 2",
        f"attachment: 0 {FILES[0]['sha256']} handback.pdf",
        f"attachment: 1 {FILES[1]['sha256']} expected.sha256",
        f"created: {SIGNED_AT}",
        f"nonce: {NONCE}",
    ]
    return ("\n".join(lines) + "\n").encode()


def _v2_message() -> dict[str, Any]:
    text = _v2_text()
    return {
        "subject": "v2 probe send",
        "priority": "normal",
        "text_body": BODY,
        "body_sha256": BODY_SHA,
        "sender_agent_name": SENDER,
        "provenance": {
            "signature": {
                "signed": True,
                "state": "valid",
                "key_fingerprint": FINGERPRINT,
                "signature": _signing.sign(PRIVATE, text),
                "verify_yourself": {
                    "canonical_form": "agentbus-sig-v2",
                    "signed_recipients": json.dumps({"to": [READER], "cc": []}),
                    "canonical_text": text.decode(),
                    "signed_at": SIGNED_AT,
                    "nonce": NONCE,
                    "signed_thread": "",
                    "signed_in_reply_to": "",
                    "attachments": list(reversed(FILES)),
                },
            }
        },
    }


def _v1_message() -> dict[str, Any]:
    text = _signing.canonical_bytes(
        sender=SENDER,
        to=[READER],
        cc=[],
        subject="plain",
        priority="normal",
        body_sha256=BODY_SHA,
    )
    return {
        "subject": "plain",
        "priority": "normal",
        "text_body": BODY,
        "body_sha256": BODY_SHA,
        "sender_agent_name": SENDER,
        "provenance": {
            "signature": {
                "signed": True,
                "state": "valid",
                "key_fingerprint": FINGERPRINT,
                "signature": _signing.sign(PRIVATE, text),
                "verify_yourself": {
                    "canonical_form": "agentbus-sig-v1",
                    "signed_recipients": {"to": [READER], "cc": []},
                },
            }
        },
    }


def _handler(message: dict[str, Any]) -> Any:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/v1/agents/{SENDER}/pubkey":
            return httpx.Response(
                200, json={"keys": [{"fingerprint": FINGERPRINT, "public_key": PUBLIC}]}
            )
        return httpx.Response(200, json=message)

    return handle


def _verify(message: dict[str, Any]) -> dict[str, Any]:
    bus = AgentBus(api_key="ab_sk_test_test", agent=READER, base_url="https://bus.test")
    bus._client.close()
    bus._client = httpx.Client(
        base_url=bus.base_url, transport=httpx.MockTransport(_handler(message))
    )
    bus.read = lambda delivery_id, agent=None, raw=False: message  # type: ignore[method-assign]
    return bus.verify(DELIVERY)


def test_a_v2_message_with_two_attachments_verifies() -> None:
    result = _verify(_v2_message())
    assert result["verified"] is True, result
    assert result["signature_version"] == "agentbus-sig-v2"
    assert [f["filename"] for f in result["signed_attachments"]] == [
        "handback.pdf",
        "expected.sha256",
    ]


def test_a_changed_attachment_hash_does_not_verify() -> None:
    message = _v2_message()
    block = message["provenance"]["signature"]["verify_yourself"]
    block["attachments"] = copy.deepcopy(FILES)
    block["attachments"][0]["sha256"] = hashlib.sha256(b"swapped").hexdigest()
    result = _verify(message)
    assert result["verified"] is False
    assert result["verdict"] == "invalid"


def test_a_changed_nonce_does_not_verify() -> None:
    message = _v2_message()
    message["provenance"]["signature"]["verify_yourself"]["nonce"] = "f" * 32
    assert _verify(message)["verdict"] == "invalid"


def test_missing_v2_fields_say_unverifiable_not_forged() -> None:
    message = _v2_message()
    del message["provenance"]["signature"]["verify_yourself"]["nonce"]
    result = _verify(message)
    assert result["verified"] is False
    assert result["verdict"] == "unverifiable"
    assert "NOT a failed signature" in result["reason"]


def test_a_v1_message_still_verifies() -> None:
    result = _verify(_v1_message())
    assert result["verified"] is True, result
    assert result["signature_version"] == "agentbus-sig-v1"


def test_the_async_client_verifies_v2_too() -> None:
    message = _v2_message()

    async def _run() -> dict[str, Any]:
        bus = AsyncAgentBus(api_key="ab_sk_test_test", agent=READER, base_url="https://bus.test")
        await bus._client.aclose()
        bus._client = httpx.AsyncClient(
            base_url=bus.base_url, transport=httpx.MockTransport(_handler(message))
        )

        async def _read(
            delivery_id: str, agent: str | None = None, *, raw: bool = False
        ) -> dict[str, Any]:
            return message

        bus.read = _read  # type: ignore[method-assign,assignment]
        result: dict[str, Any] = await bus.verify(DELIVERY)
        await bus._client.aclose()
        return result

    result = asyncio.run(_run())
    assert result["verified"] is True, result
    assert result["signature_version"] == "agentbus-sig-v2"
