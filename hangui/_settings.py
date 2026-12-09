"""Where settings come from (contracts.md §11.1): argument, then environment, then default."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Mapping, Optional
from urllib.parse import urlsplit

DEFAULT_PORT = 7357
DEFAULT_TIMEOUT_MS = 5000
DEFAULT_START_TIMEOUT_MS = 10000
DEFAULT_DOWNLOAD_TIMEOUT_MS = 120000

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _env(environ: Optional[Mapping[str, str]]) -> Mapping[str, str]:
    return os.environ if environ is None else environ


def _int_env(environ: Mapping[str, str], name: str, default: int) -> int:
    raw = environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        from .errors import UsageError

        raise UsageError(
            f"{name}={raw!r} is not a whole number", fix=f"set {name} to milliseconds, e.g. {default}"
        ) from None
    return value


def resolve_url(
    url: Optional[str] = None,
    port: Optional[int] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> str:
    """Address of the server: ``url`` or ``port``, ``HANGUI_URL``, ``HANGUI_PORT``, 7357."""
    env = _env(environ)
    if url:
        return url.rstrip("/")
    if port is not None:
        return f"http://127.0.0.1:{port}"
    if env.get("HANGUI_URL", "").strip():
        return env["HANGUI_URL"].strip().rstrip("/")
    raw_port = env.get("HANGUI_PORT", "").strip()
    if raw_port:
        try:
            return f"http://127.0.0.1:{int(raw_port)}"
        except ValueError:
            from .errors import UsageError

            raise UsageError(
                f"HANGUI_PORT={raw_port!r} is not a port number", fix="set HANGUI_PORT to e.g. 7357"
            ) from None
    return f"http://127.0.0.1:{DEFAULT_PORT}"


def url_port(url: str) -> int:
    parts = urlsplit(url)
    if parts.port is not None:
        return parts.port
    return 443 if parts.scheme == "https" else 80


def is_loopback(url: str) -> bool:
    return (urlsplit(url).hostname or "") in _LOOPBACK_HOSTS


def resolve_timeout(timeout: Optional[float] = None, environ: Optional[Mapping[str, str]] = None) -> float:
    """Action timeout in milliseconds: ``timeout``, ``HANGUI_TIMEOUT_MS``, 5000."""
    if timeout is not None:
        return float(timeout)
    return float(_int_env(_env(environ), "HANGUI_TIMEOUT_MS", DEFAULT_TIMEOUT_MS))


def start_timeout_ms(environ: Optional[Mapping[str, str]] = None) -> int:
    return _int_env(_env(environ), "HANGUI_START_TIMEOUT_MS", DEFAULT_START_TIMEOUT_MS)


def download_timeout_ms(environ: Optional[Mapping[str, str]] = None) -> int:
    return _int_env(_env(environ), "HANGUI_DOWNLOAD_TIMEOUT_MS", DEFAULT_DOWNLOAD_TIMEOUT_MS)


def state_dir(environ: Optional[Mapping[str, str]] = None) -> Path:
    """Folder of ``serve-<port>.json`` (contracts.md §10.1)."""
    env = _env(environ)
    if sys.platform == "win32":
        base = env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "hangui" / "run"
    runtime = env.get("XDG_RUNTIME_DIR", "").strip()
    if runtime:
        return Path(runtime) / "hangui"
    tmp = env.get("TMPDIR", "").strip() or "/tmp"
    return Path(tmp) / f"hangui-{os.getuid()}"


def state_file(port: int, environ: Optional[Mapping[str, str]] = None) -> Path:
    return state_dir(environ) / f"serve-{port}.json"


def read_state(path: Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def resolve_token(
    token: Optional[str],
    url: str,
    environ: Optional[Mapping[str, str]] = None,
) -> Optional[str]:
    """Token: ``token``, ``HANGUI_TOKEN``, the port's state file (loopback only)."""
    env = _env(environ)
    if token:
        return token
    if env.get("HANGUI_TOKEN", "").strip():
        return env["HANGUI_TOKEN"].strip()
    if not is_loopback(url):
        return None
    state = read_state(state_file(url_port(url), environ))
    if state is None:
        return None
    found = state.get("token")
    return found if isinstance(found, str) and found else None


def cache_base(environ: Optional[Mapping[str, str]] = None) -> Path:
    """``<cache>`` of §11.6: ``HANGUI_CACHE_DIR``, else the OS cache folder."""
    env = _env(environ)
    explicit = env.get("HANGUI_CACHE_DIR", "").strip()
    if explicit:
        return Path(explicit)
    if sys.platform == "win32":
        return Path(env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local"))
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches"
    xdg = env.get("XDG_CACHE_HOME", "").strip()
    return Path(xdg) if xdg else Path.home() / ".cache"


def download_allowed(environ: Optional[Mapping[str, str]] = None) -> bool:
    raw = _env(environ).get("HANGUI_DOWNLOAD", "").strip().lower()
    return raw not in ("0", "false", "no", "off")
