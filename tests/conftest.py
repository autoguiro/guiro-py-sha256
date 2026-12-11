"""Shared test setup.

Tests that need a real server use the guiro binary from ``GUIRO_BIN`` and
the conformance suite from ``GUIRO_CONFORMANCE`` (the unpacked release
archive ``guiro-conformance-<version>`` or the ``.tar.gz`` itself). Without
them those tests are skipped; CI always sets both (contracts.md §11.5).
"""

from __future__ import annotations

import os
import tarfile
import tempfile
from pathlib import Path
from typing import Iterator, Optional

import pytest

import guiro

pytest_plugins = ["pytester"]


def find_suite() -> Optional[Path]:
    """The unpacked conformance suite, or None."""
    raw = os.environ.get("GUIRO_CONFORMANCE", "").strip()
    if not raw:
        return None
    path = Path(raw)
    if path.is_dir():
        if (path / "cases.json").is_file():
            return path
        found = sorted(path.glob("guiro-conformance-*/cases.json"))
        return found[-1].parent if found else None
    if path.is_file() and path.name.endswith(".tar.gz"):
        target = Path(tempfile.mkdtemp(prefix="guiro-conformance-"))
        with tarfile.open(path) as archive:
            for member in archive.getmembers():  # no absolute or parent paths
                if member.name.startswith(("/", "\\")) or ".." in Path(member.name).parts:
                    raise RuntimeError(f"{path}: unsafe member {member.name}")
            if hasattr(tarfile, "data_filter"):
                archive.extractall(target, filter="data")
            else:  # Python before 3.9.17: members checked above
                archive.extractall(target)
        found = sorted(target.glob("guiro-conformance-*/cases.json"))
        return found[-1].parent if found else None
    return None


_SUITE = find_suite()


@pytest.fixture(scope="session")
def suite() -> Path:
    if _SUITE is None:
        pytest.skip("GUIRO_CONFORMANCE is not set (the unpacked guiro-conformance-<version>)")
    return _SUITE


@pytest.fixture(scope="session")
def guiro_bin() -> Path:
    raw = os.environ.get("GUIRO_BIN", "").strip()
    if not raw or not Path(raw).is_file():
        pytest.skip("GUIRO_BIN is not set to a guiro binary")
    return Path(raw).resolve()


@pytest.fixture(scope="session")
def sample_fixture(suite: Path) -> Path:
    return (suite / "fixtures" / "sample-app.json").resolve()


@pytest.fixture(scope="session")
def server(guiro_bin: Path, sample_fixture: Path) -> Iterator[guiro.Guiro]:
    """An own ``guiro serve --fixture sample-app.json`` for the session."""
    with guiro.start(port=0, fixture=sample_fixture, binary=guiro_bin) as client:
        yield client


@pytest.fixture
def client(server: guiro.Guiro) -> guiro.Guiro:
    """The session server with its recorded tree reset."""
    server.reset_fixture()
    return server
