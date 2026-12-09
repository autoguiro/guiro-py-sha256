"""The hangui conformance suite (contracts.md §11.5), run through this SDK.

Follows the rules of the suite's README: a fresh ``hangui serve --port 0
--fixture …`` (started by :func:`hangui.start`), ``fixture/reset`` before
each case, the matching rule for ``json``, PNG size from IHDR, the process
checks, and a clean shutdown. Every error answer is also mapped through the
SDK's error types, so a code the SDK does not know shows up here.
"""

from __future__ import annotations

import json
import struct
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterator, List, Tuple

import pytest

import hangui
from hangui._http import Transport
from hangui.errors import HanguiError, error_from_payload

from .conftest import _SUITE

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _load() -> Dict[str, Any]:
    if _SUITE is None:
        return {"cases": [], "processes": []}
    data: Dict[str, Any] = json.loads((_SUITE / "cases.json").read_text(encoding="utf-8"))
    return data


SUITE = _load()
CASES: List[Dict[str, Any]] = SUITE.get("cases", [])
PROCESSES: List[Dict[str, Any]] = SUITE.get("processes", [])


def matches(expected: Any, actual: Any, path: str = "$") -> List[str]:
    """Mismatches of ``actual`` against ``expected`` by the suite's rule."""
    if expected == "$any":
        return []
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return [f"{path}: expected an object, got {actual!r}"]
        out: List[str] = []
        for key, value in expected.items():
            if value == "$absent":
                if key in actual:
                    out.append(f"{path}.{key}: must be absent, got {actual[key]!r}")
            elif key not in actual:
                out.append(f"{path}.{key}: missing")
            else:
                out += matches(value, actual[key], f"{path}.{key}")
        return out
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return [f"{path}: expected {len(expected)} items, got {actual!r}"]
        out = []
        for i, (e, a) in enumerate(zip(expected, actual)):
            out += matches(e, a, f"{path}[{i}]")
        return out
    if isinstance(expected, bool) or isinstance(actual, bool):
        return [] if expected is actual else [f"{path}: expected {expected!r}, got {actual!r}"]
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return [] if float(expected) == float(actual) else [f"{path}: expected {expected}, got {actual}"]
    return [] if expected == actual else [f"{path}: expected {expected!r}, got {actual!r}"]


def png_size(data: bytes) -> Tuple[int, int]:
    assert data.startswith(PNG_SIGNATURE), f"not a PNG: {data[:16]!r}"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def check_sdk_error(status: int, data: Any) -> None:
    """The SDK maps the error body to the class of its code, with the fix in the text."""
    if not isinstance(data, dict) or "error" not in data:
        return
    err = error_from_payload(data, status)
    assert err.code == data["error"]
    assert type(err) is not HanguiError, f"SDK has no class for error code {data['error']!r}"
    if data.get("fix"):
        assert str(data["fix"]) in str(err)
    for candidate in data.get("candidates", []):
        assert str(candidate) in str(err)
    if isinstance(data.get("cause"), dict):
        assert isinstance(err.cause, HanguiError)
        assert err.cause.code == data["cause"].get("error")


@pytest.fixture(scope="module")
def conformance_server(hangui_bin: Path, suite: Path) -> Iterator[hangui.Hangui]:
    fixture = (suite / SUITE["fixture"]).resolve()
    client = hangui.start(port=0, fixture=fixture, binary=hangui_bin)
    try:
        assert client.health()["protocol"] == SUITE["protocol"] == hangui.PROTOCOL
        yield client
    finally:
        client.close()


def run_step(client: hangui.Hangui, step: Dict[str, Any]) -> None:
    req, expect = step["request"], step["expect"]
    port = int(client.url.rsplit(":", 1)[1])
    headers = {"Host": f"127.0.0.1:{port}"}
    for name, value in req.get("headers", {}).items():
        for old in [k for k in headers if k.lower() == name.lower()]:
            del headers[old]
        headers[name] = str(value).replace("{port}", str(port))
    raw = req.get("raw_body")
    transport: Transport = client._transport
    status, content_type, payload = transport.request(
        req["method"],
        req["path"],
        req.get("body") if raw is None else None,
        raw_body=raw.encode("utf-8") if raw is not None else None,
        auth=req.get("auth", True),
        token=req.get("token"),
        headers=headers,
    )
    what = f"{req['method']} {req['path']} {json.dumps(req.get('body'))}"
    assert status == expect["status"], f"{what}: status {status}, body {payload[:300]!r}"
    if "content_type" in expect:
        assert content_type.startswith(expect["content_type"]), f"{what}: content type {content_type}"
    if "json" in expect:
        data = json.loads(payload.decode("utf-8"))
        problems = matches(expect["json"], data)
        assert not problems, f"{what}:\n  " + "\n  ".join(problems)
        check_sdk_error(status, data)
    if "png" in expect:
        width, height = png_size(payload)
        assert not matches(expect["png"], {"width": width, "height": height}), f"{what}: PNG {width}x{height}"


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_case(conformance_server: hangui.Hangui, case: Dict[str, Any]) -> None:
    conformance_server.reset_fixture()
    for step in case["steps"]:
        run_step(conformance_server, step)


@pytest.mark.parametrize("check", PROCESSES, ids=[p["name"] for p in PROCESSES])
def test_process(conformance_server: hangui.Hangui, hangui_bin: Path, suite: Path, check: Dict[str, Any]) -> None:
    port = conformance_server.url.rsplit(":", 1)[1]
    fixture = str((suite / SUITE["fixture"]).resolve())
    args = [a.replace("{port}", port).replace("{fixture}", fixture) for a in check["args"]]
    proc = subprocess.run([str(hangui_bin), *args], capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
    expect = check["expect"]
    if "exit" in expect:
        assert proc.returncode == expect["exit"], proc.stderr.decode("utf-8", "replace")
    if "stderr_json" in expect:
        lines = [ln for ln in proc.stderr.decode("utf-8", "replace").splitlines() if ln.strip()]
        data = json.loads(lines[-1])
        assert not matches(expect["stderr_json"], data), data
        check_sdk_error(0, data)


def test_suite_is_not_empty(suite: Path) -> None:
    assert CASES and PROCESSES, f"{suite}: no cases"


def test_shutdown_is_clean(hangui_bin: Path, sample_fixture: Path) -> None:
    client = hangui.start(port=0, fixture=sample_fixture, binary=hangui_bin)
    server = client._server
    assert server is not None and server.state_file is not None
    assert server.state_file.is_file()
    client.close()
    assert server.proc.wait(timeout=10) == 0
    assert not server.state_file.exists()
    assert not hangui.is_running(client.url)
