"""Talking to ``hangui serve`` over HTTP (contracts.md §10) with the standard library."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Any, Dict, Mapping, Optional, Tuple, Union
from urllib.parse import urlencode

from .errors import HanguiError, NotRunning, error_from_payload

# The API is on loopback (or a host the user named); proxies from the
# environment must not see it, so the opener ignores them.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

_NOT_RUNNING_FIX = "start `hangui serve`, or use hangui.start() to start one from the test"


class Transport:
    """One server address plus its token."""

    def __init__(self, url: str, token: Optional[str] = None) -> None:
        self.url = url.rstrip("/")
        self.token = token

    def request(
        self,
        method: str,
        path: str,
        body: Optional[Mapping[str, Any]] = None,
        *,
        query: Optional[Mapping[str, str]] = None,
        timeout_s: float = 30.0,
        auth: bool = True,
        token: Optional[str] = None,
        headers: Optional[Mapping[str, str]] = None,
        raw_body: Optional[bytes] = None,
    ) -> Tuple[int, str, bytes]:
        """Send one request; return ``(status, content_type, body)``.

        Error statuses are returned, not raised: the caller decides. A server
        that cannot be reached raises :class:`NotRunning`.
        """
        target = self.url + path
        if query:
            target += "?" + urlencode(query)
        data: Optional[bytes] = None
        sent: Dict[str, str] = {"Accept": "application/json"}
        if raw_body is not None:
            data = raw_body
            sent["Content-Type"] = "application/json"
        elif body is not None:
            data = json.dumps(body).encode("utf-8")
            sent["Content-Type"] = "application/json"
        bearer = token if token is not None else self.token
        if auth and bearer:
            sent["Authorization"] = f"Bearer {bearer}"
        for name, value in (headers or {}).items():
            for old in [k for k in sent if k.lower() == name.lower()]:
                del sent[old]
            sent[name] = value
        req = urllib.request.Request(target, data=data, method=method, headers=sent)
        try:
            with _OPENER.open(req, timeout=timeout_s) as resp:
                return resp.status, resp.headers.get("Content-Type", ""), resp.read()
        except urllib.error.HTTPError as err:
            payload = err.read()
            content_type = err.headers.get("Content-Type", "") if err.headers else ""
            return err.code, content_type, payload
        except (urllib.error.URLError, ConnectionError, socket.timeout, OSError) as err:
            reason = getattr(err, "reason", err)
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise HanguiError(
                    f"no answer from hangui at {self.url} within {timeout_s:.0f} s ({method} {path})",
                    code="internal",
                    fix="the server is busy or hung; see its log (stderr of `hangui serve`)",
                ) from err
            raise NotRunning(f"hangui is not running at {self.url} ({reason})", fix=_NOT_RUNNING_FIX) from err

    def call(
        self,
        method: str,
        path: str,
        body: Optional[Mapping[str, Any]] = None,
        *,
        query: Optional[Mapping[str, str]] = None,
        timeout_s: float = 30.0,
        auth: bool = True,
        raw: bool = False,
    ) -> Union[Any, bytes]:
        """Send a request and decode it; any §6 error body is raised as its error."""
        status, content_type, payload = self.request(method, path, body, query=query, timeout_s=timeout_s, auth=auth)
        if status >= 400:
            raise _error_for(status, payload, f"{method} {path}")
        if raw and not content_type.startswith("application/json"):
            return payload
        try:
            return json.loads(payload.decode("utf-8")) if payload else {}
        except ValueError as err:
            raise HanguiError(
                f"{method} {path}: the answer is not JSON ({payload[:120]!r})",
                code="internal",
            ) from err


def _error_for(status: int, payload: bytes, what: str) -> HanguiError:
    try:
        data = json.loads(payload.decode("utf-8"))
    except ValueError:
        data = None
    if isinstance(data, dict) and "error" in data:
        return error_from_payload(data, status)
    text = payload.decode("utf-8", "replace").strip()[:300]
    return HanguiError(f"{what}: HTTP {status} {text}".rstrip(), code="internal", status=status)
