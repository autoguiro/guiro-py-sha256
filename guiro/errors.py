"""Errors raised by the guiro client (contracts.md §6, §11.4).

Every error is a :class:`GuiroError`. Its ``code`` is the string from the
server (``not_found``, ``ambiguous``, …) or one of the SDK's own codes
(``not_running``, ``binary_not_found``, …). A code this SDK does not know
yet still arrives as a plain :class:`GuiroError` with that code, so a newer
server does not break an older SDK.

``str(error)`` carries the message, the ``fix`` and the candidates: it is
written for whoever repairs the test, human or AI.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence, Type

__all__ = [
    "Ambiguous",
    "BinaryNotFound",
    "Disabled",
    "DownloadFailed",
    "Forbidden",
    "GuiroError",
    "InternalError",
    "NotFound",
    "NotRunning",
    "PermissionDenied",
    "PortInUse",
    "ProtocolMismatch",
    "ServerStartFailed",
    "Stale",
    "Timeout",
    "Unsupported",
    "UsageError",
    "error_from_payload",
]


class GuiroError(Exception):
    """Base error: ``code``, ``message``, ``fix``, ``candidates``, ``cause``."""

    #: The code this class stands for; ``""`` on the base class.
    CODE = ""

    def __init__(
        self,
        message: str,
        *,
        code: Optional[str] = None,
        fix: Optional[str] = None,
        candidates: Optional[Sequence[str]] = None,
        cause: Optional[BaseException] = None,
        status: Optional[int] = None,
    ) -> None:
        self.code: str = code or self.CODE or "internal"
        self.message: str = message
        self.fix: Optional[str] = fix
        self.candidates: List[str] = list(candidates or ())
        self.cause: Optional[BaseException] = cause
        #: HTTP status of the response that carried the error, if any.
        self.status: Optional[int] = status
        super().__init__(self._render())
        if cause is not None:
            self.__cause__ = cause

    def _render(self) -> str:
        lines = [f"{self.code}: {self.message}"]
        if self.fix:
            lines.append(f"fix: {self.fix}")
        if self.candidates:
            lines.append("candidates:")
            lines.extend(f"  {c}" for c in self.candidates)
        if self.cause is not None:
            cause = str(self.cause).replace("\n", "\n  ")
            lines.append(f"cause: {cause}")
        return "\n".join(lines)

    def __reduce__(self) -> Any:  # keep errors picklable (pytest-xdist)
        return (
            _rebuild,
            (type(self), self.message, self.code, self.fix, self.candidates, self.cause, self.status),
        )


def _rebuild(
    cls: Type[GuiroError],
    message: str,
    code: str,
    fix: Optional[str],
    candidates: List[str],
    cause: Optional[BaseException],
    status: Optional[int],
) -> GuiroError:
    return cls(message, code=code, fix=fix, candidates=candidates, cause=cause, status=status)


class InternalError(GuiroError):
    """``internal``: unexpected failure inside guiro."""

    CODE = "internal"


class UsageError(GuiroError):
    """``usage``: bad arguments or selector syntax."""

    CODE = "usage"


class NotFound(GuiroError):
    """``not_found``: the selector matched nothing."""

    CODE = "not_found"


class Ambiguous(GuiroError):
    """``ambiguous``: an action needs one match and got several; see ``candidates``."""

    CODE = "ambiguous"


class Unsupported(GuiroError):
    """``unsupported``: the OS, shell or server mode does not offer this."""

    CODE = "unsupported"


class PermissionDenied(GuiroError):
    """``permission_denied``: the OS refused; ``fix`` says what to enable."""

    CODE = "permission_denied"


class Timeout(GuiroError):
    """``timeout``: the wait ran out; ``cause`` is the last error before that."""

    CODE = "timeout"


class Stale(GuiroError):
    """``stale``: the element no longer exists."""

    CODE = "stale"


class Disabled(GuiroError):
    """``disabled``: the element is not enabled; nothing was done."""

    CODE = "disabled"


class PortInUse(GuiroError):
    """``port_in_use``: ``guiro serve`` could not take the port."""

    CODE = "port_in_use"


class Forbidden(GuiroError):
    """``forbidden``: token, ``Origin`` or ``Host`` refused by the server."""

    CODE = "forbidden"


class NotRunning(GuiroError):
    """``not_running``: no guiro answers at the address."""

    CODE = "not_running"


class ProtocolMismatch(GuiroError):
    """``protocol_mismatch``: the server speaks another HTTP API protocol."""

    CODE = "protocol_mismatch"


class ServerStartFailed(GuiroError):
    """``server_start_failed``: ``guiro serve`` did not become ready."""

    CODE = "server_start_failed"


class BinaryNotFound(GuiroError):
    """``binary_not_found``: no guiro binary and downloading is off or impossible."""

    CODE = "binary_not_found"


class DownloadFailed(GuiroError):
    """``download_failed``: network, HTTP status or checksum; nothing was cached."""

    CODE = "download_failed"


_BY_CODE: Dict[str, Type[GuiroError]] = {
    cls.CODE: cls
    for cls in (
        InternalError,
        UsageError,
        NotFound,
        Ambiguous,
        Unsupported,
        PermissionDenied,
        Timeout,
        Stale,
        Disabled,
        PortInUse,
        Forbidden,
        NotRunning,
        ProtocolMismatch,
        ServerStartFailed,
        BinaryNotFound,
        DownloadFailed,
    )
}


def error_from_payload(payload: Mapping[str, Any], status: Optional[int] = None) -> GuiroError:
    """Build the error for a §6 JSON body (``{"error": …, "message": …}``)."""
    code = str(payload.get("error") or "internal")
    message = str(payload.get("message") or code)
    fix = payload.get("fix")
    raw_candidates = payload.get("candidates")
    candidates = [str(c) for c in raw_candidates] if isinstance(raw_candidates, list) else []
    raw_cause = payload.get("cause")
    cause: Optional[GuiroError] = None
    if isinstance(raw_cause, Mapping):
        cause = error_from_payload(raw_cause)
    elif isinstance(raw_cause, str) and raw_cause:
        cause = GuiroError(raw_cause, code=raw_cause)
    cls = _BY_CODE.get(code, GuiroError)
    return cls(
        message,
        code=code,
        fix=str(fix) if fix else None,
        candidates=candidates,
        cause=cause,
        status=status,
    )
