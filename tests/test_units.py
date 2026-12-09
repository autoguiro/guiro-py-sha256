"""Unit tests without a server: settings (contracts.md §11.1), errors (§11.4), checksums."""

from __future__ import annotations

import json
import pickle
import re
import sys
from pathlib import Path
from typing import Dict

import pytest

import hangui
from hangui import _checksums, _settings
from hangui.errors import HanguiError, error_from_payload

ROOT = Path(__file__).resolve().parent.parent


# -- settings ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "port", "env", "expected"),
    [
        (None, None, {}, "http://127.0.0.1:7357"),
        (None, None, {"HANGUI_PORT": "9000"}, "http://127.0.0.1:9000"),
        (None, None, {"HANGUI_URL": "http://10.0.0.5:1234/", "HANGUI_PORT": "9000"}, "http://10.0.0.5:1234"),
        (None, 8000, {"HANGUI_URL": "http://10.0.0.5:1234"}, "http://127.0.0.1:8000"),
        ("http://h:1/", 8000, {"HANGUI_URL": "http://x:2"}, "http://h:1"),
        (None, 0, {}, "http://127.0.0.1:0"),
    ],
)
def test_url_order(url: str, port: int, env: Dict[str, str], expected: str) -> None:
    assert _settings.resolve_url(url, port, env) == expected


def test_bad_port_env() -> None:
    with pytest.raises(hangui.UsageError):
        _settings.resolve_url(None, None, {"HANGUI_PORT": "seven"})


def test_timeout_order() -> None:
    assert _settings.resolve_timeout(None, {}) == 5000
    assert _settings.resolve_timeout(None, {"HANGUI_TIMEOUT_MS": "750"}) == 750
    assert _settings.resolve_timeout(100, {"HANGUI_TIMEOUT_MS": "750"}) == 100
    with pytest.raises(hangui.UsageError):
        _settings.resolve_timeout(None, {"HANGUI_TIMEOUT_MS": "soon"})
    assert _settings.start_timeout_ms({}) == 10000
    assert _settings.download_timeout_ms({}) == 120000


def test_token_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    state = _settings.state_file(7400)
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"token": "from-file", "port": 7400}))
    url = "http://127.0.0.1:7400"
    assert _settings.resolve_token("arg", url, {"HANGUI_TOKEN": "env"}) == "arg"
    assert _settings.resolve_token(None, url, {"HANGUI_TOKEN": "env"}) == "env"
    assert _settings.resolve_token(None, url) == "from-file"
    assert _settings.resolve_token(None, "http://10.1.1.1:7400") is None  # state file: loopback only
    assert _settings.resolve_token(None, "http://127.0.0.1:7401") is None


def test_state_dir_layout(tmp_path: Path) -> None:
    if sys.platform == "win32":
        assert _settings.state_dir({"LOCALAPPDATA": str(tmp_path)}) == tmp_path / "hangui" / "run"
    else:
        assert _settings.state_dir({"XDG_RUNTIME_DIR": str(tmp_path)}) == tmp_path / "hangui"
        assert _settings.state_dir({"TMPDIR": str(tmp_path)}).name.startswith("hangui-")


def test_cache_dir(tmp_path: Path) -> None:
    assert _settings.cache_base({"HANGUI_CACHE_DIR": str(tmp_path)}) == tmp_path
    if sys.platform.startswith("linux"):
        assert _settings.cache_base({"XDG_CACHE_HOME": str(tmp_path)}) == tmp_path
    assert _settings.download_allowed({}) is True
    assert _settings.download_allowed({"HANGUI_DOWNLOAD": "0"}) is False
    assert _settings.download_allowed({"HANGUI_DOWNLOAD": "FALSE"}) is False


def test_loopback() -> None:
    assert _settings.is_loopback("http://127.0.0.1:1")
    assert _settings.is_loopback("http://localhost:1")
    assert not _settings.is_loopback("http://192.168.1.2:1")
    assert _settings.url_port("http://127.0.0.1:7357") == 7357


def test_is_running_never_raises() -> None:
    assert hangui.is_running("http://127.0.0.1:1") is False
    assert hangui.is_running("not a url") is False


# -- errors ------------------------------------------------------------------

_CODES = {
    "internal": hangui.InternalError,
    "usage": hangui.UsageError,
    "not_found": hangui.NotFound,
    "ambiguous": hangui.Ambiguous,
    "unsupported": hangui.Unsupported,
    "permission_denied": hangui.PermissionDenied,
    "timeout": hangui.Timeout,
    "stale": hangui.Stale,
    "disabled": hangui.Disabled,
    "port_in_use": hangui.PortInUse,
    "forbidden": hangui.Forbidden,
    "not_running": hangui.NotRunning,
    "protocol_mismatch": hangui.ProtocolMismatch,
    "server_start_failed": hangui.ServerStartFailed,
    "binary_not_found": hangui.BinaryNotFound,
    "download_failed": hangui.DownloadFailed,
}


@pytest.mark.parametrize(("code", "cls"), list(_CODES.items()))
def test_every_code_has_a_class(code: str, cls: type) -> None:
    err = error_from_payload({"error": code, "message": "m"})
    assert type(err) is cls
    assert err.code == code
    assert isinstance(err, HanguiError)


def test_unknown_code_stays_base_type() -> None:
    err = error_from_payload({"error": "brand_new", "message": "from a newer server"}, 418)
    assert type(err) is HanguiError
    assert err.code == "brand_new" and err.status == 418


def test_text_carries_fix_candidates_cause() -> None:
    err = error_from_payload(
        {
            "error": "timeout",
            "message": "waited 300 ms",
            "fix": "wait longer",
            "cause": {"error": "ambiguous", "message": "3 matches", "candidates": ["a > b", "a > c"]},
        }
    )
    assert isinstance(err, hangui.Timeout)
    assert isinstance(err.cause, hangui.Ambiguous)
    assert err.cause.candidates == ["a > b", "a > c"]
    text = str(err)
    assert text.startswith("timeout: waited 300 ms")
    assert "fix: wait longer" in text
    assert "a > b" in text and "a > c" in text
    assert err.__cause__ is err.cause


def test_errors_pickle() -> None:
    err = error_from_payload({"error": "ambiguous", "message": "m", "fix": "f", "candidates": ["x"]}, 409)
    back = pickle.loads(pickle.dumps(err))
    assert type(back) is hangui.Ambiguous
    assert (back.code, back.message, back.fix, back.candidates, back.status) == ("ambiguous", "m", "f", ["x"], 409)


# -- version and checksums ---------------------------------------------------


def test_versions_agree() -> None:
    assert (ROOT / "HANGUI_VERSION").read_text().strip() == hangui.__version__ == _checksums.VERSION


def test_checksums_table_shape() -> None:
    for key, digest in _checksums.SHA256.items():
        assert re.fullmatch(r"(linux|windows|macos)-(x86_64|arm64)", key)
        assert re.fullmatch(r"[0-9a-f]{64}", digest)


def test_gen_checksums(tmp_path: Path) -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import gen_checksums
    finally:
        sys.path.pop(0)
    sums = {
        f"hangui-{hangui.__version__}-linux-x86_64": "a" * 64,
        f"hangui-{hangui.__version__}-windows-x86_64.exe": "B" * 64,
        f"hangui-{hangui.__version__}-linux-x86_64.gz": "c" * 64,
        "SHA256SUMS": "d" * 64,
    }
    for shape in (sums, {"files": sums}, {"files": [{"name": k, "sha256": v} for k, v in sums.items()]}):
        src = tmp_path / "checksums.json"
        src.write_text(json.dumps(shape))
        table = gen_checksums.table(src, hangui.__version__)
        assert table == {"linux-x86_64": "a" * 64, "windows-x86_64": "b" * 64}
    rendered = gen_checksums.render(hangui.__version__, table)
    namespace: Dict[str, object] = {}
    exec(compile(rendered, "_checksums.py", "exec"), namespace)
    assert namespace["SHA256"] == table
    src.write_text(json.dumps({"hangui-9.9.9-linux-x86_64": "a" * 64}))
    with pytest.raises(SystemExit):
        gen_checksums.table(src, hangui.__version__)
