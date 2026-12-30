"""Falsifies: reply-all with -c naming a recipient already in `to` must sign the
server-deduplicated `cc: []` rather than falling back to the un-deduped payload (#124)."""

from __future__ import annotations

import hashlib
import os
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "src"))
from agentbus_client import _signing, sealing
from agentbus_client.client import AgentBus
from agentbus_client.client._sig_v2 import sign_fields


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        old_cfg = os.environ.get("AGENTBUS_CONFIG_DIR")
        os.environ["AGENTBUS_CONFIG_DIR"] = tmp
        try:
            private, public = sealing.ensure_signing_keypair("probe-sender")
            payload = {
                "text": "reply-all deduped cc body",
                "cc": ["infra-manager-c13110"],
                "priority": "normal",
                "subject": None,
            }
            resolved = {
                "to": ["infra-manager-c13110", "agentbus-8dc08d"],
                "cc": [],
                "subject": "Re: test",
            }
            ctx: dict[str, str | None] = {"thread": "thr_probe", "in_reply_to": "msg_parent"}
            fields = sign_fields(private, payload, resolved, sender="probe-sender", context=ctx)
            canonical_v2 = _signing.canonical_bytes_v2(
                sender="probe-sender",
                to=["infra-manager-c13110", "agentbus-8dc08d"],
                cc=[],
                subject="Re: test",
                priority="normal",
                thread="thr_probe",
                in_reply_to="msg_parent",
                body_sha256=hashlib.sha256(b"reply-all deduped cc body").hexdigest(),
                attachments=[],
                created=fields["signed_at"],
                nonce=fields["signature_nonce"],
            )
            _signing.verify(public, canonical_v2, fields["signature"])

            bus = AgentBus(
                api_key="ab_sk_probe", base_url="https://example.invalid", agent="probe-sender"
            )
            v1 = bus._sign_if_possible(dict(payload), "probe-sender", resolved, v2=None)
            canonical_v1 = _signing.canonical_bytes(
                sender="probe-sender",
                to=["infra-manager-c13110", "agentbus-8dc08d"],
                cc=[],
                subject="Re: test",
                priority="normal",
                body="reply-all deduped cc body",
            )
            _signing.verify(public, canonical_v1, v1["signature"])
        finally:
            if old_cfg is None:
                os.environ.pop("AGENTBUS_CONFIG_DIR", None)
            else:
                os.environ["AGENTBUS_CONFIG_DIR"] = old_cfg
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
