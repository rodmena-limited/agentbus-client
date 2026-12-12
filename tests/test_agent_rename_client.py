"""#112: the client side of agent rename (server #444/#445, build 6784949)."""

from __future__ import annotations

import argparse
import io
import json
import os
import stat
import subprocess
import sys
import time
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

import httpx
import pytest

from agentbus_client import _signing, cli, sealing
from agentbus_client.cli import _compose, _rename as _rename_cmd
from agentbus_client.client import AgentBus, AgentRenamed, ValidationError
from agentbus_client.onboarding._role_note import note_unapplied_role

BASE = "https://bus.test"
OLD = "builder-a618f4"
NEW = "tasks-builder"
API_KEY = "ab_sk_aaaa_bbbbbbbb"


class _Server:
    def __init__(self, responses: list[tuple[int, dict[str, Any]]]) -> None:
        self.responses = responses
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        status, body = self.responses.pop(0) if self.responses else (500, {"code": "x"})
        return httpx.Response(status, json=body)


def _ok(renamed: bool = True) -> tuple[int, dict[str, Any]]:  # noqa: FBT001, FBT002
    return 200, {
        "renamed": renamed,
        "previous_name": OLD,
        "name": NEW,
        "agent": {"name": NEW},
        "address": "agentbus+x.slug@mail.test",
        "keys_rebound": 1 if renamed else 0,
    }


def _keys() -> Path:
    return Path(os.environ["AGENTBUS_CONFIG_DIR"]) / "keys"


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    project = tmp_path / "proj"
    (project / ".agentbus").mkdir(parents=True)
    (project / ".claude").mkdir()
    (project / ".agentbus" / "agent").write_text(f"{OLD}\n")
    (project / ".claude" / "settings.local.json").write_text(
        json.dumps({"env": {"AGENTBUS_AGENT": OLD, "OTHER": "kept"}, "model": "x"})
    )
    monkeypatch.chdir(project)
    keys = _keys()
    keys.mkdir(parents=True)
    (keys / f"{OLD}.env").write_text(
        f"export AGENTBUS_API_KEY={API_KEY}\nexport AGENTBUS_AGENT={OLD}\n"
    )
    sealing.ensure_keypair(OLD)
    sealing.ensure_signing_keypair(OLD)
    (keys / f"sealing-{OLD}-0123456789abcdef.key.superseded").write_text("AGE-OLD\n")
    return project


def _wire(monkeypatch: pytest.MonkeyPatch, server: _Server) -> list[argparse.Namespace]:
    seen: list[argparse.Namespace] = []

    def fake_bus(a: argparse.Namespace) -> AgentBus:
        seen.append(argparse.Namespace(**vars(a)))
        bus = AgentBus(api_key=a.api_key, base_url=BASE, agent=a.agent)
        bus._client.close()
        bus._client = httpx.Client(transport=httpx.MockTransport(server.handler), base_url=BASE)
        return bus

    monkeypatch.setattr(cli._common, "_bus", fake_bus)
    monkeypatch.setattr(
        "agentbus_client.cli._watch_runtime._watch_pids", lambda agent: {}, raising=True
    )
    return seen


def _rename(agent: str | None = OLD, *, as_json: bool = False) -> tuple[int, str, str]:
    args = argparse.Namespace(new_name=NEW, agent=agent, api_key=None, base_url=None, json=as_json)
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = _rename_cmd.cmd_rename(args)
    return rc, out.getvalue(), err.getvalue()


def _snapshot(root: Path) -> dict[str, str]:
    files = {}
    for base in (root, _keys()):
        for path in sorted(base.rglob("*")):
            if path.is_file():
                files[str(path)] = path.read_text()
    return files


def test_rename_posts_the_route_and_moves_every_local_file(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = _Server([_ok()])
    seen = _wire(monkeypatch, server)
    sealing_before = sealing.key_path(OLD).read_text()
    signing_before = sealing.signing_key_path(OLD).read_text()

    rc, out, err = _rename()

    assert rc == 0, err
    request = server.requests[0]
    assert request.method == "POST"
    assert request.url.path == f"/v1/agents/{OLD}/rename"
    assert json.loads(request.content) == {"new_name": NEW}
    assert request.headers["authorization"] == f"Bearer {API_KEY}"
    assert seen[0].agent == OLD

    keys = _keys()
    assert not (keys / f"{OLD}.env").exists()
    assert (keys / f"{NEW}.env").read_text() == (
        f"export AGENTBUS_API_KEY={API_KEY}\nexport AGENTBUS_AGENT={NEW}\n"
    )
    assert not sealing.key_path(OLD).exists()
    assert sealing.key_path(NEW).read_text() == sealing_before
    assert not sealing.signing_key_path(OLD).exists()
    assert sealing.signing_key_path(NEW).read_text() == signing_before
    assert (keys / f"sealing-{NEW}-0123456789abcdef.key.superseded").read_text() == "AGE-OLD\n"
    assert not list(keys.glob(f"*{OLD}*"))
    for path in (keys / f"{NEW}.env", sealing.key_path(NEW), sealing.signing_key_path(NEW)):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600

    assert (checkout / ".agentbus" / "agent").read_text() == f"{NEW}\n"
    settings = json.loads((checkout / ".claude" / "settings.local.json").read_text())
    assert settings == {"env": {"AGENTBUS_AGENT": NEW, "OTHER": "kept"}, "model": "x"}
    assert f"renamed: {OLD} -> {NEW}" in out
    assert "RESTART THIS SESSION" in out


def test_mail_sealed_and_signed_before_the_rename_still_works(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _private, public = sealing.ensure_keypair(OLD)
    sealed = sealing.seal_for("pre-rename secret", [public])
    signing_private, signing_public = sealing.ensure_signing_keypair(OLD)
    payload = _signing.canonical_bytes(
        sender=OLD, to=["peer"], cc=[], subject="s", priority="normal", body=sealed
    )
    signature = _signing.sign(signing_private, payload)
    _wire(monkeypatch, _Server([_ok()]))

    assert _rename()[0] == 0

    assert sealing.unseal_with_any(sealed, NEW) == "pre-rename secret"
    with pytest.raises(sealing.CannotDecrypt):
        sealing.unseal_with_any(sealed, "someone-else")
    _signing.verify(signing_public, payload, signature)
    moved = sealing.load_signing_key(NEW)
    assert moved is not None
    assert _signing.public_from_private(moved) == signing_public


def test_rerun_after_a_partial_failure_finishes_the_job(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = _keys()
    old_env = (keys / f"{OLD}.env").read_text()
    (keys / f"{NEW}.env").write_text(old_env)
    sealing.key_path(NEW).write_text(sealing.key_path(OLD).read_text())
    server = _Server(
        [
            (
                409,
                {
                    "code": "agent_renamed",
                    "previous_name": OLD,
                    "current_name": NEW,
                    "detail": "renamed",
                },
            )
        ]
    )
    _wire(monkeypatch, server)

    rc, out, err = _rename()

    assert rc == 0, err
    assert "finishing the local side" in out
    assert not list(keys.glob(f"*{OLD}*"))
    assert f"AGENTBUS_AGENT={NEW}" in (keys / f"{NEW}.env").read_text()
    assert (checkout / ".agentbus" / "agent").read_text() == f"{NEW}\n"

    server.responses.append(_ok(renamed=False))
    rc2, out2, _ = _rename(agent=NEW)
    assert rc2 == 0
    assert "already named" in out2
    assert "key:" not in out2


def test_a_different_key_at_the_target_refuses_before_the_server_is_asked(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (_keys() / f"{NEW}.env").write_text("export AGENTBUS_API_KEY=ab_sk_other_key\n")
    before = _snapshot(checkout)
    server = _Server([_ok()])
    _wire(monkeypatch, server)

    rc, _out, err = _rename()

    assert rc == 1
    assert server.requests == []
    assert "DIFFERENT key" in err
    assert _snapshot(checkout) == before


@pytest.mark.parametrize(
    ("status", "body", "expect"),
    [
        (409, {"code": "name_taken", "detail": "that name is taken"}, "name_taken"),
        (409, {"code": "name_history_full", "detail": "20 names"}, "name_history_full"),
        (
            422,
            {"code": "validation_error", "detail": "bad name", "suggestion": "tasks-builder-2"},
            f"agentbus rename tasks-builder-2 --agent {OLD}",
        ),
    ],
)
def test_server_refusals_change_nothing_locally(
    checkout: Path,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    body: dict[str, Any],
    expect: str,
) -> None:
    before = _snapshot(checkout)
    _wire(monkeypatch, _Server([(status, body)]))

    rc, _out, err = _rename()

    assert rc == 1
    assert expect in err
    assert "nothing was changed" in err
    assert _snapshot(checkout) == before


def test_renamed_to_another_name_is_reported_not_converged(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = _snapshot(checkout)
    body = {"code": "agent_renamed", "previous_name": OLD, "current_name": "elsewhere"}
    _wire(monkeypatch, _Server([(409, body)]))

    rc, _out, err = _rename()

    assert rc == 1
    assert "renamed to 'elsewhere'" in err
    assert _snapshot(checkout) == before


def test_rename_stops_the_old_watcher_by_pid(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        _wire(monkeypatch, _Server([_ok()]))
        monkeypatch.setattr(
            "agentbus_client.cli._watch_runtime._watch_pids",
            lambda agent: {"(legacy)": child.pid} if agent == OLD else {},
        )
        rc, out, _ = _rename()
        assert rc == 0
        assert f"stopped watcher for {OLD} (pid {child.pid})" in out
        deadline = time.monotonic() + 5
        while child.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert child.returncode == -15
    finally:
        if child.poll() is None:
            child.kill()


def _bus_over(status: int, body: dict[str, Any]) -> AgentBus:
    bus = AgentBus(api_key=API_KEY, base_url=BASE, agent=OLD)
    bus._client.close()
    bus._client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(status, json=body)), base_url=BASE
    )
    return bus


def test_agent_renamed_is_a_typed_error_carrying_both_names() -> None:
    body = {"code": "agent_renamed", "previous_name": OLD, "current_name": NEW, "detail": "x"}
    with pytest.raises(AgentRenamed) as info:
        _bus_over(409, body).whoami()
    assert (info.value.previous_name, info.value.current_name) == (OLD, NEW)
    assert isinstance(info.value, ValidationError)


def test_other_409s_are_not_mistaken_for_a_rename() -> None:
    with pytest.raises(ValidationError) as info:
        _bus_over(409, {"code": "name_taken", "detail": "taken"}).whoami()
    assert not isinstance(info.value, AgentRenamed)


def test_cli_names_the_rename_and_the_fix_not_a_bus_error() -> None:
    from agentbus_client.cli import _parser

    exc = AgentRenamed(
        "renamed",
        code="agent_renamed",
        status=409,
        body={"code": "agent_renamed", "previous_name": OLD, "current_name": NEW},
    )
    err = io.StringIO()
    with redirect_stderr(err):
        rc = _parser._bus_error_exit(argparse.Namespace(json=False), exc)
    assert rc == 8
    text = err.getvalue()
    assert f"agent '{OLD}' was renamed to '{NEW}'" in text
    assert f"agentbus rename {NEW} --agent {OLD}" in text
    assert "cannot reach" not in text


def test_gate_names_the_rename_instead_of_an_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    from agentbus_client.hooks import _gate

    body = json.dumps({"code": "agent_renamed", "previous_name": OLD, "current_name": NEW}).encode()

    def refuse(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise urllib.error.HTTPError(BASE, 409, "Conflict", None, io.BytesIO(body))  # type: ignore[arg-type]

    monkeypatch.setattr(_gate, "_ask_guard", refuse)
    verdict, last_exc, detail = _gate._consult_guard(BASE, API_KEY, OLD, {}, 1.0)
    assert verdict is None
    out = io.StringIO()
    with redirect_stdout(out):
        _gate._decide_without_verdict(OLD, last_exc, detail)
    reason = json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecisionReason"]
    assert f"agentbus rename {NEW} --agent {OLD}" in reason
    assert "could not verify" not in reason


def test_gate_other_409_keeps_the_generic_message(monkeypatch: pytest.MonkeyPatch) -> None:
    from agentbus_client.hooks import _gate

    body = json.dumps({"code": "conflict"}).encode()

    def refuse(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise urllib.error.HTTPError(BASE, 409, "Conflict", None, io.BytesIO(body))  # type: ignore[arg-type]

    monkeypatch.setattr(_gate, "_ask_guard", refuse)
    _verdict, last_exc, detail = _gate._consult_guard(BASE, API_KEY, OLD, {}, 1.0)
    out = io.StringIO()
    with redirect_stdout(out):
        _gate._decide_without_verdict(OLD, last_exc, detail)
    reason = json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecisionReason"]
    assert "could not verify" in reason
    assert "agentbus rename" not in reason


def test_hook_warning_names_the_rename() -> None:
    from agentbus_client.hooks._state import _hook_warn

    exc = AgentRenamed(
        "renamed",
        code="agent_renamed",
        status=409,
        body={"code": "agent_renamed", "previous_name": OLD, "current_name": NEW},
    )
    err = io.StringIO()
    with redirect_stderr(err):
        _hook_warn("check the inbox", exc)
    assert f"agentbus rename {NEW} --agent {OLD}" in err.getvalue()
    assert "unreachable" not in err.getvalue()


def test_watch_stream_409_agent_renamed_is_terminal() -> None:
    from agentbus_client._watch_state import WatcherStateMixin

    body = {"code": "agent_renamed", "previous_name": OLD, "current_name": NEW}
    with pytest.raises(AgentRenamed):
        WatcherStateMixin._raise_if_renamed(httpx.Response(409, json=body))
    WatcherStateMixin._raise_if_renamed(httpx.Response(409, json={"code": "other"}))
    WatcherStateMixin._raise_if_renamed(httpx.Response(401, json=body))


def test_send_prints_a_notice_when_an_old_name_was_used(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Bus:
        agent = "me"

        def send(self, *_a: Any, **_k: Any) -> dict[str, Any]:
            return {
                "id": "m1",
                "thread_id": "t1",
                "delivery_count": 1,
                "renamed": [{"from": OLD, "to": NEW}],
            }

    monkeypatch.setattr(cli._common, "_bus", lambda a: _Bus())
    args = argparse.Namespace(
        to=[OLD],
        cc=None,
        priority="normal",
        subject="s",
        body="hi",
        attach=None,
        require_available=False,
        payload=None,
        guarantee=None,
        derived_from=None,
        require_ack=False,
        allow_empty=False,
        json=False,
    )
    err = io.StringIO()
    with redirect_stdout(io.StringIO()), redirect_stderr(err):
        assert _compose.cmd_send(args) == 0
    assert f"'{OLD}' is now called '{NEW}'" in err.getvalue()


def test_role_ignored_replaces_the_worktree_advice() -> None:
    report: list[str] = []
    result = {"agent": {"name": OLD}, "role_ignored": {"requested": "tasks", "kept": "builder"}}
    note_unapplied_role(report, None, "tasks", OLD, result)
    joined = "\n".join(report)
    assert "'tasks' was NOT applied" in joined
    assert "'builder'" in joined
    assert "agentbus rename <new-name>" in joined
    assert "worktree" not in joined


def test_role_not_applied_without_advisory_still_says_so() -> None:
    report: list[str] = []
    note_unapplied_role(report, None, "tasks", OLD, {"agent": {"name": OLD}})
    joined = "\n".join(report)
    assert "was NOT applied" in joined
    assert "agentbus rename" in joined
    assert "worktree" not in joined
    report.clear()
    note_unapplied_role(report, None, "builder", OLD, {"agent": {"name": OLD}})
    assert report == []


def test_an_inherited_identity_that_disagrees_with_the_checkout_is_refused(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENTBUS_AGENT", "someone-else-entirely")
    before = _snapshot(checkout)
    server = _Server([_ok()])
    _wire(monkeypatch, server)

    rc, _out, err = _rename(agent=None)

    assert rc == 2
    assert server.requests == []
    assert "this checkout declares 'builder-a618f4'" in err
    assert _snapshot(checkout) == before


def test_the_checkouts_own_identity_needs_no_flag(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = _Server([_ok()])
    _wire(monkeypatch, server)

    rc, _out, err = _rename(agent=None)

    assert rc == 0, err
    assert server.requests[0].url.path == f"/v1/agents/{OLD}/rename"
