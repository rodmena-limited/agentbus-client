"""#108 (SPECS/0108): setup omo never writes over a pinned file that differs.

Reported by agentbus-8dc08d: with index.ts absent, extension_state answered
MISSING without looking at package.json, and install_extension then wrote over
a locally changed package.json with no WARNING.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any

import pytest

from agentbus_client import _omo
from agentbus_client.onboarding import _doctor_omo, _omo_extension

if TYPE_CHECKING:
    from pathlib import Path

FILES = {"index.ts": b"export default function () {}\n" * 20, "package.json": b'{"name":"x"}\n'}
LOCAL = b'{"name":"x","private":true}\n'


@pytest.fixture
def fetched(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    digests = {name: hashlib.sha256(data).hexdigest() for name, data in FILES.items()}
    monkeypatch.setattr(_omo_extension, "EXTENSION_FILES", digests)
    return []


def _fetch(log: list[str]) -> Any:
    def fetch(url: str) -> bytes:
        log.append(url)
        return FILES[url.rsplit("/", 1)[1]]

    return fetch


def _dir_with(files: dict[str, bytes]) -> Path:
    directory = _omo.omo_extension_dir()
    directory.mkdir(parents=True)
    for name, data in files.items():
        (directory / name).write_bytes(data)
    return directory


def test_a_changed_package_json_without_index_ts_is_left_alone(fetched: list[str]) -> None:
    directory = _dir_with({"package.json": LOCAL})
    report: list[str] = []
    assert _omo_extension.install_extension(report, fetch=_fetch(fetched)) is True
    assert (directory / "package.json").read_bytes() == LOCAL
    assert not (directory / "index.ts").exists()
    assert fetched == []
    assert "WARNING, NOT replaced" in report[0]
    assert "index.ts, package.json" in report[0]


def test_a_pinned_package_json_alone_is_also_left_alone(fetched: list[str]) -> None:
    directory = _dir_with({"package.json": FILES["package.json"]})
    assert _omo_extension.extension_state(directory) == (_omo_extension.DIFFERS, ["index.ts"])
    report: list[str] = []
    assert _omo_extension.install_extension(report, fetch=_fetch(fetched)) is True
    assert fetched == []
    assert not (directory / "index.ts").exists()


def test_an_empty_directory_is_missing_and_gets_installed(fetched: list[str]) -> None:
    directory = _dir_with({})
    assert _omo_extension.extension_state(directory) == (_omo_extension.MISSING, [])
    report: list[str] = []
    assert _omo_extension.install_extension(report, fetch=_fetch(fetched)) is True
    assert len(fetched) == 2
    assert {n: (directory / n).read_bytes() for n in FILES} == FILES


def test_a_full_pinned_install_stays_pinned(fetched: list[str]) -> None:
    directory = _dir_with(FILES)
    assert _omo_extension.extension_state(directory) == (_omo_extension.PINNED, [])


def test_doctor_reports_the_package_json_only_directory(
    fetched: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    directory = _dir_with({"package.json": LOCAL})
    assert _doctor_omo.doctor_wake_omo("omo-0a1b2c") is None
    out = capsys.readouterr().out
    assert f"[!!] omo extension: {directory} differs from 166de8c (index.ts, package.json)" in out
