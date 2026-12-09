"""Starting and stopping an own ``hangui serve`` (contracts.md §10.1, §11.2)."""

from __future__ import annotations

import collections
import contextlib
import json
import logging
import os
import queue
import subprocess
import threading
import time
from pathlib import Path
from typing import IO, Any, Deque, Dict, List, Optional, Sequence

from .errors import HanguiError, PortInUse, ServerStartFailed, error_from_payload

log = logging.getLogger("hangui.server")


class ServerProcess:
    """A ``hangui serve`` child of this process."""

    def __init__(self, proc: subprocess.Popen[bytes], ready: Dict[str, Any], stderr_tail: Deque[str]) -> None:
        self.proc = proc
        self.url: str = str(ready["url"]).rstrip("/")
        self.port: int = int(ready["port"])
        self.pid: int = int(ready.get("pid") or proc.pid)
        sf = ready.get("state_file")
        self.state_file: Optional[Path] = Path(sf) if isinstance(sf, str) and sf else None
        self.stderr_tail = stderr_tail

    @classmethod
    def start(
        cls,
        binary: Path,
        *,
        port: int,
        fixture: Optional[str] = None,
        args: Sequence[str] = (),
        timeout_ms: int,
        env: Optional[Dict[str, str]] = None,
    ) -> ServerProcess:
        cmd: List[str] = [str(binary), "serve", "--port", str(port), "--exit-with", str(os.getpid())]
        if fixture:
            cmd += ["--fixture", str(fixture)]
        cmd += list(args)
        log.debug("starting %s", " ".join(cmd))
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
            )
        except OSError as err:
            raise ServerStartFailed(f"cannot run {binary}: {err}", fix="check HANGUI_BIN / binary=", cause=err) from err

        tail: Deque[str] = collections.deque(maxlen=50)
        assert proc.stdout is not None and proc.stderr is not None
        stderr_done = threading.Event()
        threading.Thread(
            target=_pump_stderr, args=(proc.stderr, tail, stderr_done), name="hangui-serve-stderr", daemon=True
        ).start()
        lines: queue.Queue[Optional[str]] = queue.Queue()
        threading.Thread(
            target=_pump_stdout, args=(proc.stdout, lines), name="hangui-serve-stdout", daemon=True
        ).start()

        deadline = time.monotonic() + timeout_ms / 1000.0
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                _kill(proc)
                raise ServerStartFailed(
                    f"`hangui serve` did not report readiness within {timeout_ms} ms",
                    fix="raise HANGUI_START_TIMEOUT_MS, or run the command by hand to see why:\n  "
                    + " ".join(cmd)
                    + _tail_text(tail),
                )
            try:
                line = lines.get(timeout=min(left, 0.2))
            except queue.Empty:
                continue
            if line is None:  # stdout closed: the server is gone
                proc.wait(timeout=5)
                stderr_done.wait(timeout=2)
                raise _start_error(proc.returncode, tail, cmd)
            try:
                ready = json.loads(line)
            except ValueError:
                log.debug("serve stdout: %s", line)
                continue
            if isinstance(ready, dict) and ready.get("event") == "listening":
                return cls(proc, ready, tail)

    def stop(self, shutdown: Optional[Any] = None, grace_s: float = 5.0) -> None:
        """``shutdown`` (a callable sending ``POST /v1/shutdown``), then kill after ``grace_s``."""
        if self.proc.poll() is None and shutdown is not None:
            try:
                shutdown()
            except HanguiError as err:
                log.debug("shutdown request failed: %s", err)
        try:
            self.proc.wait(timeout=grace_s)
        except subprocess.TimeoutExpired:
            _kill(self.proc)


def _pump_stdout(stream: IO[bytes], lines: queue.Queue[Optional[str]]) -> None:
    try:
        for raw in iter(stream.readline, b""):
            lines.put(raw.decode("utf-8", "replace").strip())
    finally:
        lines.put(None)


def _pump_stderr(stream: IO[bytes], tail: Deque[str], done: threading.Event) -> None:
    # Must be read all the time: a full pipe would stop the server (§10.1).
    try:
        for raw in iter(stream.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            tail.append(line)
            log.debug("%s", line)
    finally:
        done.set()


def _kill(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is None:
        proc.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=5)


def _tail_text(tail: Deque[str]) -> str:
    if not tail:
        return ""
    return "\nlast lines of its stderr:\n  " + "\n  ".join(list(tail)[-10:])


def _start_error(code: Optional[int], tail: Deque[str], cmd: List[str]) -> HanguiError:
    # The last stderr line of a failed start is a §6 error as one JSON line.
    for line in reversed(tail):
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and "error" in data:
            err = error_from_payload(data)
            if isinstance(err, PortInUse):
                return err
            return ServerStartFailed(
                f"`hangui serve` exited with code {code}: {err.message}",
                fix=err.fix or "run the command by hand to see why:\n  " + " ".join(cmd),
                cause=err,
            )
        break
    return ServerStartFailed(
        f"`hangui serve` exited with code {code} before it was ready",
        fix="run the command by hand to see why:\n  " + " ".join(cmd) + _tail_text(tail),
    )
