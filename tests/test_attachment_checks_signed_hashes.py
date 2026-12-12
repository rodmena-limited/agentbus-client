from __future__ import annotations

import argparse
import hashlib
from typing import TYPE_CHECKING, Any

import httpx
import pytest

from agentbus_client import cli, sealing
from agentbus_client.client import AgentBus, AgentBusError, AsyncAgentBus

if TYPE_CHECKING:
    from pathlib import Path

BASE = "https://bus.sighash.test"
AGENT = "sighash-reader-1"
PLAIN = b"%PDF-1.7 handback\x00\xff" * 30
OTHER = b"expected sha256 list\n"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _v2_delivery(files: list[tuple[str, bytes]]) -> dict[str, Any]:
    return {
        "delivery_id": "01D",
        "attachments": [{"filename": n, "size": len(b)} for n, b in files],
        "provenance": {
            "signature": {
                "signed": True,
                "verify_yourself": {"canonical_form": "agentbus-sig-v2"},
            }
        },
    }


def _bus(stored: list[bytes], delivery: dict[str, Any]) -> AgentBus:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/v1/deliveries/01D/attachments/"):
            return httpx.Response(200, content=stored[int(path.rsplit("/", 1)[1])])
        return httpx.Response(200, json=delivery)

    bus = AgentBus(api_key="ab_sk_sighash", base_url=BASE, agent=AGENT)
    bus._client.close()
    bus._client = httpx.Client(transport=httpx.MockTransport(handler), base_url=BASE)
    return bus


def _verified(signed: list[tuple[str, bytes]]) -> dict[str, Any]:
    return {
        "verified": True,
        "verdict": "valid",
        "signature_version": "agentbus-sig-v2",
        "signed_attachments": [
            {"index": i, "sha256": _sha(b), "filename": n} for i, (n, b) in enumerate(signed)
        ],
    }


def _args(**over: Any) -> argparse.Namespace:
    base = {
        "delivery_id": "01D",
        "index": 0,
        "output": None,
        "force": False,
        "all": False,
        "agent": None,
        "json": False,
    }
    base.update(over)
    return argparse.Namespace(**base)


def _wire(
    monkeypatch: pytest.MonkeyPatch,
    stored: list[bytes],
    listed: list[tuple[str, bytes]],
    verdict: dict[str, Any],
) -> AgentBus:
    bus = _bus(stored, _v2_delivery(listed))
    monkeypatch.setattr(bus, "verify", lambda _d, **_k: verdict)
    monkeypatch.setattr(cli._common, "_bus", lambda _a: bus)
    return bus


def test_sdk_returns_the_bytes_when_the_stored_hash_matches() -> None:
    bus = _bus([PLAIN], _v2_delivery([("a.pdf", PLAIN)]))
    assert bus.attachment("01D", 0, expect_sha256=_sha(PLAIN)) == PLAIN


def test_sdk_refuses_bytes_that_differ_from_the_signed_hash() -> None:
    bus = _bus([PLAIN + b"x"], _v2_delivery([("a.pdf", PLAIN)]))
    with pytest.raises(AgentBusError) as caught:
        bus.attachment("01D", 0, expect_sha256=_sha(PLAIN))
    assert caught.value.code == "attachment_hash_mismatch"
    assert _sha(PLAIN + b"x") in str(caught.value)


def test_sdk_checks_the_sealed_bytes_before_it_decrypts() -> None:
    _private, public = sealing.ensure_keypair(AGENT)
    sealed = sealing.seal_for_bytes(PLAIN, [public])
    bus = _bus([sealed], _v2_delivery([("a.pdf", PLAIN)]))
    assert bus.attachment("01D", 0, expect_sha256=_sha(sealed)) == PLAIN
    with pytest.raises(AgentBusError, match="does not match"):
        bus.attachment("01D", 0, expect_sha256=_sha(PLAIN))


async def test_async_sdk_refuses_a_mismatch_and_accepts_a_match() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=PLAIN)

    bus = AsyncAgentBus(api_key="ab_sk_sighash", base_url=BASE, agent=AGENT)
    await bus._client.aclose()
    bus._client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url=BASE)
    try:
        assert await bus.attachment("01D", 0, expect_sha256=_sha(PLAIN)) == PLAIN
        with pytest.raises(AgentBusError) as caught:
            await bus.attachment("01D", 0, expect_sha256=_sha(OTHER))
        assert caught.value.code == "attachment_hash_mismatch"
    finally:
        await bus._client.aclose()


def test_cli_saves_a_file_whose_hash_matches_the_signature(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    files = [("a.pdf", PLAIN)]
    _wire(monkeypatch, [PLAIN], files, _verified(files))
    assert cli.cmd_attachment(_args()) == 0
    assert (tmp_path / "a.pdf").read_bytes() == PLAIN
    assert "matches the hash its sender signed" in capsys.readouterr().err


def test_cli_writes_nothing_when_the_stored_bytes_were_swapped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    files = [("a.pdf", PLAIN)]
    _wire(monkeypatch, [OTHER], files, _verified(files))
    with pytest.raises(AgentBusError, match="does not match the sha256 its sender signed"):
        cli.cmd_attachment(_args())
    assert not (tmp_path / "a.pdf").exists()


def test_cli_all_checks_every_file_and_stops_at_the_swapped_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    files = [("a.pdf", PLAIN), ("b.txt", OTHER)]
    _wire(monkeypatch, [PLAIN, PLAIN], files, _verified(files))
    with pytest.raises(AgentBusError, match="attachment 1"):
        cli.cmd_attachment(_args(all=True))
    assert not (tmp_path / "b.txt").exists()


def test_cli_all_saves_every_file_when_each_matches(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    files = [("a.pdf", PLAIN), ("b.txt", OTHER)]
    _wire(monkeypatch, [PLAIN, OTHER], files, _verified(files))
    assert cli.cmd_attachment(_args(all=True)) == 0
    assert (tmp_path / "a.pdf").read_bytes() == PLAIN
    assert (tmp_path / "b.txt").read_bytes() == OTHER


def test_cli_refuses_when_the_bus_lists_a_file_the_sender_did_not_sign(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    listed = [("a.pdf", PLAIN), ("extra.exe", OTHER)]
    _wire(monkeypatch, [PLAIN, OTHER], listed, _verified([("a.pdf", PLAIN)]))
    with pytest.raises(SystemExit, match="signed 1 file"):
        cli.cmd_attachment(_args(index=1))
    assert not list(tmp_path.iterdir())


def test_cli_refuses_a_renamed_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    _wire(monkeypatch, [PLAIN], [("run-me.sh", PLAIN)], _verified([("a.pdf", PLAIN)]))
    with pytest.raises(SystemExit, match=r"signed as 'a\.pdf'"):
        cli.cmd_attachment(_args())
    assert not list(tmp_path.iterdir())


def test_cli_refuses_when_the_signature_is_invalid(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    bad = {"verified": False, "verdict": "invalid", "reason": "signature does not verify"}
    _wire(monkeypatch, [PLAIN], [("a.pdf", PLAIN)], bad)
    with pytest.raises(SystemExit, match="does not verify"):
        cli.cmd_attachment(_args())
    assert not list(tmp_path.iterdir())


def test_cli_saves_with_a_warning_when_the_key_cannot_be_fetched(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    unknown = {"verified": False, "verdict": "unverifiable", "reason": "key not published"}
    _wire(monkeypatch, [OTHER], [("a.pdf", PLAIN)], unknown)
    assert cli.cmd_attachment(_args()) == 0
    assert (tmp_path / "a.pdf").read_bytes() == OTHER
    assert "could not check the signature" in capsys.readouterr().err


def test_cli_says_an_unsigned_attachment_is_unchecked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    delivery = _v2_delivery([("a.pdf", PLAIN)])
    delivery["provenance"] = {}
    bus = _bus([PLAIN], delivery)
    monkeypatch.setattr(cli._common, "_bus", lambda _a: bus)
    assert cli.cmd_attachment(_args()) == 0
    assert "not covered by a sender signature" in capsys.readouterr().err
