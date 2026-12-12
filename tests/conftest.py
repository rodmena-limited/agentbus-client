"""Standalone-repo test fixtures.

Isolates every test in its own $HOME so state files written by the client
(the fast-fail circuit's gate-degraded record, sealing keys, watch cursors,
identity claims) cannot leak between tests. The main agentbus repo's suite
happens to run in an order where this hasn't bitten; the extracted repo has
a different test set + order and needs the explicit isolation.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import sys
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from pathlib import Path

os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
sys.dont_write_bytecode = True


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Every test gets its own HOME so ~/.config/agentbus/ is clean.

    Applied autouse because ANY test that constructs an AgentBus, calls a hook,
    or writes a state file MUST NOT inherit the previous test's residue —
    especially the gate-degraded-<agent>.json which the SEV-1-C fast-fail
    circuit reads on every pre_tool_use call.
    """
    monkeypatch.setenv("HOME", str(tmp_path))
    # Some code paths honor AGENTBUS_CONFIG_DIR directly; also isolate that.
    monkeypatch.setenv("AGENTBUS_CONFIG_DIR", str(tmp_path / ".config" / "agentbus"))
    # Undo any inherited AGENTBUS_* keys that would poison a fresh test.
    for k in ("AGENTBUS_API_KEY", "AGENTBUS_AGENT", "AGENTBUS_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


def _off_host(address: object) -> str | None:
    if not isinstance(address, tuple) or not address:
        return None
    host = str(address[0])
    try:
        if ipaddress.ip_address(host.split("%", 1)[0]).is_loopback:
            return None
    except ValueError:
        if host == "localhost":
            return None
    return f"{host}:{address[1] if len(address) > 1 else '?'}"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "live_network: the test may open connections beyond the loopback interface"
    )


@pytest.fixture(autouse=True)
def _no_network_off_loopback(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Any:
    path = str(request.node.path)
    if f"{os.sep}integration{os.sep}" in path or request.node.get_closest_marker("live_network"):
        yield
        return
    attempts: list[str] = []
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def _connect(sock: socket.socket, address: Any) -> Any:
        target = _off_host(address)
        if target is not None:
            attempts.append(target)
            msg = f"unit test opened a connection to {target}"
            raise ConnectionRefusedError(msg)
        return real_connect(sock, address)

    def _connect_ex(sock: socket.socket, address: Any) -> Any:
        target = _off_host(address)
        if target is not None:
            attempts.append(target)
            return 111
        return real_connect_ex(sock, address)

    real_getaddrinfo = socket.getaddrinfo

    def _getaddrinfo(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        name = host.decode() if isinstance(host, bytes) else host
        if name is not None and _off_host((name, port)):
            attempts.append(f"{name}:{port}")
            msg = f"unit test resolved {name}"
            raise socket.gaierror(socket.EAI_NONAME, msg)
        return real_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", _getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", _connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _connect_ex)
    yield
    if attempts:
        pytest.fail(
            f"unit test reached the network off loopback: {sorted(set(attempts))}; "
            "stub the client or mark the test live_network",
            pytrace=False,
        )
