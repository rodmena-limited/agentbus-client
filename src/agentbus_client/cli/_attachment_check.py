from __future__ import annotations

import sys
from typing import TYPE_CHECKING, Any

from agentbus_client.client._verify_canonical import V1, signature_version

if TYPE_CHECKING:
    from agentbus_client.client import AgentBus


def _may_cover_files(delivery: dict[str, Any]) -> bool:
    block = (delivery.get("provenance") or {}).get("signature") or {}
    return bool(block.get("signed")) and signature_version(block) != V1


def _refuse(delivery_id: str, why: str) -> SystemExit:
    return SystemExit(
        f"refusing to save the attachments on delivery {delivery_id}: {why}. "
        f"Run `agentbus verify-sender {delivery_id}` for detail."
    )


def _match_listing(
    delivery_id: str, attachments: list[dict[str, Any]], signed: list[dict[str, Any]]
) -> dict[int, str]:
    if len(signed) != len(attachments):
        why = f"the sender signed {len(signed)} file(s) and the bus lists {len(attachments)}"
        raise _refuse(delivery_id, why)
    expected: dict[int, str] = {}
    for i, (item, mark) in enumerate(zip(attachments, signed, strict=True)):
        if int(mark.get("index") or 0) != i or (item.get("filename") or "") != (
            mark.get("filename") or ""
        ):
            listed, signed_as = item.get("filename"), mark.get("filename")
            why = f"attachment {i} is listed as {listed!r} and was signed as {signed_as!r}"
            raise _refuse(delivery_id, why)
        expected[i] = str(mark.get("sha256"))
    return expected


def signed_hashes(bus: AgentBus, delivery_id: str, delivery: dict[str, Any]) -> dict[int, str]:
    attachments = delivery.get("attachments") or []
    if not _may_cover_files(delivery):
        print(
            f"note: the attachments on delivery {delivery_id} are not covered by a sender "
            "signature, so they are saved without a hash check",
            file=sys.stderr,
        )
        return {}
    result = bus.verify(delivery_id)
    if result.get("verified"):
        return _match_listing(delivery_id, attachments, result.get("signed_attachments") or [])
    reason = result.get("reason") or ""
    if result.get("verdict") == "invalid":
        raise _refuse(delivery_id, f"the sender's signature does not verify ({reason})")
    print(
        f"warning: could not check the signature on delivery {delivery_id} ({reason}); "
        "the files are saved without checking them against the signed hashes",
        file=sys.stderr,
    )
    return {}


def checked_note(expected: dict[int, str], index: int) -> str:
    if index in expected:
        return "  sha256 of the stored bytes matches the hash its sender signed"
    return ""
