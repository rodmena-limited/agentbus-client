"""#123: Click CLI audit fixes for option shadowing, mutual exclusion, help, and verbs."""

from __future__ import annotations

import argparse
import json
from typing import TYPE_CHECKING, Any

import pytest

from agentbus_client.cli import _common, _diag, _read, _watch_run
from agentbus_client.cli._parser import parse_args

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    "argv",
    [
        ["--agent", "alice", "qr"],
        ["--agent", "alice", "send-batch"],
        ["--agent", "alice", "attachment", "del_123"],
    ],
)
def test_global_agent_is_not_clobbered_by_qr_send_batch_or_attachment(argv: list[str]) -> None:
    ns = parse_args(argv)
    assert ns.agent == "alice"


@pytest.mark.parametrize(
    "argv",
    [
        ["qr", "--agent", "../operator"],
        ["send-batch", "--agent", "../operator"],
        ["attachment", "del_123", "--agent", "../operator"],
        ["qr", "--agent", "bad/name"],
    ],
)
def test_invalid_agent_name_rejected_before_handler(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as caught:
        parse_args(argv)
    assert caught.value.code == 2
    assert "agent names use only" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [
        ["identity", "--json"],
        ["invite", "--json"],
        ["device-id", "--json"],
        ["qr", "--json"],
        ["send-batch", "--json"],
        ["attachment", "del_123", "--json"],
    ],
)
def test_post_verb_json_sets_args_json(argv: list[str]) -> None:
    ns = parse_args(argv)
    assert ns.json is True


@pytest.mark.parametrize(
    "argv",
    [
        ["attachment", "del_123", "--all", "-i", "0"],
        ["attachment", "del_123", "--all", "-i", "2"],
        ["attachment", "del_123", "--index", "1", "--all"],
    ],
)
def test_attachment_all_and_index_mutually_exclusive(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as caught:
        parse_args(argv)
    assert caught.value.code == 2
    assert "cannot be used together" in capsys.readouterr().err


def test_attachment_all_alone_is_allowed() -> None:
    ns = parse_args(["attachment", "del_123", "--all"])
    assert ns.all is True
    assert ns.index == 0


@pytest.mark.parametrize("argv", [["help", "--help"], ["help", "-h"], ["help", "keys", "--help"]])
def test_help_flag_under_help_prints_help_and_exits_zero(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as caught:
        parse_args(argv)
    assert caught.value.code == 0
    out = capsys.readouterr().out
    assert "Usage:" in out


def test_group_subcommand_typos_suggest_group_children(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for argv in (["help", "keys", "listt"], ["keys", "listt"]):
        with pytest.raises(SystemExit) as caught:
            parse_args(argv)
        assert caught.value.code == 2
        err = capsys.readouterr().err
        assert "keys list" in err


def test_cmd_ack_emits_json_when_requested(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    acked: list[str] = []

    class _FakeBus:
        def ack(self, delivery_id: str) -> None:
            acked.append(delivery_id)

    monkeypatch.setattr(_common, "_bus", lambda args: _FakeBus())
    rc = _read.cmd_ack(argparse.Namespace(delivery_ids=["d1", "d2"], json=True))
    assert rc == 0
    assert acked == ["d1", "d2"]
    assert json.loads(capsys.readouterr().out) == {"acked": ["d1", "d2"]}


def test_cmd_refresh_skill_honours_base_url_flag_and_env_without_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[str | None] = []
    from agentbus_client import onboarding

    def fake_refresh(base_url: str | None = None, harness: str | None = None) -> tuple[str, str]:
        seen.append(base_url)
        return ("current", "ok")

    monkeypatch.setattr(onboarding, "refresh_skill", fake_refresh)
    rc1 = _diag.cmd_refresh_skill(
        argparse.Namespace(agent=None, base_url="https://staging.example.test/", json=False)
    )
    assert rc1 == 0
    assert seen[-1] == "https://staging.example.test"

    monkeypatch.setenv("AGENTBUS_BASE_URL", "https://env.example.test/")
    rc2 = _diag.cmd_refresh_skill(argparse.Namespace(agent=None, base_url=None, json=False))
    assert rc2 == 0
    assert seen[-1] == "https://env.example.test"


def test_watch_daemon_forwards_base_url_in_argv_and_api_key_in_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, Any] = {}

    class _FakeProc:
        pid = 4242

    def fake_popen(argv: list[str], **kwargs: Any) -> _FakeProc:
        captured["argv"] = argv
        captured["env"] = kwargs.get("env")
        return _FakeProc()

    import subprocess

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    monkeypatch.setattr(_watch_run, "_watch_pidfile", lambda a, s: tmp_path / "w.pid")

    args = argparse.Namespace(
        base_url="https://custom.bus.test",
        api_key="ab_sk_secret_daemon_token",
        exec=None,
        append=None,
        state=None,
        coalesce_window=2500,
        coalesce_quiet=800,
        no_coalesce=False,
        persona=None,
    )
    _watch_run._start_daemon(args, "alice", "state.json", tmp_path / "w.log")
    argv = captured["argv"]
    assert "--base-url" in argv
    assert argv[argv.index("--base-url") + 1] == "https://custom.bus.test"
    # Base URL must precede `watch` as a root option.
    assert argv.index("--base-url") < argv.index("watch")
    # Secret must NEVER appear in argv; passed via child env instead.
    assert "ab_sk_secret_daemon_token" not in " ".join(argv)
    assert "--api-key" not in argv
    assert captured["env"]["AGENTBUS_API_KEY"] == "ab_sk_secret_daemon_token"


def test_cmd_show_renders_sealed_unreadable_notice_not_ciphertext(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class _FakeBus:
        def read(self, delivery_id: str, *, raw: bool = False) -> dict[str, Any]:
            return {
                "delivery_id": delivery_id,
                "sender_display": "alice",
                "sender_address": "alice@test",
                "subject": "secret",
                "thread_id": "thr_1",
                "text_body": (
                    "-----BEGIN AGE ENCRYPTED FILE-----\nCIPHER\n-----END AGE ENCRYPTED FILE-----"
                ),
                "sealed_unreadable": "no sealing key on this machine",
            }

    monkeypatch.setattr(_common, "_bus", lambda args: _FakeBus())
    rc = _read.cmd_show(
        argparse.Namespace(delivery_id="del_1", raw=False, thread=False, json=False)
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "(sealed — cannot read on this machine: no sealing key on this machine)" in out
    assert "BEGIN AGE ENCRYPTED FILE" not in out
