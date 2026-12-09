"""Python client for hangui: read and drive any GUI from tests.

Talks to ``hangui serve`` over its local HTTP API (contracts.md §10 of
hangui). Starts the server itself when none runs, downloading the hangui
binary on first use.

    import hangui

    with hangui.start() as client:
        app = client.launch("gnome-calculator")
        app.locator('button[name="7"]').invoke()

For pytest, the ``hangui`` and ``hangui_app`` fixtures are installed with
the package.
"""

from ._binary import ensure_binary
from ._client import App, Hangui, Locator, connect, is_running, launch, start
from ._types import ActionResult, Bounds, Health, Node, Point, SelectorReport
from ._version import PROTOCOL, __version__
from .errors import (
    Ambiguous,
    BinaryNotFound,
    Disabled,
    DownloadFailed,
    Forbidden,
    HanguiError,
    InternalError,
    NotFound,
    NotRunning,
    PermissionDenied,
    PortInUse,
    ProtocolMismatch,
    ServerStartFailed,
    Stale,
    Timeout,
    Unsupported,
    UsageError,
)

__all__ = [
    "PROTOCOL",
    "ActionResult",
    "Ambiguous",
    "App",
    "BinaryNotFound",
    "Bounds",
    "Disabled",
    "DownloadFailed",
    "Forbidden",
    "Hangui",
    "HanguiError",
    "Health",
    "InternalError",
    "Locator",
    "Node",
    "NotFound",
    "NotRunning",
    "PermissionDenied",
    "Point",
    "PortInUse",
    "ProtocolMismatch",
    "SelectorReport",
    "ServerStartFailed",
    "Stale",
    "Timeout",
    "Unsupported",
    "UsageError",
    "__version__",
    "connect",
    "ensure_binary",
    "is_running",
    "launch",
    "start",
]
