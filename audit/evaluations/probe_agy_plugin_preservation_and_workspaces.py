"""Falsifies: `setup agy` preserves full `agy-agentbus-plugin`, removes duplicate legacy
hooks, and `_antigravity._agent_for` scans `cwd` and all `workspacePaths` (#124)."""

from __future__ import annotations

import argparse
import io
import json
import os
import pathlib
import sys
import tempfile
from contextlib import ExitStack, redirect_stdout
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "src"))
from agentbus_client.hooks import _antigravity
from agentbus_client.onboarding import _agy_setup, _doctor_agy, _paths


def _seed_full_plugin(plugin: pathlib.Path) -> dict[str, str]:
    (plugin / "scripts").mkdir(parents=True)
    (plugin / "scripts" / "hook.mjs").write_text(
        'process.stdout.write(JSON.stringify({decision:"stop"}));\n'
    )
    manifest = {"name": "agentbus", "version": "1.2.3", "author": "rodmena"}
    (plugin / "plugin.json").write_text(json.dumps(manifest))
    (plugin / "hooks.json").write_text(
        json.dumps(
            {
                "agentbus": {
                    "Stop": [{"type": "command", "command": "node ./scripts/hook.mjs stop"}]
                },
                "agentbus-wake": {
                    "Stop": [{"type": "command", "command": "/bin/agentbus-hook agy-stop"}]
                },
            }
        )
    )
    return manifest


def _verify(repo: pathlib.Path, other: pathlib.Path, plugin: pathlib.Path) -> str | None:
    manifest = _seed_full_plugin(plugin)
    with redirect_stdout(io.StringIO()):
        rc = _agy_setup._setup_agy(argparse.Namespace(base_url="https://example.invalid"))
    if rc != 0:
        return f"_setup_agy returned {rc}"
    if json.loads((plugin / "plugin.json").read_text()) != manifest:
        return "plugin.json was clobbered"
    hooks = json.loads((plugin / "hooks.json").read_text())
    if list(hooks.keys()) != ["agentbus"]:
        return f"duplicate legacy hooks not removed: {list(hooks.keys())}"
    resolved = _antigravity._agent_for({"workspacePaths": [str(other), str(repo)]})
    if resolved != "probe-agy":
        return f"workspacePaths[1] resolved {resolved!r}, want 'probe-agy'"
    with redirect_stdout(io.StringIO()):
        drc = _doctor_agy.doctor_wake_agy("probe-agy", repo)
    if drc != 0:
        return f"doctor_wake_agy returned {drc}"
    return None


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        base = pathlib.Path(tmp)
        repo = base / "repo"
        other = base / "other"
        (repo / ".git").mkdir(parents=True)
        other.mkdir()
        old_cwd = pathlib.Path.cwd()
        env_patch = {
            "AGENTBUS_CONFIG_DIR": str(base / "cfg"),
            "AGY_CONFIG_HOME": str(base / "gemini"),
        }
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, env_patch))
            stack.enter_context(
                patch.object(_agy_setup, "_provision_project_agent", lambda a, r, h: "probe-agy")
            )
            stack.enter_context(
                patch.object(_agy_setup, "doctor_credential_scope", lambda base_url=None: [])
            )
            stack.enter_context(patch.object(_agy_setup, "_skill_note", lambda b: "skill: ok"))
            stack.enter_context(
                patch.object(_agy_setup, "_publish_sealing_key", lambda b, n, r: True)
            )
            os.chdir(repo)
            try:
                err = _verify(repo, other, _paths.agy_plugin_dir())
            finally:
                os.chdir(old_cwd)
        if err:
            print(f"FAIL: {err}")
            return 1

    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
