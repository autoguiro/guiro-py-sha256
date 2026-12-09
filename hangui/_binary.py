"""Finding or downloading the hangui binary (contracts.md §11.6, README D19).

Order: explicit ``binary`` / ``HANGUI_BIN`` → ``PATH`` (same ``protocol``) →
cache → download from the release of the same version as this package,
checked against the sha256 table shipped inside the package. Every step is
reported on stderr with a ``hangui:`` prefix: a test runner may silence
loggers, but the user must see that a binary is being fetched.
"""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import IO, Iterator, Mapping, Optional, Set, Tuple, Union

from . import _checksums
from ._settings import cache_base, download_allowed, download_timeout_ms
from ._version import PROTOCOL, __version__
from .errors import BinaryNotFound, DownloadFailed, HanguiError

DEFAULT_DOWNLOAD_URL = "https://github.com/insigmo/hangui/releases/download"

_EXE = ".exe" if sys.platform == "win32" else ""
_announced: Set[str] = set()


def say(message: str) -> None:
    """One progress line on stderr (§11.6 п. 5)."""
    print(f"hangui: {message}", file=sys.stderr, flush=True)


def platform_key() -> str:
    """``<os>-<arch>`` as release file names spell it."""
    if sys.platform == "win32":
        os_name = "windows"
    elif sys.platform == "darwin":
        os_name = "macos"
    elif sys.platform.startswith("linux"):
        os_name = "linux"
    else:
        os_name = sys.platform
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "x86_64": "x86_64", "x64": "x86_64", "aarch64": "arm64", "arm64": "arm64"}.get(
        machine, machine
    )
    return f"{os_name}-{arch}"


def cache_path(environ: Optional[Mapping[str, str]] = None) -> Path:
    """``<cache>/hangui/<version>/hangui[.exe]``."""
    return cache_base(environ) / "hangui" / __version__ / f"hangui{_EXE}"


def download_url(environ: Optional[Mapping[str, str]] = None) -> str:
    env = os.environ if environ is None else environ
    base = (env.get("HANGUI_DOWNLOAD_URL", "").strip() or DEFAULT_DOWNLOAD_URL).rstrip("/")
    return f"{base}/v{__version__}/hangui-{__version__}-{platform_key()}.gz"


def _announce(path: Path, version: str) -> None:
    key = str(path)
    if key not in _announced:
        _announced.add(key)
        say(f"using {path} ({version})")


def _version_of(path: str) -> Optional[Tuple[str, int]]:
    """``(version, protocol)`` from ``hangui version --format json``, or None."""
    try:
        out = subprocess.run(
            [path, "version", "--format", "json"],
            capture_output=True,
            timeout=15,
            check=False,
            stdin=subprocess.DEVNULL,
        )
        data = json.loads(out.stdout.decode("utf-8", "replace"))
        return str(data.get("version", "?")), int(data.get("protocol", -1))
    except (OSError, ValueError, subprocess.SubprocessError, TypeError):
        return None


def ensure_binary(
    binary: Union[str, os.PathLike[str], None] = None,
    *,
    environ: Optional[Mapping[str, str]] = None,
) -> Path:
    """Path to a hangui binary for this SDK, downloading it if needed (§11.6).

    Does not start a server. Raises :class:`~hangui.errors.BinaryNotFound`
    or :class:`~hangui.errors.DownloadFailed`.
    """
    env = os.environ if environ is None else environ

    # 1. Explicit: as is; never replaced by a download.
    explicit = str(binary) if binary is not None else env.get("HANGUI_BIN", "").strip()
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            source = "binary=" if binary is not None else "HANGUI_BIN="
            raise BinaryNotFound(
                f"{source}{explicit}: no such file",
                fix="point it at the hangui binary, or leave it unset to find or download hangui",
            )
        return path

    # 2. PATH, if it speaks our protocol.
    on_path = shutil.which("hangui", path=env.get("PATH"))
    if on_path:
        found = _version_of(on_path)
        if found is not None and found[1] == PROTOCOL:
            _announce(Path(on_path), found[0])
            return Path(on_path)
        what = f"{found[0]} (protocol {found[1]})" if found else "a version that did not answer `hangui version`"
        say(f"{on_path} is {what}; this SDK needs protocol {PROTOCOL} — looking for {__version__}")

    # 3. Cache.
    target = cache_path(env)
    if target.is_file():
        _announce(target, __version__)
        return target

    # 4. Download.
    return _download(target, env)


def _download(target: Path, env: Mapping[str, str]) -> Path:
    url = download_url(env)
    key = platform_key()
    if not download_allowed(env):
        raise BinaryNotFound(
            f"hangui {__version__} not found (HANGUI_BIN, PATH, cache) "
            f"and HANGUI_DOWNLOAD={env.get('HANGUI_DOWNLOAD')}",
            fix=f"download {url}, unpack it (gzip) and set HANGUI_BIN to it, or unset HANGUI_DOWNLOAD",
        )
    table = dict(_checksums.SHA256)
    expected = table.get(key)
    if expected is None:
        available = ", ".join(sorted(table)) or "none: this package was built without release checksums"
        raise BinaryNotFound(
            f"no hangui {__version__} build for {key} (available: {available})",
            fix="build hangui for this machine and set HANGUI_BIN to it",
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    timeout_ms = download_timeout_ms(env)
    deadline = time.monotonic() + timeout_ms / 1000.0
    with _lock(target.parent / ".lock", deadline, timeout_ms):
        if target.is_file():  # another process finished it while we waited
            _announce(target, __version__)
            return target
        say(f"binary not found (HANGUI_BIN, PATH, cache) — downloading {__version__} for {key}")
        say(url)
        say(f"  -> {target}")
        started = time.monotonic()
        size = _fetch(url, target, expected.lower(), deadline, timeout_ms)
        elapsed = time.monotonic() - started
        say(f"{size / 1e6:.1f} MB, sha256 ok, ready in {elapsed:.1f} s")
        _announced.add(str(target))
    return target


def _fetch(url: str, target: Path, expected: str, deadline: float, timeout_ms: int) -> int:
    fd, tmp_name = tempfile.mkstemp(prefix=".hangui-", suffix=".part", dir=str(target.parent))
    tmp = Path(tmp_name)
    try:
        digest = hashlib.sha256()
        size = 0
        with os.fdopen(fd, "wb") as out:
            request = urllib.request.Request(url, headers={"User-Agent": f"hangui-python/{__version__}"})
            # The default opener takes HTTPS_PROXY / NO_PROXY from the environment.
            # Nested, not parenthesized: that form needs Python 3.10.
            with urllib.request.urlopen(request, timeout=_remaining(deadline, timeout_ms, url)) as resp:  # noqa: SIM117
                with gzip.GzipFile(fileobj=resp) as unpacked:
                    while True:
                        chunk = unpacked.read(1 << 16)
                        if not chunk:
                            break
                        digest.update(chunk)
                        out.write(chunk)
                        size += len(chunk)
                        _remaining(deadline, timeout_ms, url)
        actual = digest.hexdigest()
        if actual != expected:
            raise DownloadFailed(
                f"sha256 mismatch for {url}: expected {expected}, got {actual}",
                fix="the download is corrupt or not the release this package was built for; nothing was cached",
            )
        tmp.chmod(0o755)
        os.replace(tmp, target)
        return size
    except HanguiError:
        raise
    except urllib.error.HTTPError as err:
        raise DownloadFailed(
            f"HTTP {err.code} for {url}",
            fix="check the address (HANGUI_DOWNLOAD_URL) and that release v" + __version__ + " exists",
            cause=err,
        ) from err
    except (OSError, EOFError, ValueError) as err:
        raise DownloadFailed(
            f"downloading {url} failed",
            fix="check the network and proxy (HTTPS_PROXY / NO_PROXY), or set HANGUI_BIN to a local binary",
            cause=err,
        ) from err
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()


def _remaining(deadline: float, timeout_ms: int, url: str) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise DownloadFailed(
            f"downloading {url} took longer than {timeout_ms} ms",
            fix="raise HANGUI_DOWNLOAD_TIMEOUT_MS or set HANGUI_BIN to a local binary",
        )
    return left


@contextlib.contextmanager
def _lock(path: Path, deadline: float, timeout_ms: int) -> Iterator[None]:
    """Exclusive lock on ``path`` shared by processes; waits until ``deadline``."""
    handle: IO[bytes] = open(path, "a+b")  # noqa: SIM115 - closed in finally
    told = False
    try:
        while True:
            if _try_lock(handle):
                break
            if not told:
                say(f"another process is downloading {__version__} — waiting for {path}")
                told = True
            if time.monotonic() > deadline:
                raise DownloadFailed(
                    f"waited {timeout_ms} ms for {path}",
                    fix="another process holds the download lock; wait or raise HANGUI_DOWNLOAD_TIMEOUT_MS",
                )
            time.sleep(0.1)
        try:
            yield
        finally:
            _unlock(handle)
    finally:
        handle.close()


if sys.platform == "win32":
    import msvcrt

    def _try_lock(handle: IO[bytes]) -> bool:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(handle: IO[bytes]) -> None:
        handle.seek(0)
        with contextlib.suppress(OSError):
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(handle: IO[bytes]) -> bool:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def _unlock(handle: IO[bytes]) -> None:
        with contextlib.suppress(OSError):
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
