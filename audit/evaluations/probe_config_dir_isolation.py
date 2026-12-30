"""Falsifies: `AGENTBUS_CONFIG_DIR` isolates `_key_from_disk`, `_key_for_agent`, and
`rewake._config_dir` without leaking to `~/.config/agentbus` (#124)."""

from __future__ import annotations

import os
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "src"))
from agentbus_client import rewake
from agentbus_client.cli import _common
from agentbus_client.client.base import _key_from_disk


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        cfg = pathlib.Path(tmp) / "cfg"
        (cfg / "keys").mkdir(parents=True)
        (cfg / "keys" / "iso-probe.env").write_text("export AGENTBUS_API_KEY=ab_sk_iso_key\n")
        (cfg / "operator.env").write_text("export AGENTBUS_API_KEY=ab_sk_iso_op\n")

        old_cfg = os.environ.get("AGENTBUS_CONFIG_DIR")
        old_wake = os.environ.pop("AGENTBUS_WAKE_DIR", None)
        os.environ["AGENTBUS_CONFIG_DIR"] = str(cfg)
        try:
            if _key_from_disk("iso-probe") != "ab_sk_iso_key":
                print("FAIL: _key_from_disk ignored AGENTBUS_CONFIG_DIR")
                return 1
            if _key_from_disk(None) != "ab_sk_iso_op":
                print("FAIL: _key_from_disk(None) ignored AGENTBUS_CONFIG_DIR")
                return 1
            if _common._key_for_agent("iso-probe") != "ab_sk_iso_key":
                print("FAIL: _key_for_agent ignored AGENTBUS_CONFIG_DIR")
                return 1
            if rewake._config_dir() != cfg:
                print(f"FAIL: rewake._config_dir()={rewake._config_dir()}, want {cfg}")
                return 1
        finally:
            if old_cfg is None:
                os.environ.pop("AGENTBUS_CONFIG_DIR", None)
            else:
                os.environ["AGENTBUS_CONFIG_DIR"] = old_cfg
            if old_wake is not None:
                os.environ["AGENTBUS_WAKE_DIR"] = old_wake

    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
