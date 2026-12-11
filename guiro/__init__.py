"""Python client for guiro: read and drive any GUI from tests.

Talks to ``guiro serve`` over its local HTTP API (contracts.md §10 of
guiro). Starts the server itself when none runs, downloading the guiro
binary on first use.

    import guiro

    with guiro.start() as client:
        app = client.launch("gnome-calculator")
        app.locator('button[name="7"]').invoke()

For pytest, the ``guiro`` and ``guiro_app`` fixtures are installed with
the package.
"""

from ._binary import ensure_binary
from ._client import App, Guiro, Locator, connect, is_running, launch, start
from ._types import ActionResult, Bounds, Health, Node, Point, SelectorReport
from ._version import PROTOCOL, __version__
from .errors import (
    Ambiguous,
    BinaryNotFound,
    Disabled,
    DownloadFailed,
    Forbidden,
    GuiroError,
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
    "Guiro",
    "GuiroError",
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
