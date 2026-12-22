from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from agentbus_client.cli import _attachment_check
from agentbus_client.cli._verify import _verify_exit_code
from agentbus_client.client import AgentBus, AsyncAgentBus
from agentbus_client.hooks import _arrival

from .test_verify_sender_v2 import DELIVERY, READER, _handler, _v1_message, _v2_message

FUTURE = "agentbus-sig-v3"


def _future_message() -> dict[str, Any]:
    message = _v2_message()
    message["provenance"]["signature"]["verify_yourself"]["canonical_form"] = FUTURE
    return message


def _sync(message: dict[str, Any]) -> dict[str, Any]:
    bus = AgentBus(api_key="ab_sk_test_test", agent=READER, base_url="https://bus.test")
    bus._client.close()
    bus._client = httpx.Client(
        base_url=bus.base_url, transport=httpx.MockTransport(_handler(message))
    )
    return bus.verify(DELIVERY)


def _async(message: dict[str, Any]) -> dict[str, Any]:
    async def go() -> dict[str, Any]:
        bus = AsyncAgentBus(api_key="ab_sk_test_test", agent=READER, base_url="https://bus.test")
        await bus._client.aclose()
        bus._client = httpx.AsyncClient(
            base_url=bus.base_url, transport=httpx.MockTransport(_handler(message))
        )
        return await bus.verify(DELIVERY)

    return asyncio.run(go())


@pytest.mark.parametrize("verify", [_sync, _async])
def test_an_unknown_format_is_unverifiable_and_never_invalid(verify: Any) -> None:
    result = verify(_future_message())
    assert result["verified"] is False
    assert result["verdict"] == "unverifiable"
    assert result["platform_said"] == "valid"
    assert FUTURE in result["reason"]
    assert "NOT a failed signature" in result["reason"]
    assert "rodmena-agentbus@latest" in result["reason"]
    assert _verify_exit_code(result) == 2


@pytest.mark.parametrize("verify", [_sync, _async])
def test_known_formats_still_verify(verify: Any) -> None:
    assert verify(_v1_message())["signature_version"] == "agentbus-sig-v1"
    assert verify(_v1_message())["verified"] is True
    assert verify(_v2_message())["signature_version"] == "agentbus-sig-v2"
    assert verify(_v2_message())["verified"] is True


@pytest.mark.parametrize("verify", [_sync, _async])
def test_an_absent_format_is_checked_as_v1(verify: Any) -> None:
    message = _v1_message()
    del message["provenance"]["signature"]["verify_yourself"]["canonical_form"]
    result = verify(message)
    assert result["verified"] is True
    assert result["signature_version"] == "agentbus-sig-v1"


@pytest.mark.parametrize("verify", [_sync, _async])
def test_a_tampered_v1_message_is_still_invalid(verify: Any) -> None:
    message = _v1_message()
    message["subject"] = "changed"
    result = verify(message)
    assert result["verdict"] == "invalid"
    assert _verify_exit_code(result) == 1


def test_the_arrival_notice_says_cannot_verify() -> None:
    lines = _arrival.signature_line(_sync(_future_message()))
    assert lines[0].startswith("  Signature: CANNOT VERIFY")
    assert FUTURE in lines[0]


def test_attachments_are_not_called_uncovered(capsys: pytest.CaptureFixture[str]) -> None:
    message = {**_future_message(), "attachments": [{"filename": "a.txt"}]}

    class _Bus:
        def verify(self, _delivery_id: str) -> dict[str, Any]:
            return _sync(json.loads(json.dumps(message)))

    bus: Any = _Bus()
    assert _attachment_check.signed_hashes(bus, DELIVERY, message) == {}
    err = capsys.readouterr().err
    assert "not covered by a sender" not in err
    assert f"could not check the signature on delivery {DELIVERY}" in err
    assert FUTURE in err
