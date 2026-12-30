"""Falsifies: `agentbus setup opencode` writes `.agentbus/agent`, pins/dedupes plugin
entries by detected opencode major, and `teardown` cleans an opencode-only project (#122)."""

from __future__ import annotations

import argparse
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
from contextlib import ExitStack, redirect_stdout
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "src"))
from agentbus_client.onboarding import _identity, _opencode_setup


def _check_setup(root: pathlib.Path, oc_path: pathlib.Path) -> str | None:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = _opencode_setup._setup_opencode(argparse.Namespace(base_url="https://example.invalid"))
    if rc != 0:
        return f"_setup_opencode returned {rc}"
    if (root / ".agentbus" / "agent").read_text().strip() != "probe-opencode":
        return ".agentbus/agent not written at repo root"
    if _identity._session_identity() != "probe-opencode":
        return "_session_identity did not resolve opencode agent"
    data = json.loads(oc_path.read_text())
    if data.get("plugin") != ["other-plugin", "@rodmena/agentbus-opencode@0.6.25"]:
        return f"plugin array not normalized/deduped: {data.get('plugin')}"
    if "opencode plugin @rodmena/agentbus-opencode@0.6.25" not in buf.getvalue():
        return "next-step output did not print pinned plugin specifier"
    return None


def _check_teardown(root: pathlib.Path, oc_path: pathlib.Path, cfg: pathlib.Path) -> str | None:
    with redirect_stdout(io.StringIO()):
        trc = _opencode_setup.cmd_teardown(argparse.Namespace(purge_key=True, machine=False))
    if trc != 0 or (root / ".agentbus").exists():
        return "teardown did not remove .agentbus"
    if (cfg / "keys" / "probe-opencode.env").exists():
        return "teardown --purge-key did not purge opencode agent key"
    remaining = json.loads(oc_path.read_text())
    if remaining != {"plugin": ["other-plugin"]}:
        return f"teardown left unexpected opencode.json content: {remaining}"
    return None


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp) / "repo"
        sub = root / "sub"
        sub.mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        cfg = pathlib.Path(tmp) / "cfg"
        (cfg / "keys").mkdir(parents=True)
        (cfg / "keys" / "probe-opencode.env").write_text("export AGENTBUS_API_KEY=ab_sk_probe\n")
        oc_path = root / "opencode.json"
        oc_path.write_text(
            json.dumps(
                {
                    "plugin": [
                        "other-plugin",
                        "@rodmena/agentbus-opencode@0.6.25",
                        "@rodmena/agentbus-opencode",
                    ]
                }
            )
        )

        old_cwd = pathlib.Path.cwd()
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, {"AGENTBUS_CONFIG_DIR": str(cfg)}))
            stack.enter_context(patch.object(_opencode_setup, "detect_opencode_major", lambda: 1))
            stack.enter_context(
                patch.object(
                    _opencode_setup, "_provision_project_agent", lambda a, r, h: "probe-opencode"
                )
            )
            stack.enter_context(
                patch.object(_opencode_setup, "publish_agent_keys", lambda *a, **k: True)
            )
            stack.enter_context(
                patch.object(_opencode_setup, "doctor_credential_scope", lambda base_url=None: [])
            )
            stack.enter_context(
                patch.object(_opencode_setup, "_install_opencode_skill", lambda b, r: None)
            )
            os.environ.pop("AGENTBUS_AGENT", None)
            os.chdir(sub)
            try:
                err = _check_setup(root, oc_path) or _check_teardown(root, oc_path, cfg)
            finally:
                os.chdir(old_cwd)
        if err:
            print(f"FAIL: {err}")
            return 1

    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
