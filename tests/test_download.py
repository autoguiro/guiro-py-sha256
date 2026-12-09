"""Finding and downloading the binary (contracts.md §11.6), against a fake release.

As §11.5 asks: a local HTTP server stands in for the release
(``HANGUI_DOWNLOAD_URL``), ``PATH`` is empty, the cache is a temporary
folder, and the sha256 table is replaced in Python (not by an environment
variable). The served file is the real hangui binary, gzipped, so the
downloaded binary is also started.
"""

from __future__ import annotations

import gzip
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, Iterator, List

import pytest

import hangui
from hangui import _binary, _checksums
from hangui._version import __version__

KEY = _binary.platform_key()
EXE = ".exe" if sys.platform == "win32" else ""


class FakeRelease:
    """``<base>/v<version>/hangui-<version>-<os>-<arch>.gz`` over HTTP; counts the downloads."""

    def __init__(self, payload: bytes, delay_s: float = 0.0) -> None:
        self.payload = payload
        self.delay_s = delay_s
        self.hits: List[str] = []
        release = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                release.hits.append(self.path)
                if self.path != f"/v{__version__}/hangui-{__version__}-{KEY}.gz":
                    self.send_error(404)
                    return
                time.sleep(release.delay_s)
                self.send_response(200)
                self.send_header("Content-Type", "application/gzip")
                self.send_header("Content-Length", str(len(release.payload)))
                self.end_headers()
                self.wfile.write(release.payload)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture(scope="module")
def binary_bytes(hangui_bin: Path) -> bytes:
    return hangui_bin.read_bytes()


@pytest.fixture
def release(binary_bytes: bytes) -> Iterator[FakeRelease]:
    fake = FakeRelease(gzip.compress(binary_bytes, compresslevel=1))
    try:
        yield fake
    finally:
        fake.close()


@pytest.fixture
def env(release: FakeRelease, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, binary_bytes: bytes) -> Dict[str, str]:
    """Environment of a clean machine plus the embedded sum of the served binary."""
    monkeypatch.setitem(_checksums.SHA256, KEY, hashlib.sha256(binary_bytes).hexdigest())
    monkeypatch.setattr(_binary, "_announced", set())
    return {
        "HANGUI_DOWNLOAD_URL": release.url,
        "PATH": "",
        "HANGUI_CACHE_DIR": str(tmp_path / "cache"),
    }


def cached(tmp_path: Path) -> Path:
    return tmp_path / "cache" / "hangui" / __version__ / f"hangui{EXE}"


def test_download_unpack_run_then_cache(
    env: Dict[str, str], release: FakeRelease, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = hangui.ensure_binary(environ=env)
    assert path == cached(tmp_path)
    assert len(release.hits) == 1

    err = capsys.readouterr().err.splitlines()
    assert err[0] == f"hangui: binary not found (HANGUI_BIN, PATH, cache) — downloading {__version__} for {KEY}"
    assert err[1] == f"hangui: {release.url}/v{__version__}/hangui-{__version__}-{KEY}.gz"
    assert err[2] == f"hangui:   -> {path}"
    assert err[3].startswith("hangui: ") and "MB, sha256 ok, ready in" in err[3]

    out = subprocess.run([str(path), "version", "--format", "json"], capture_output=True, timeout=30, check=True)
    assert json.loads(out.stdout)["protocol"] == hangui.PROTOCOL

    # Second call: from the cache, no network.
    _binary._announced.clear()
    assert hangui.ensure_binary(environ=env) == path
    assert len(release.hits) == 1
    assert capsys.readouterr().err.strip() == f"hangui: using {path} ({__version__})"
    assert not [p for p in path.parent.iterdir() if p.name.endswith(".part")]


def test_bad_checksum_caches_nothing(env: Dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(_checksums.SHA256, KEY, "0" * 64)
    with pytest.raises(hangui.DownloadFailed) as err:
        hangui.ensure_binary(environ=env)
    assert "sha256 mismatch" in str(err.value)
    folder = cached(tmp_path).parent
    assert [p.name for p in folder.iterdir()] == [".lock"]


def test_download_disabled(env: Dict[str, str], release: FakeRelease) -> None:
    for value in ("0", "false"):
        with pytest.raises(hangui.BinaryNotFound) as err:
            hangui.ensure_binary(environ={**env, "HANGUI_DOWNLOAD": value})
        assert err.value.fix is not None
        assert f"{release.url}/v{__version__}/" in err.value.fix and "HANGUI_BIN" in err.value.fix
    assert release.hits == []


def test_http_error_is_download_failed(env: Dict[str, str], release: FakeRelease) -> None:
    with pytest.raises(hangui.DownloadFailed) as err:
        hangui.ensure_binary(environ={**env, "HANGUI_DOWNLOAD_URL": release.url + "/elsewhere"})
    assert "HTTP 404" in str(err.value)
    assert err.value.cause is not None


def test_no_build_for_this_platform(env: Dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_checksums, "SHA256", {"plan9-mips": "0" * 64})
    with pytest.raises(hangui.BinaryNotFound) as err:
        hangui.ensure_binary(environ=env)
    assert "available: plan9-mips" in str(err.value)


def test_explicit_binary_is_never_replaced(env: Dict[str, str], release: FakeRelease, tmp_path: Path) -> None:
    with pytest.raises(hangui.BinaryNotFound):
        hangui.ensure_binary(environ={**env, "HANGUI_BIN": str(tmp_path / "missing")})
    with pytest.raises(hangui.BinaryNotFound):
        hangui.ensure_binary(tmp_path / "missing", environ=env)
    assert release.hits == []


def test_path_with_same_protocol_is_used(
    env: Dict[str, str], release: FakeRelease, tmp_path: Path, hangui_bin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    shutil.copy2(hangui_bin, bindir / f"hangui{EXE}")
    path = hangui.ensure_binary(environ={**env, "PATH": str(bindir)})
    assert path.parent == bindir
    assert release.hits == []
    assert capsys.readouterr().err.startswith(f"hangui: using {path} (")


@pytest.mark.skipif(sys.platform == "win32", reason="a shell script stands in for an old hangui")
def test_path_with_other_protocol_is_skipped(
    env: Dict[str, str], release: FakeRelease, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    old = bindir / "hangui"
    old.write_text('#!/bin/sh\necho \'{"name":"hangui","version":"0.0.1","protocol":0}\'\n')
    old.chmod(0o755)
    path = hangui.ensure_binary(environ={**env, "PATH": str(bindir)})
    assert path == cached(tmp_path)
    err = capsys.readouterr().err
    assert f"hangui: {old} is 0.0.1 (protocol 0)" in err
    assert len(release.hits) == 1


def test_start_downloads_and_serves(
    env: Dict[str, str], release: FakeRelease, monkeypatch: pytest.MonkeyPatch, sample_fixture: Path
) -> None:
    monkeypatch.delenv("HANGUI_BIN", raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    with hangui.start(0, fixture=sample_fixture) as client:
        assert client.owns_server
        assert client.apps()[0]["name"] == "sample-app"
    assert len(release.hits) == 1


_WORKER = """
import json, os, sys
import hangui
from hangui import _checksums
_checksums.SHA256[sys.argv[1]] = sys.argv[2]
print(hangui.ensure_binary())
"""


def test_two_processes_download_once(
    env: Dict[str, str], release: FakeRelease, tmp_path: Path, binary_bytes: bytes
) -> None:
    release.delay_s = 1.0  # keep the first download open while the second asks
    child_env = {**os.environ, **env}
    child_env.pop("HANGUI_BIN", None)
    sha = hashlib.sha256(binary_bytes).hexdigest()
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", _WORKER, KEY, sha],
            env=child_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(tmp_path),
        )
        for _ in range(2)
    ]
    results = [p.communicate(timeout=120) for p in procs]
    for p, (out, err) in zip(procs, results):
        assert p.returncode == 0, err.decode("utf-8", "replace")
        assert Path(out.decode().strip()) == cached(tmp_path)
    assert len(release.hits) == 1
    stderr = b"".join(err for _, err in results).decode("utf-8", "replace")  # child stderr: locale encoding
    assert stderr.count("binary not found") == 1
    assert "another process is downloading" in stderr
