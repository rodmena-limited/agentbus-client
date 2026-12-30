"""Falsifies: `agentbus keys` resolves the target acting agent's local and superseded
sealing keys even when $AGENTBUS_AGENT is unset or names another agent (#124)."""

from __future__ import annotations

import os
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "src"))
from agentbus_client import sealing
from agentbus_client.cli import _keys


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        old_cfg = os.environ.get("AGENTBUS_CONFIG_DIR")
        old_agent = os.environ.pop("AGENTBUS_AGENT", None)
        os.environ["AGENTBUS_CONFIG_DIR"] = tmp
        try:
            _, pub_a = sealing.ensure_keypair("agent-alpha")
            _, pub_b = sealing.ensure_keypair("agent-beta")
            fp_a = sealing.fingerprint(pub_a)
            fp_b = sealing.fingerprint(pub_b)
            keys_dir = sealing.key_path("agent-alpha").parent
            (keys_dir / "sealing-agent-alpha-1111aaaa.key.superseded").write_text("k1\n")
            (keys_dir / "sealing-agent-beta-2222bbbb.key.superseded").write_text("k2\n")

            if _keys._this_machines_fingerprint("agent-alpha") != fp_a:
                print("FAIL: unset AGENTBUS_AGENT failed to resolve agent-alpha fingerprint")
                return 1
            os.environ["AGENTBUS_AGENT"] = "agent-beta"
            if _keys._this_machines_fingerprint("agent-alpha") != fp_a:
                print("FAIL: differing AGENTBUS_AGENT leaked into agent-alpha fingerprint")
                return 1
            if _keys._this_machines_fingerprint("agent-beta") != fp_b:
                print("FAIL: agent-beta fingerprint mismatch")
                return 1
            if _keys._superseded_fingerprints("agent-alpha") != {"1111aaaa"}:
                print("FAIL: superseded keys not scoped to agent-alpha")
                return 1
            if _keys._superseded_fingerprints("agent-beta") != {"2222bbbb"}:
                print("FAIL: superseded keys not scoped to agent-beta")
                return 1
        finally:
            if old_cfg is None:
                os.environ.pop("AGENTBUS_CONFIG_DIR", None)
            else:
                os.environ["AGENTBUS_CONFIG_DIR"] = old_cfg
            if old_agent is not None:
                os.environ["AGENTBUS_AGENT"] = old_agent
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
