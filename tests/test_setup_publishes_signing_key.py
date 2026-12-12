from __future__ import annotations

import argparse
import json
from typing import Any

import httpx
import pytest

from agentbus_client import _signing, sealing, ui
from agentbus_client.cli import _keys, _signing_status
from agentbus_client.client import AgentBus, AgentBusError
from agentbus_client.onboarding import _agent_keys, _signin

AGENT = "carol-111ccc"


class _Bus:
    def __init__(self, *, encrypted: bool = True, fail_signing: int = 0) -> None:
        self.encrypted = encrypted
        self.fail_signing = fail_signing
        self.posts: list[dict[str, Any]] = []

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        if path == "/v1/workspace/pubkeys":
            return {"encrypted": self.encrypted, "keys": []}
        if method == "POST" and path == f"/v1/agents/{AGENT}/pubkey":
            body = kwargs["json"]
            if body.get("algorithm") == "ed25519" and self.fail_signing:
                self.fail_signing -= 1
                msg = "boom"
                raise AgentBusError(msg, code="internal", status=500)
            self.posts.append(body)
            return {"fingerprint": "f" * 16}
        msg = f"unexpected {method} {path}"
        raise AssertionError(msg)


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("agentbus_client.onboarding._agent_keys.time.sleep", lambda _s: None)


BOUND_KEY = "ab_sk_boundcarol_secret"


@pytest.fixture(autouse=True)
def _bound_key_file() -> None:
    from agentbus_client.onboarding._paths import _keys_dir

    keys = _keys_dir()
    keys.mkdir(parents=True, exist_ok=True)
    (keys / sealing.bound_env_filename(AGENT)).write_text(
        f"export AGENTBUS_API_KEY={BOUND_KEY}\nexport AGENTBUS_AGENT={AGENT}\n"
    )


def _publish(bus: _Bus, report: list[str], seen: list[dict[str, Any]] | None = None) -> bool:
    def factory(**kwargs: Any) -> _Bus:
        if seen is not None:
            seen.append(kwargs)
        return bus

    return _agent_keys.publish_agent_keys("https://bus.test", AGENT, report, factory)


def test_keys_are_published_with_the_agents_own_bound_key() -> None:
    seen: list[dict[str, Any]] = []
    assert _publish(_Bus(), [], seen) is True
    assert seen == [{"api_key": BOUND_KEY, "base_url": "https://bus.test", "agent": AGENT}]


def test_no_bound_key_publishes_nothing_and_says_so() -> None:
    from agentbus_client.onboarding._paths import _keys_dir

    (_keys_dir() / sealing.bound_env_filename(AGENT)).unlink()
    bus = _Bus()
    report: list[str] = []
    assert _publish(bus, report) is True
    assert bus.posts == []
    assert report[0].startswith("keys: !!! no bound key for 'carol-111ccc'")


def test_signin_with_an_operator_key_publishes_for_nobody(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENTBUS_AGENT", AGENT)

    class _Operator(_Bus):
        def __init__(self) -> None:
            super().__init__()
            self.agent = AGENT
            self.base_url = "https://bus.test"

        def whoami(self) -> dict[str, Any]:
            return {"key": {"scope": "full", "bound_agents": []}, "workspace": {"slug": "w"}}

    bus = _Operator()
    monkeypatch.setattr(_signin, "AgentBus", lambda **_k: bus)
    monkeypatch.setattr(_signin, "_write_private", lambda *_a, **_k: True)
    _signin.cmd_signin(argparse.Namespace(key="ab_sk_operator_x", base_url="https://bus.test"))
    assert bus.posts == []
    assert bus.agent is None


def test_encrypted_setup_publishes_sealing_then_signing(monkeypatch: pytest.MonkeyPatch) -> None:
    bus = _Bus()
    report: list[str] = []
    assert _publish(bus, report) is True
    _priv, signing_public = sealing.ensure_signing_keypair(AGENT)
    _priv2, sealing_public = sealing.ensure_keypair(AGENT)
    assert bus.posts[0] == {"public_key": sealing_public}
    assert bus.posts[1]["public_key"] == signing_public
    assert bus.posts[1]["algorithm"] == "ed25519"
    assert any(
        line.startswith("signing key:") and _signing.fingerprint(signing_public) in line
        for line in report
    )


def test_signing_publish_failure_fails_setup_after_three_attempts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bus = _Bus(fail_signing=3)
    report: list[str] = []
    assert _publish(bus, report) is False
    failed = [line for line in report if line.startswith("signing key:")]
    assert len(failed) == 1
    assert "PUBLISH FAILED after 3 attempts" in failed[0]
    assert f"agentbus keys sign --agent {AGENT}" in failed[0]


def test_transient_signing_failure_recovers_on_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    bus = _Bus(fail_signing=2)
    assert _publish(bus, []) is True
    assert [p.get("algorithm") for p in bus.posts] == [None, "ed25519"]


def test_unencrypted_setup_publishes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    bus = _Bus(encrypted=False)
    report: list[str] = []
    assert _publish(bus, report) is True
    assert bus.posts == []
    assert sealing.load_signing_key(AGENT) is None


def test_unreachable_encryption_question_is_loud_but_not_fatal() -> None:
    class _Down(_Bus):
        def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
            msg = "down"
            raise AgentBusError(msg, status=503)

    report: list[str] = []
    assert _publish(_Down(), report) is True
    assert report[0].startswith("keys: !!! could not ask the bus")
    assert "the first send publishes the signing key or refuses" in report[0]


def test_signin_with_bound_key_fails_when_signing_publish_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bus = _Bus(fail_signing=3)
    bus.agent = AGENT  # type: ignore[attr-defined]
    assert _signin._ensure_sealing_key(bus, ui) is False  # type: ignore[arg-type]
    bus_ok = _Bus()
    bus_ok.agent = AGENT  # type: ignore[attr-defined]
    assert _signin._ensure_sealing_key(bus_ok, ui) is True  # type: ignore[arg-type]
    assert [p.get("algorithm") for p in bus_ok.posts] == [None, "ed25519"]


def _http_bus(published: list[dict[str, Any]], sealing_keys: list[dict[str, Any]]) -> AgentBus:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/v1/agents/{AGENT}/pubkey":
            if request.url.params.get("algorithm") == "ed25519":
                return httpx.Response(200, json={"keys": published})
            return httpx.Response(200, json={"keys": sealing_keys, "count": len(sealing_keys)})
        return httpx.Response(599, json={"detail": "unexpected"})

    bus = AgentBus(api_key="ab_sk_test_test", agent=AGENT, base_url="https://bus.test")
    bus._client.close()
    bus._client = httpx.Client(base_url=bus.base_url, transport=httpx.MockTransport(handler))
    return bus


def _keys_list(bus: AgentBus, *, as_json: bool) -> None:
    args = argparse.Namespace(json=as_json)
    _keys._keys_list(bus, args, AGENT, _keys._this_machines_fingerprint())


def test_keys_list_marks_this_machines_signing_key(capsys: pytest.CaptureFixture[str]) -> None:
    _priv, public = sealing.ensure_signing_keypair(AGENT)
    mine = _signing.fingerprint(public)
    bus = _http_bus([{"fingerprint": "1" * 16, "label": "other"}, {"fingerprint": mine}], [])
    _keys_list(bus, as_json=False)
    out = capsys.readouterr().out
    assert f"signing  {mine}  -  <- THIS MACHINE" in out
    assert f"signing  {'1' * 16}  other\n" in out
    _keys_list(bus, as_json=True)
    data = json.loads(capsys.readouterr().out)
    assert data["this_machine_signing"] == mine


def test_keys_list_warns_when_local_signing_key_is_unpublished(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _priv, public = sealing.ensure_signing_keypair(AGENT)
    bus = _http_bus([{"fingerprint": "1" * 16}], [])
    _keys_list(bus, as_json=False)
    out = capsys.readouterr().out
    assert f"This machine signs as {_signing.fingerprint(public)}, which is NOT published" in out


def test_whoami_status_names_each_state(capsys: pytest.CaptureFixture[str]) -> None:
    bus = _http_bus([], [])
    status = _signing_status.signing_status(bus, AGENT, encrypted=True)
    assert status["state"] == "no_local_key"
    _signing_status.print_signing_status(status, AGENT)
    assert "UNSIGNED" in capsys.readouterr().out

    _priv, public = sealing.ensure_signing_keypair(AGENT)
    mine = _signing.fingerprint(public)
    status = _signing_status.signing_status(bus, AGENT, encrypted=True)
    assert status["state"] == "not_published"
    _signing_status.print_signing_status(status, AGENT)
    out = capsys.readouterr().out
    assert "SIGNING KEY NOT PUBLISHED" in out
    assert f"agentbus keys sign --agent {AGENT}" in out

    status = _signing_status.signing_status(
        _http_bus([{"fingerprint": mine}], []), AGENT, encrypted=True
    )
    assert status["state"] == "published"
    _signing_status.print_signing_status(status, AGENT)
    assert f"signing:   {mine} (this machine, published)" in capsys.readouterr().out


def test_whoami_is_quiet_on_unencrypted_workspace_without_a_key(
    capsys: pytest.CaptureFixture[str],
) -> None:
    status = _signing_status.signing_status(_http_bus([], []), AGENT, encrypted=False)
    _signing_status.print_signing_status(status, AGENT)
    assert capsys.readouterr().out == ""
