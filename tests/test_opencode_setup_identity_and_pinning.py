"""#122: opencode setup writes .agentbus/agent, pins/dedupes plugin, and tears down cleanly."""

from __future__ import annotations

import argparse
import io
import json
import shutil
import subprocess
from contextlib import redirect_stdout
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agentbus_client.onboarding import (
    _credentials,
    _identity,
    _opencode_plugin,
    _opencode_setup,
    _paths,
    _skill,
)

if TYPE_CHECKING:
    import pytest


def _init_git(repo: Path) -> None:
    assert subprocess.run(["git", "init", "-q"], cwd=repo, check=False).returncode == 0


def _stub_opencode_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    major: int | None,
    agent_name: str = "skill-harvester-0eb926",
) -> None:
    monkeypatch.setattr(_opencode_setup, "detect_opencode_major", lambda: major)
    monkeypatch.setattr(_opencode_setup, "_provision_project_agent", lambda a, r, h: agent_name)
    monkeypatch.setattr(_opencode_setup, "_agent_key", lambda name: f"ab_sk_{name}")
    monkeypatch.setattr(_opencode_setup, "publish_agent_keys", lambda b, n, r: True)
    monkeypatch.setattr(_opencode_setup, "doctor_credential_scope", lambda base_url=None: [])
    monkeypatch.setattr(_opencode_setup, "_install_opencode_skill", lambda base_url, report: None)


def _run_setup_opencode(base_url: str = "https://example.invalid") -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = _opencode_setup._setup_opencode(argparse.Namespace(base_url=base_url))
    return rc, buf.getvalue()


def test_setup_opencode_writes_worktree_identity_and_ignores_at_repo_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    sub = repo / "nested" / "dir"
    sub.mkdir(parents=True)
    _init_git(repo)
    monkeypatch.chdir(sub)
    monkeypatch.delenv("AGENTBUS_AGENT", raising=False)
    _stub_opencode_env(monkeypatch, major=1)

    rc, out = _run_setup_opencode()
    assert rc == 0
    assert (repo / ".agentbus" / "agent").read_text() == "skill-harvester-0eb926\n"
    assert (repo / "opencode.json").is_file()
    assert not (sub / "opencode.json").exists()
    gitignore = (repo / ".gitignore").read_text().splitlines()
    assert ".agentbus/" in gitignore
    assert "opencode.json" in gitignore
    assert _identity._session_identity() == "skill-harvester-0eb926"
    assert "opencode plugin @rodmena/agentbus-opencode@0.6.25" in out


def test_setup_opencode_pins_major_1_and_dedupes_existing_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git(repo)
    oc_path = repo / "opencode.json"
    oc_path.write_text(
        json.dumps(
            {
                "plugin": [
                    "foreign-first",
                    "@rodmena/agentbus-opencode@0.6.25",
                    "@rodmena/agentbus-opencode",
                    "@rodmena/agentbus-opencode@0.7.0",
                    "@rodmena/agentbus-opencode-extra@1.0.0",
                ]
            }
        )
    )
    monkeypatch.chdir(repo)
    _stub_opencode_env(monkeypatch, major=1)

    rc, out = _run_setup_opencode()
    assert rc == 0
    data = json.loads(oc_path.read_text())
    assert data["plugin"] == [
        "foreign-first",
        "@rodmena/agentbus-opencode@0.6.25",
        "@rodmena/agentbus-opencode-extra@1.0.0",
    ]
    assert "opencode plugin @rodmena/agentbus-opencode@0.6.25" in out


def test_setup_opencode_preserves_newer_same_major_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git(repo)
    oc_path = repo / "opencode.json"
    oc_path.write_text(
        json.dumps({"plugin": ["@rodmena/agentbus-opencode@0.6.26", "@rodmena/agentbus-opencode"]})
    )
    monkeypatch.chdir(repo)
    _stub_opencode_env(monkeypatch, major=1)

    rc, out = _run_setup_opencode()
    assert rc == 0
    assert json.loads(oc_path.read_text())["plugin"] == ["@rodmena/agentbus-opencode@0.6.26"]
    assert "opencode plugin @rodmena/agentbus-opencode@0.6.26" in out


def test_setup_opencode_pins_major_2_and_preserves_newer_0_7_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git(repo)
    oc_path = repo / "opencode.json"
    oc_path.write_text(json.dumps({"plugin": ["@rodmena/agentbus-opencode@0.6.25"]}))
    monkeypatch.chdir(repo)
    _stub_opencode_env(monkeypatch, major=2)

    rc, out = _run_setup_opencode()
    assert rc == 0
    assert json.loads(oc_path.read_text())["plugin"] == ["@rodmena/agentbus-opencode@0.7.0"]
    assert "opencode plugin @rodmena/agentbus-opencode@0.7.0" in out

    # Newer 0.7.x pin is preserved rather than downgraded.
    oc_path.write_text(json.dumps({"plugin": ["@rodmena/agentbus-opencode@0.7.1"]}))
    rc2, out2 = _run_setup_opencode()
    assert rc2 == 0
    assert json.loads(oc_path.read_text())["plugin"] == ["@rodmena/agentbus-opencode@0.7.1"]
    assert "opencode plugin @rodmena/agentbus-opencode@0.7.1" in out2


def test_setup_opencode_when_binary_missing_preserves_pin_or_warns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git(repo)
    oc_path = repo / "opencode.json"
    monkeypatch.chdir(repo)
    _stub_opencode_env(monkeypatch, major=None)

    # Without an existing pin: writes unpinned with an explicit warning.
    rc, out = _run_setup_opencode()
    assert rc == 0
    assert json.loads(oc_path.read_text())["plugin"] == ["@rodmena/agentbus-opencode"]
    assert "WARNING" in out
    assert "could not detect opencode version" in out

    # With an existing pin plus unpinned duplicate: preserves the pin without warning.
    oc_path.write_text(
        json.dumps({"plugin": ["@rodmena/agentbus-opencode@0.6.25", "@rodmena/agentbus-opencode"]})
    )
    rc2, out2 = _run_setup_opencode()
    assert rc2 == 0
    assert json.loads(oc_path.read_text())["plugin"] == ["@rodmena/agentbus-opencode@0.6.25"]
    assert "could not detect opencode version" not in out2


def test_detect_opencode_major_parses_versions_and_handles_absence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert _opencode_plugin.detect_opencode_major() is None

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/opencode")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 0, stdout="1.19.6\n", stderr=""),
    )
    assert _opencode_plugin.detect_opencode_major() == 1

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 0, stdout="opencode 2.5.1\n", stderr=""),
    )
    assert _opencode_plugin.detect_opencode_major() == 2

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 0, stdout="dev-build\n", stderr=""),
    )
    assert _opencode_plugin.detect_opencode_major() is None


def test_teardown_cleans_opencode_only_project_keys_and_agy_opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git(repo)
    cfg = tmp_path / "cfg"
    keys = cfg / "keys"
    keys.mkdir(parents=True)
    (keys / "alpha-0eb926.env").write_text("export AGENTBUS_API_KEY=ab_sk_alpha\n")
    monkeypatch.setenv("AGENTBUS_CONFIG_DIR", str(cfg))
    monkeypatch.chdir(repo)
    _stub_opencode_env(monkeypatch, major=1, agent_name="alpha-0eb926")

    assert _run_setup_opencode()[0] == 0
    _paths.agy_mark_wired(repo)
    assert _paths.agy_is_wired(repo) is True

    # Teardown on opencode-only project deletes empty opencode.json, purges key, unmarks agy.
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = _opencode_setup.cmd_teardown(argparse.Namespace(purge_key=True, machine=False))
    assert rc == 0
    assert not (repo / ".agentbus").exists()
    assert not (repo / "opencode.json").exists()
    assert not (keys / "alpha-0eb926.env").exists()
    assert _paths.agy_is_wired(repo) is False


def test_teardown_preserves_foreign_opencode_entries_and_cleans_v2_shapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git(repo)
    oc_path = repo / "opencode.json"
    oc_path.write_text(
        json.dumps(
            {
                "theme": "dark",
                "mcp": {
                    "foreign": {"type": "local"},
                    "agentbus": {"type": "remote"},
                    "servers": {
                        "agentbus": {"type": "remote"},
                        "other": {"type": "local"},
                    },
                },
                "plugin": ["other-plugin", "@rodmena/agentbus-opencode@0.6.25"],
                "plugins": ["@rodmena/agentbus-opencode@0.7.0"],
            }
        )
    )
    monkeypatch.chdir(repo)
    monkeypatch.setenv("AGENTBUS_CONFIG_DIR", str(tmp_path / "cfg"))

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = _opencode_setup.cmd_teardown(argparse.Namespace(purge_key=False, machine=False))
    assert rc == 0
    assert oc_path.is_file()
    remaining = json.loads(oc_path.read_text())
    assert remaining == {
        "theme": "dark",
        "mcp": {"foreign": {"type": "local"}, "servers": {"other": {"type": "local"}}},
        "plugin": ["other-plugin"],
    }


def test_v1_and_v2_opencode_mcp_detected_by_skill_and_credential_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    v1 = tmp_path / "v1.json"
    v1.write_text(
        json.dumps({"mcp": {"agentbus": {"headers": {"Authorization": "Bearer ab_sk_1"}}}})
    )
    v2 = tmp_path / "v2.json"
    v2.write_text(
        json.dumps(
            {"mcp": {"servers": {"agentbus": {"headers": {"Authorization": "Bearer ab_sk_2"}}}}}
        )
    )
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"mcp": {"servers": {"other": {}}}}))

    assert _skill._declares_opencode_mcp(v1) is True
    assert _skill._declares_opencode_mcp(v2) is True
    assert _skill._declares_opencode_mcp(empty) is False

    # Exercise doctor_credential_scope V2 opencode fallback reading.
    home = tmp_path / "home"
    oc_dir = home / ".config" / "opencode"
    oc_dir.mkdir(parents=True)
    (oc_dir / "opencode.json").write_text(v2.read_text())
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    seen: list[str] = []

    def fake_scope(bearer: str, base_url: Any = None) -> str:
        seen.append(bearer)
        return "full"

    monkeypatch.setattr(_credentials, "_scope_of_bearer", fake_scope)
    lines: list[str] = []
    _credentials._report_opencode_fallback(lines, base_url=None)
    assert seen == ["Bearer ab_sk_2"]
    assert any("FINDING" in ln and "opencode.json" in ln for ln in lines)
