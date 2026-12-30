"""#124: comprehensive client audit fixes (signing, keys, agy, isolation, forward, async parity)."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
from contextlib import redirect_stdout
from typing import TYPE_CHECKING, Any

import pytest

from agentbus_client import _signing, rewake, sealing
from agentbus_client.cli import _common, _forward, _keys
from agentbus_client.client import AgentBus, AgentBusError, AsyncAgentBus
from agentbus_client.client._sig_v2 import resolved_list, resolved_str, sign_fields
from agentbus_client.client.models import Delivery
from agentbus_client.hooks import _antigravity
from agentbus_client.onboarding import _agy_setup, _doctor_agy, _paths

if TYPE_CHECKING:
    from pathlib import Path


def test_resolved_field_preserves_empty_cc_list_and_signs_matching_server_canonical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-01 (#603/#604/#613): `over['cc'] == []` must NOT fall back to payload['cc']."""
    assert resolved_list({"cc": []}, {"cc": ["dup"]}, "cc") == []
    assert resolved_list({"cc": None}, {"cc": ["kept"]}, "cc") == ["kept"]
    assert resolved_list({}, {"cc": ["kept"]}, "cc") == ["kept"]
    assert resolved_str({"subject": ""}, {"subject": "old"}, "subject") == ""

    monkeypatch.setenv("AGENTBUS_CONFIG_DIR", str(tmp_path))
    private, public = sealing.ensure_signing_keypair("sender-a")
    payload = {"text": "hello reply", "cc": ["peer-in-to"], "subject": None, "priority": "normal"}
    resolved = {"to": ["peer-in-to", "other"], "cc": [], "subject": "Re: thread"}
    ctx: dict[str, str | None] = {"thread": "thr_1", "in_reply_to": "msg_parent"}

    # v2 signature must verify against server canonical bytes with cc=[] (NOT cc=["peer-in-to"]).
    fields = sign_fields(private, payload, resolved, sender="sender-a", context=ctx)
    expected_v2 = _signing.canonical_bytes_v2(
        sender="sender-a",
        to=["peer-in-to", "other"],
        cc=[],
        subject="Re: thread",
        priority="normal",
        thread="thr_1",
        in_reply_to="msg_parent",
        body_sha256=hashlib.sha256(b"hello reply").hexdigest(),
        attachments=[],
        created=fields["signed_at"],
        nonce=fields["signature_nonce"],
    )
    _signing.verify(public, expected_v2, fields["signature"])

    # v1 path on _Base._sign_if_possible must also preserve cc=[].
    bus = AgentBus(api_key="ab_sk_test", base_url="https://example.invalid", agent="sender-a")
    signed_v1 = bus._sign_if_possible(dict(payload), "sender-a", resolved, v2=None)
    expected_v1 = _signing.canonical_bytes(
        sender="sender-a",
        to=["peer-in-to", "other"],
        cc=[],
        subject="Re: thread",
        priority="normal",
        body="hello reply",
    )
    _signing.verify(public, expected_v1, signed_v1["signature"])


def test_keys_list_and_revoke_resolve_acting_agents_local_and_superseded_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """REQ-02: unset or differing $AGENTBUS_AGENT still finds target agent's local keys."""
    monkeypatch.setenv("AGENTBUS_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("AGENTBUS_AGENT", raising=False)
    _, pub_alice = sealing.ensure_keypair("alice")
    _, pub_bob = sealing.ensure_keypair("bob")
    fp_alice = sealing.fingerprint(pub_alice)
    fp_bob = sealing.fingerprint(pub_bob)

    # Create superseded key for alice and a separate superseded key for bob.
    keys_dir = sealing.key_path("alice").parent
    (keys_dir / "sealing-alice-aaaa1111aaaa1111.key.superseded").write_text("AGE-SECRET-KEY-1A\n")
    (keys_dir / "sealing-bob-bbbb2222bbbb2222.key.superseded").write_text("AGE-SECRET-KEY-1B\n")

    assert _keys._this_machines_fingerprint("alice") == fp_alice
    assert _keys._this_machines_fingerprint("bob") == fp_bob
    assert _keys._superseded_fingerprints("alice") == {"aaaa1111aaaa1111"}
    assert _keys._superseded_fingerprints("bob") == {"bbbb2222bbbb2222"}

    # Even with AGENTBUS_AGENT pointing at bob, `keys list --agent alice` marks alice's key.
    monkeypatch.setenv("AGENTBUS_AGENT", "bob")

    class _FakeBus:
        agent = "alice"
        api_key = "ab_sk_test"

        def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
            if (kwargs.get("params") or {}).get("algorithm") == "ed25519":
                return {"keys": []}
            return {"keys": [{"fingerprint": fp_alice, "label": "host"}]}

    monkeypatch.setattr(_common, "_bus", lambda args: _FakeBus())
    rc = _keys.cmd_keys(
        argparse.Namespace(keys_action="list", agent="alice", json=False, api_key=None)
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert f"{fp_alice}  host  <- THIS MACHINE" in out


def test_setup_agy_preserves_full_agy_agentbus_plugin_and_strips_legacy_duplicates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-03 & REQ-05 (#612): full agy-agentbus-plugin preserved and recognized by doctor."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("AGENTBUS_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("AGY_CONFIG_HOME", str(tmp_path / "gemini"))
    monkeypatch.setattr(_agy_setup, "_provision_project_agent", lambda a, r, h: "alpha")
    monkeypatch.setattr(_agy_setup, "doctor_credential_scope", lambda base_url=None: [])
    monkeypatch.setattr(_agy_setup, "_skill_note", lambda base_url: "skill: ok")
    monkeypatch.setattr(_agy_setup, "_publish_sealing_key", lambda b, n, r: True)

    plugin = _paths.agy_plugin_dir()
    scripts = plugin / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "hook.mjs").write_text('process.stdout.write(JSON.stringify({decision:"stop"}));\n')
    rich_manifest = {
        "name": "agentbus",
        "version": "1.2.0",
        "author": "rodmena",
        "repository": "https://github.com/rodmena-limited/agy-agentbus-plugin",
    }
    (plugin / "plugin.json").write_text(json.dumps(rich_manifest))
    (plugin / "hooks.json").write_text(
        json.dumps(
            {
                "agentbus": {
                    "Stop": [
                        {
                            "type": "command",
                            "command": "node ./scripts/hook.mjs stop",
                            "timeout": 30,
                        }
                    ]
                },
                "agentbus-catchup": {
                    "PreInvocation": [
                        {"type": "command", "command": "/bin/agentbus-hook agy-preinvocation"}
                    ]
                },
                "agentbus-wake": {
                    "Stop": [{"type": "command", "command": "/bin/agentbus-hook agy-stop"}]
                },
            }
        )
    )

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = _agy_setup._setup_agy(argparse.Namespace(base_url="https://example.invalid"))
    assert rc == 0
    assert json.loads((plugin / "plugin.json").read_text()) == rich_manifest
    hooks = json.loads((plugin / "hooks.json").read_text())
    assert list(hooks.keys()) == ["agentbus"]
    assert "removed duplicate legacy" in buf.getvalue()

    # REQ-05: doctor_wake_agy recognizes and runs the full plugin hook cleanly.
    doc_buf = io.StringIO()
    with redirect_stdout(doc_buf):
        drc = _doctor_agy.doctor_wake_agy("alpha", repo)
    assert drc == 0, doc_buf.getvalue()
    assert "full agy-agentbus-plugin" in doc_buf.getvalue()


def test_agy_hook_scans_cwd_and_all_workspace_paths_for_first_opted_in_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-04 (#612): scan payload.cwd and all workspacePaths[0..N] in order."""
    monkeypatch.setenv("AGENTBUS_CONFIG_DIR", str(tmp_path / "cfg"))
    unwired = tmp_path / "unwired"
    (unwired / ".agentbus").mkdir(parents=True)
    (unwired / ".agentbus" / "agent").write_text("other-harness\n")

    wired_second = tmp_path / "wired-second"
    (wired_second / ".agentbus").mkdir(parents=True)
    (wired_second / ".agentbus" / "agent").write_text("second-agent\n")
    _paths.agy_mark_wired(wired_second)

    wired_cwd = tmp_path / "wired-cwd"
    (wired_cwd / ".agentbus").mkdir(parents=True)
    (wired_cwd / ".agentbus" / "agent").write_text("cwd-agent\n")
    _paths.agy_mark_wired(wired_cwd)

    # First entry unwired, second entry wired -> resolves second-agent.
    assert (
        _antigravity._agent_for({"workspacePaths": [str(unwired), str(wired_second)]})
        == "second-agent"
    )
    # Wired payload.cwd takes precedence over later workspacePaths.
    assert (
        _antigravity._agent_for(
            {"cwd": str(wired_cwd), "workspacePaths": [str(unwired), str(wired_second)]}
        )
        == "cwd-agent"
    )
    # Unwired payload.cwd falls through to wired entry in workspacePaths.
    assert (
        _antigravity._agent_for({"cwd": str(unwired), "workspacePaths": [str(wired_second)]})
        == "second-agent"
    )


def test_config_dir_isolation_across_base_common_and_rewake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-06: AGENTBUS_CONFIG_DIR governs _key_from_disk, _key_for_agent, rewake._config_dir."""
    from agentbus_client.client.base import _key_from_disk

    cfg = tmp_path / "isolated-cfg"
    (cfg / "keys").mkdir(parents=True)
    (cfg / "keys" / "iso-agent.env").write_text("export AGENTBUS_API_KEY=ab_sk_iso_bound\n")
    (cfg / "operator.env").write_text("export AGENTBUS_API_KEY=ab_sk_iso_op\n")

    monkeypatch.setenv("AGENTBUS_CONFIG_DIR", str(cfg))
    monkeypatch.delenv("AGENTBUS_WAKE_DIR", raising=False)

    assert _key_from_disk("iso-agent") == "ab_sk_iso_bound"
    assert _key_from_disk(None) == "ab_sk_iso_op"
    assert _common._key_for_agent("iso-agent") == "ab_sk_iso_bound"
    assert rewake._config_dir() == cfg

    # AGENTBUS_WAKE_DIR still outranks AGENTBUS_CONFIG_DIR in rewake.
    wake_override = tmp_path / "wake-override"
    monkeypatch.setenv("AGENTBUS_WAKE_DIR", str(wake_override))
    assert rewake._config_dir() == wake_override


def test_cmd_forward_sanitizes_isolates_duplicates_and_verifies_signed_hashes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-07: forward uses _safe_attachment_name, per-index dirs, and expect_sha256."""
    seen_hashes: list[tuple[int, str | None]] = []
    sent_attachments: list[tuple[str, bytes]] = []
    from pathlib import Path

    class _FakeBus:
        agent = "alice"

        def read(self, delivery_id: str) -> dict[str, Any]:
            return {
                "message_id": "msg_1",
                "sender_display": "peer",
                "subject": "files",
                "text_body": "see attached",
                "attachments": [
                    {"filename": r"..\..\dup.txt"},
                    {"filename": "sub/dup.txt"},
                ],
                "provenance": {
                    "signature": {
                        "signed": True,
                        "verify_yourself": {
                            "canonical_form": "agentbus-sig-v2",
                            "attachments": [
                                {"index": 0, "sha256": "aa" * 32, "filename": r"..\..\dup.txt"},
                                {"index": 1, "sha256": "bb" * 32, "filename": "sub/dup.txt"},
                            ],
                        },
                    }
                },
            }

        def verify(self, delivery_id: str) -> dict[str, Any]:
            return {
                "verified": True,
                "verdict": "valid",
                "signed_attachments": [
                    {"index": 0, "sha256": "aa" * 32, "filename": r"..\..\dup.txt"},
                    {"index": 1, "sha256": "bb" * 32, "filename": "sub/dup.txt"},
                ],
            }

        def attachment(
            self, delivery_id: str, index: int, *, expect_sha256: str | None = None
        ) -> bytes:
            seen_hashes.append((index, expect_sha256))
            return f"payload-{index}".encode()

        def send(self, **kwargs: Any) -> dict[str, Any]:
            for p in kwargs["attachments"] or []:
                path = Path(p)
                sent_attachments.append((path.name, path.read_bytes()))
            return {"id": "msg_fwd", "recipients": kwargs["to"]}

    monkeypatch.setattr(_common, "_bus", lambda args: _FakeBus())
    rc = _forward.cmd_forward(
        argparse.Namespace(
            delivery_id="del_1", to=["bob"], cc=None, body=None, priority=None, json=False
        )
    )
    assert rc == 0
    assert seen_hashes == [(0, "aa" * 32), (1, "bb" * 32)]
    assert sent_attachments == [("dup.txt", b"payload-0"), ("dup.txt", b"payload-1")]


def test_async_reply_resolves_delivery_id_and_follow_guards_cursor_progress(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-08 & REQ-09: AsyncAgentBus.reply resolves delivery ids; follow guards cursor."""
    bus = AsyncAgentBus(api_key="ab_sk_test", base_url="https://example.invalid", agent="alice")
    posted: list[str] = []

    async def fake_request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        if method == "GET" and path == "/v1/deliveries/del_99":
            return {"delivery_id": "del_99", "message_id": "msg_real", "text_body": "hi"}
        if method == "POST" and path == "/v1/recipients/resolve-reply":
            assert kwargs["json"]["message_id"] == "msg_real"
            return {"encrypted": False, "to": ["bob"], "cc": [], "subject": "Re: hi"}
        if method == "POST" and path == "/v1/messages/msg_real/reply":
            posted.append(path)
            return {"id": "msg_reply_1"}
        msg = f"unexpected {method} {path}"
        raise AssertionError(msg)

    monkeypatch.setattr(bus, "_request", fake_request)
    res = asyncio.run(bus.reply("del_99", "hello"))
    assert res["id"] == "msg_reply_1"
    assert posted == ["/v1/messages/msg_real/reply"]

    # REQ-09: follow raises AgentBusError when cursor does not advance.
    async def stuck_inbox(cursor: int = 0, **kwargs: Any) -> list[Delivery]:
        return [
            Delivery.from_api(
                {
                    "delivery_id": "d1",
                    "message_id": "m1",
                    "thread_id": "t1",
                    "seq": 5,
                    "state": "delivered",
                    "sender_address": "bob@test",
                    "sender_display": "bob",
                    "subject": "stuck",
                    "created_at": "2026-01-01T00:00:00Z",
                    "labels": [],
                    "attachment_count": 0,
                }
            )
        ]

    monkeypatch.setattr(bus, "inbox", stuck_inbox)

    async def consume() -> None:
        async for _ in bus.follow(cursor=5):
            pass

    with pytest.raises(AgentBusError, match="did not advance the cursor"):
        asyncio.run(consume())


def test_send_draft_and_room_history_pass_explicit_agent_to_unseal_sync_and_async(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-10: send_draft and room_history pass explicit `agent` to unseal_message."""
    monkeypatch.setenv("AGENTBUS_CONFIG_DIR", str(tmp_path))
    _, pub_bob = sealing.ensure_keypair("bob")
    sealed_text = sealing.seal_for("secret for bob", [pub_bob])

    sync_bus = AgentBus(api_key="ab_sk_test", base_url="https://example.invalid", agent="alice")

    def fake_sync_req(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        if path == "/v1/rooms/ops/history":
            return {"messages": [{"id": "m1", "text_body": sealed_text}]}
        if path == "/v1/drafts/dr_1":
            return {"id": "dr_1", "text_body": sealed_text, "subject": "s", "to": ["charlie"]}
        if path == "/v1/recipients/resolve":
            return {"encrypted": False}
        if path == "/v1/drafts/dr_1/send":
            return {"id": "sent_1"}
        msg = f"unexpected {method} {path}"
        raise AssertionError(msg)

    monkeypatch.setattr(sync_bus, "_request", fake_sync_req)
    hist = sync_bus.room_history("ops", agent="bob")
    assert hist["messages"][0]["text_body"] == "secret for bob"
    assert sync_bus.send_draft("dr_1", agent="bob") == {"id": "sent_1"}

    async_bus = AsyncAgentBus(
        api_key="ab_sk_test", base_url="https://example.invalid", agent="alice"
    )

    async def fake_async_req(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        return fake_sync_req(method, path, **kwargs)

    monkeypatch.setattr(async_bus, "_request", fake_async_req)
    ahist = asyncio.run(async_bus.room_history("ops", agent="bob"))
    assert ahist["messages"][0]["text_body"] == "secret for bob"
    assert asyncio.run(async_bus.send_draft("dr_1", agent="bob")) == {"id": "sent_1"}


def test_async_verify_and_verify_delivery_match_sync_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REQ-11: AsyncAgentBus.verify & verify_delivery return signed_by, key_fingerprint, means."""
    monkeypatch.setenv("AGENTBUS_CONFIG_DIR", str(tmp_path))
    private, public = sealing.ensure_signing_keypair("alice")
    fp = _signing.fingerprint(public)
    body_text = "verified body"
    body_sha = hashlib.sha256(body_text.encode()).hexdigest()
    canonical = _signing.canonical_bytes(
        sender="alice", to=["bob"], cc=[], subject="subj", priority="normal", body=body_text
    )
    sig = _signing.sign(private, canonical)
    raw_delivery = {
        "delivery_id": "del_v",
        "sender_agent_name": "alice",
        "subject": "subj",
        "priority": "normal",
        "text_body": body_text,
        "body_sha256": body_sha,
        "provenance": {
            "signature": {
                "signed": True,
                "state": "valid",
                "signature": sig,
                "key_fingerprint": fp,
                "verify_yourself": {
                    "signed_recipients": {"to": ["bob"], "cc": []},
                },
            }
        },
    }

    sync_bus = AgentBus(api_key="ab_sk_test", base_url="https://example.invalid", agent="bob")
    async_bus = AsyncAgentBus(api_key="ab_sk_test", base_url="https://example.invalid", agent="bob")

    def sync_req(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        if path == "/v1/deliveries/del_v":
            return raw_delivery
        if path == "/v1/agents/alice/pubkey":
            return {"keys": [{"fingerprint": fp, "public_key": public}]}
        msg = f"unexpected {method} {path}"
        raise AssertionError(msg)

    async def async_req(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        return sync_req(method, path, **kwargs)

    monkeypatch.setattr(sync_bus, "_request", sync_req)
    monkeypatch.setattr(async_bus, "_request", async_req)

    sync_res = sync_bus.verify("del_v")
    async_res = asyncio.run(async_bus.verify("del_v"))
    async_direct = asyncio.run(async_bus.verify_delivery(raw_delivery))

    assert async_res == sync_res
    assert async_direct == sync_res
    assert async_res["signed_by"] == "alice"
    assert async_res["key_fingerprint"] == fp
    assert "THIS machine" in async_res["means"]
