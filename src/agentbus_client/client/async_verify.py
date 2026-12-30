"""Async signature verification mixin mirroring `SyncVerifyMixin` (#124)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from ._verify_canonical import (
    body_problem,
    cannot_check,
    canonical_for,
    signature_version,
    signed_attachments,
)

if TYPE_CHECKING:
    from ._mixin_base import AsyncClientBase as _MixinBase
else:
    _MixinBase = object


class AsyncVerifyMixin(_MixinBase):
    """Async parity with `SyncVerifyMixin.verify` and `verify_delivery`."""

    async def verify(self, delivery_id: str, *, agent: str | None = None) -> dict[str, Any]:
        """Verify a message's signature yourself — async twin of AgentBus.verify."""
        return await self.verify_delivery(
            await self.read(delivery_id, agent=agent, raw=True), agent=agent
        )

    async def verify_delivery(
        self, message: dict[str, Any], *, agent: str | None = None
    ) -> dict[str, Any]:
        """Verify an already-fetched raw delivery dict — async twin of AgentBus.verify_delivery."""
        from agentbus_client import _signing

        provenance = message.get("provenance") or {}
        block = provenance.get("signature") or {}
        if not block.get("signed"):
            return {
                "verified": False,
                "verdict": "unsigned",
                "reason": "unsigned",
                "platform_said": None,
            }

        sender = message.get("sender_agent_name") or (
            (message.get("sender_display") or "").replace(" via AgentBus", "")
        )
        keys = await self._request(
            "GET",
            f"/v1/agents/{sender}/pubkey",
            params={"algorithm": "ed25519"},
            agent=agent,
        )
        fingerprint = block.get("key_fingerprint")
        match = next(
            (k for k in keys.get("keys") or [] if k.get("fingerprint") == fingerprint), None
        )
        if match is None:
            return {
                "verified": False,
                "verdict": "unverifiable",
                "reason": "signing key not published for this fingerprint",
                "platform_said": block.get("state"),
            }
        signed_for = (block.get("verify_yourself") or {}).get("signed_recipients") or {}
        if isinstance(signed_for, str):
            signed_for = json.loads(signed_for)
        problem = body_problem(message, block)
        if problem:
            return problem
        payload = canonical_for(message, block, sender, signed_for)
        if payload is None:
            return cannot_check(block)
        try:
            _signing.verify(match["public_key"], payload, block.get("signature"))
        except _signing.BadSignatureError as exc:
            return {
                "verified": False,
                "verdict": "invalid",
                "reason": f"signature does not verify: {exc}",
                "platform_said": block.get("state"),
            }
        return {
            "verified": True,
            "verdict": "valid",
            "signed_by": sender,
            "key_fingerprint": fingerprint,
            "platform_said": block.get("state"),
            "means": "checked on THIS machine against the key you fetched",
            "signature_version": signature_version(block),
            "signed_attachments": signed_attachments(block),
        }
