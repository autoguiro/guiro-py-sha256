"""The client: :class:`Hangui`, :class:`App`, :class:`Locator` (contracts.md §11.2, §11.3)."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
from typing import Any, Dict, List, Literal, Mapping, Optional, Sequence, Union, cast, overload

from . import _settings
from ._binary import ensure_binary
from ._http import Transport
from ._server import ServerProcess
from ._types import ActionResult, Health, Node, Point, SelectorReport
from ._version import PROTOCOL, __version__
from .errors import HanguiError, NotFound, NotRunning, ProtocolMismatch

__all__ = ["App", "Hangui", "Locator", "connect", "is_running", "launch", "start"]

PathLike = Union[str, "os.PathLike[str]"]

# HTTP read timeout on top of the server-side wait, so the server answers
# `timeout` itself instead of the socket giving up first.
_SLACK_S = 30.0


def _point(at: Point) -> Dict[str, int]:
    if isinstance(at, Mapping):
        return {"x": int(at["x"]), "y": int(at["y"])}
    x, y = at
    return {"x": int(x), "y": int(y)}


def _quote(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


class Hangui:
    """A connection to ``hangui serve``. Use :func:`connect` or :func:`start`.

    A context manager: leaving it calls :meth:`close`, which closes the
    applications this client launched and stops the server only if this
    client started it.
    """

    def __init__(
        self,
        url: str,
        token: Optional[str] = None,
        *,
        timeout: Optional[float] = None,
        health: Optional[Health] = None,
        server: Optional[ServerProcess] = None,
    ) -> None:
        self._transport = Transport(url, token)
        #: Default timeout of actions and waits, in milliseconds.
        self.timeout: float = _settings.resolve_timeout(timeout)
        self._health: Health = health if health is not None else Health()
        self._server = server
        self._apps: Dict[int, App] = {}
        self._closed = False

    # -- connection ---------------------------------------------------------

    @property
    def url(self) -> str:
        """Base address, e.g. ``http://127.0.0.1:7357``."""
        return self._transport.url

    @property
    def owns_server(self) -> bool:
        """True when this client started the server and will stop it on close."""
        return self._server is not None

    @property
    def version(self) -> str:
        """hangui version the server reported."""
        return str(self._health.get("version", ""))

    @property
    def fixture(self) -> bool:
        """True when the server answers from a recorded tree (``--fixture``)."""
        return bool(self._health.get("fixture", False))

    def health(self) -> Health:
        """``GET /v1/health``."""
        data = cast(Health, self._call("GET", "/v1/health", auth=False))
        self._health = data
        return data

    def close(self) -> None:
        """Close the apps launched here; stop the server if this client started it."""
        if self._closed:
            return
        self._closed = True
        for app in list(self._apps.values()):
            with contextlib.suppress(HanguiError):
                app._close_app(None)
        self._apps.clear()
        if self._server is not None:
            server, self._server = self._server, None
            server.stop(lambda: self._call("POST", "/v1/shutdown", timeout_s=5.0))

    def __enter__(self) -> Hangui:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __repr__(self) -> str:
        own = "own server" if self.owns_server else "shared server"
        return f"<Hangui {self.url} {self.version} ({own})>"

    # -- low level ------------------------------------------------------------

    def _call(
        self,
        method: str,
        path: str,
        body: Optional[Mapping[str, Any]] = None,
        *,
        query: Optional[Mapping[str, str]] = None,
        timeout_s: Optional[float] = None,
        auth: bool = True,
        raw: bool = False,
    ) -> Any:
        return self._transport.call(
            method,
            path,
            body,
            query=query,
            timeout_s=timeout_s if timeout_s is not None else _SLACK_S,
            auth=auth,
            raw=raw,
        )

    def _ms(self, timeout: Optional[float]) -> int:
        return int(self.timeout if timeout is None else timeout)

    def _wait_s(self, timeout_ms: int) -> float:
        return timeout_ms / 1000.0 + _SLACK_S

    # -- surface (§11.3) ------------------------------------------------------

    def apps(self) -> List[Node]:
        """Running applications (``GET /v1/apps``), each with ``sources``."""
        data = self._call("GET", "/v1/apps")
        return cast(List[Node], data.get("apps", []))

    def launch(
        self,
        command: str,
        args: Sequence[str] = (),
        *,
        probe: Optional[str] = None,
        cdp: bool = False,
        env: Optional[Mapping[str, str]] = None,
        cwd: Optional[PathLike] = None,
        timeout: Optional[float] = None,
    ) -> App:
        """Start an application and wait until it is in the tree (``POST /v1/launch``).

        ``probe`` is ``auto``, ``qt5``, ``qt6`` or ``none``. ``timeout`` is in
        milliseconds (server default 10000). The application is closed by
        :meth:`App.close` or when this client closes.
        """
        body: Dict[str, Any] = {"command": command, "args": list(args)}
        if probe is not None:
            body["probe"] = probe
        if cdp:
            body["cdp"] = True
        if env:
            body["env"] = dict(env)
        if cwd is not None:
            body["cwd"] = os.fspath(cwd)
        if timeout is not None:
            body["timeout_ms"] = int(timeout)
        wait_ms = int(timeout) if timeout is not None else 10000
        data = self._call("POST", "/v1/launch", body, timeout_s=self._wait_s(wait_ms))
        app = App(self, data)
        self._apps[app.pid] = app
        return app

    @overload
    def tree(
        self,
        selector: Optional[str] = None,
        *,
        depth: Optional[int] = None,
        all: bool = False,
        source: Optional[str] = None,
        text: Literal[False] = False,
    ) -> Union[Node, List[Node]]: ...

    @overload
    def tree(
        self,
        selector: Optional[str] = None,
        *,
        depth: Optional[int] = None,
        all: bool = False,
        source: Optional[str] = None,
        text: Literal[True],
    ) -> str: ...

    def tree(
        self,
        selector: Optional[str] = None,
        *,
        depth: Optional[int] = None,
        all: bool = False,  # noqa: A002 - the API's name
        source: Optional[str] = None,
        text: bool = False,
    ) -> Union[Node, List[Node], str]:
        """The tree (``POST /v1/tree``): one root is a node, several a list.

        ``text=True`` gives the indented text form of contracts.md §5, the
        cheapest way to show a tree to a person or an AI.
        """
        body: Dict[str, Any] = {}
        if selector is not None:
            body["selector"] = selector
        if depth is not None:
            body["depth"] = depth
        if all:
            body["all"] = True
        if source is not None:
            body["source"] = source
        if text:
            body["format"] = "text"
            return str(self._call("POST", "/v1/tree", body).get("text", ""))
        return cast(Union[Node, List[Node]], self._call("POST", "/v1/tree", body))

    def find(self, selector: str, *, timeout: float = 0) -> List[Node]:
        """Every match (``POST /v1/find``); ``[]`` when nothing matches.

        With ``timeout`` (ms) > 0 it waits for at least one match and raises
        :class:`~hangui.errors.Timeout` when none appears.
        """
        ms = int(timeout)
        try:
            data = self._call("POST", "/v1/find", {"selector": selector, "timeout_ms": ms}, timeout_s=self._wait_s(ms))
        except NotFound:
            return []
        return cast(List[Node], data.get("nodes", []))

    def inspect(
        self,
        selector: Optional[str] = None,
        *,
        at: Optional[Point] = None,
        focused: bool = False,
        timeout: Optional[float] = None,
    ) -> Node:
        """One element (``POST /v1/inspect``) by selector, screen point or focus."""
        ms = self._ms(timeout)
        body: Dict[str, Any] = {"timeout_ms": ms}
        if selector is not None:
            body["selector"] = selector
        if at is not None:
            body["at"] = _point(at)
        if focused:
            body["focused"] = True
        return cast(Node, self._call("POST", "/v1/inspect", body, timeout_s=self._wait_s(ms)))

    def wait(
        self,
        selector: str,
        *,
        state: Optional[str] = None,
        gone: bool = False,
        timeout: Optional[float] = None,
    ) -> Optional[Node]:
        """Wait for an element (in ``state``, e.g. ``"checked"``) or for it to be gone.

        Returns the node, or ``None`` when waiting for ``gone``.
        """
        ms = self._ms(timeout)
        body: Dict[str, Any] = {"selector": selector, "timeout_ms": ms}
        if state is not None:
            body["state"] = state
        if gone:
            body["gone"] = True
        data = self._call("POST", "/v1/wait", body, timeout_s=self._wait_s(ms))
        if gone:
            return None
        return cast(Node, data)

    def screenshot(
        self,
        path: Optional[PathLike] = None,
        *,
        selector: Optional[str] = None,
        app: Optional[str] = None,
        screen: bool = False,
        timeout: Optional[float] = None,
    ) -> bytes:
        """PNG of an element, an application (by name) or the screen; also written to ``path``."""
        ms = self._ms(timeout)
        body: Dict[str, Any] = {"timeout_ms": ms}
        if selector is not None:
            body["selector"] = selector
        if app is not None:
            body["app"] = app
        if screen:
            body["screen"] = True
        png = self._call("POST", "/v1/screenshot", body, timeout_s=self._wait_s(ms), raw=True)
        if not isinstance(png, bytes):
            raise HanguiError("screenshot: the server answered JSON instead of a PNG", code="internal")
        if path is not None:
            Path(path).write_bytes(png)
        return png

    def doctor(self, app: Optional[str] = None) -> Dict[str, Any]:
        """Environment checks (``GET /v1/doctor``); for ``app``, the sources it offers."""
        return cast(Dict[str, Any], self._call("GET", "/v1/doctor", query={"app": app} if app else None))

    def selector_for(
        self,
        selector: Optional[str] = None,
        *,
        at: Optional[Point] = None,
        focused: bool = False,
        timeout: float = 0,
    ) -> SelectorReport:
        """A stable selector for an element (``POST /v1/selector``), for writing tests."""
        ms = int(timeout)
        body: Dict[str, Any] = {"timeout_ms": ms}
        if selector is not None:
            body["selector"] = selector
        if at is not None:
            body["at"] = _point(at)
        if focused:
            body["focused"] = True
        return cast(SelectorReport, self._call("POST", "/v1/selector", body, timeout_s=self._wait_s(ms)))

    def locator(self, selector: str) -> Locator:
        """A lazy handle: the selector is resolved again on every call."""
        return Locator(self, selector)

    def type(self, text: str, *, timeout: Optional[float] = None) -> ActionResult:
        """Type ``text`` into whatever has the focus."""
        return self.act("type", text=text, timeout=timeout)

    def press(self, chord: str, *, timeout: Optional[float] = None) -> ActionResult:
        """Press a key chord (``"ctrl+s"``, ``"enter"``) in whatever has the focus."""
        return self.act("key", chord=chord, timeout=timeout)

    def click_at(self, at: Point, *, button: Optional[str] = None, count: Optional[int] = None) -> ActionResult:
        """Click a screen point (contracts.md §1 coordinates)."""
        return self.act("click", at=at, button=button, count=count)

    def act(
        self,
        action: str,
        selector: Optional[str] = None,
        *,
        at: Optional[Point] = None,
        value: Optional[str] = None,
        text: Optional[str] = None,
        chord: Optional[str] = None,
        button: Optional[str] = None,
        count: Optional[int] = None,
        no_fallback: bool = False,
        timeout: Optional[float] = None,
    ) -> ActionResult:
        """Any action of contracts.md §4 (``POST /v1/act``); prefer :class:`Locator` methods."""
        ms = self._ms(timeout)
        body: Dict[str, Any] = {"action": action, "timeout_ms": ms}
        if selector is not None:
            body["selector"] = selector
        if at is not None:
            body["at"] = _point(at)
        if value is not None:
            body["value"] = value
        if text is not None:
            body["text"] = text
        if chord is not None:
            body["chord"] = chord
        if button is not None:
            body["button"] = button
        if count is not None:
            body["count"] = count
        if no_fallback:
            body["no_fallback"] = True
        return cast(ActionResult, self._call("POST", "/v1/act", body, timeout_s=self._wait_s(ms)))

    def reset_fixture(self) -> None:
        """Bring a ``--fixture`` server's recorded tree back (``POST /v1/fixture/reset``)."""
        self._call("POST", "/v1/fixture/reset")


class App:
    """An application started by :meth:`Hangui.launch` or :func:`hangui.launch`."""

    def __init__(self, client: Hangui, data: Mapping[str, Any], *, owns_client: bool = False) -> None:
        self.client = client
        self.pid: int = int(data["pid"])
        self.node: Node = cast(Node, data.get("app") or {})
        self.name: str = str(self.node.get("name", ""))
        self.sources: List[str] = [str(s) for s in data.get("sources", [])]
        #: Path of the application's log (its stdout and stderr).
        self.log: str = str(data.get("log", ""))
        self._owns_client = owns_client
        self._closed = False

    @property
    def selector(self) -> str:
        """``application[pid="N"]``: the root every locator of this app starts from."""
        return f'application[pid="{self.pid}"]'

    def locator(self, selector: str) -> Locator:
        """A locator inside this application."""
        return Locator(self.client, f"{self.selector} >> {selector}")

    def tree(self, *, depth: Optional[int] = None, text: bool = False) -> Union[Node, List[Node], str]:
        """This application's tree (``text=True``: the §5 text form)."""
        if text:
            return self.client.tree(self.selector, depth=depth, text=True)
        return self.client.tree(self.selector, depth=depth)

    def screenshot(self, path: Optional[PathLike] = None, *, timeout: Optional[float] = None) -> bytes:
        """PNG of the application's window (by its name: §10.3 ``app``)."""
        return self.client.screenshot(path, app=self.name, timeout=timeout)

    def close(self, timeout: Optional[float] = None) -> None:
        """Close the application (gently, then kill); for :func:`hangui.launch`, also its server."""
        try:
            self._close_app(timeout)
        finally:
            if self._owns_client:
                self.client.close()

    def _close_app(self, timeout: Optional[float]) -> None:
        if self._closed:
            return
        self._closed = True
        self.client._apps.pop(self.pid, None)
        ms = int(timeout) if timeout is not None else 5000
        with contextlib.suppress(NotFound):  # already gone
            self.client._call(
                "POST", "/v1/close", {"pid": self.pid, "timeout_ms": ms}, timeout_s=self.client._wait_s(ms)
            )

    def __enter__(self) -> App:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"<App {self.name!r} pid={self.pid}>"


class Locator:
    """A selector bound to a client. Nothing is looked up until a method runs.

    Actions wait (``timeout``, ms) until exactly one match is visible and
    enabled (contracts.md §10.4); ``no_fallback=True`` allows only the
    accessibility API, no synthetic input.
    """

    def __init__(self, client: Hangui, selector: str) -> None:
        self.client = client
        self.selector = selector

    def __repr__(self) -> str:
        return f"<Locator {self.selector}>"

    def locator(self, selector: str) -> Locator:
        """A descendant: ``self >> selector``."""
        return Locator(self.client, f"{self.selector} >> {selector}")

    def _act(self, action: str, timeout: Optional[float], no_fallback: bool, **kw: Any) -> ActionResult:
        return self.client.act(action, self.selector, timeout=timeout, no_fallback=no_fallback, **kw)

    def invoke(self, *, timeout: Optional[float] = None, no_fallback: bool = False) -> ActionResult:
        """The element's default action (press a button)."""
        return self._act("invoke", timeout, no_fallback)

    def click(
        self,
        button: Optional[str] = None,
        count: Optional[int] = None,
        *,
        timeout: Optional[float] = None,
        no_fallback: bool = False,
    ) -> ActionResult:
        """Synthetic mouse click in the element (``left``/``right``/``middle``)."""
        return self._act("click", timeout, no_fallback, button=button, count=count)

    def type(self, text: str, *, timeout: Optional[float] = None, no_fallback: bool = False) -> ActionResult:
        """Type ``text`` into the element."""
        return self._act("type", timeout, no_fallback, text=text)

    def press(self, chord: str, *, timeout: Optional[float] = None, no_fallback: bool = False) -> ActionResult:
        """Press a key chord in the element."""
        return self._act("key", timeout, no_fallback, chord=chord)

    def set_value(self, value: str, *, timeout: Optional[float] = None, no_fallback: bool = False) -> ActionResult:
        """Replace the element's value."""
        return self._act("set_value", timeout, no_fallback, value=value)

    def toggle(self, *, timeout: Optional[float] = None, no_fallback: bool = False) -> ActionResult:
        return self._act("toggle", timeout, no_fallback)

    def focus(self, *, timeout: Optional[float] = None, no_fallback: bool = False) -> ActionResult:
        return self._act("focus", timeout, no_fallback)

    def select(self, *, timeout: Optional[float] = None, no_fallback: bool = False) -> ActionResult:
        return self._act("select", timeout, no_fallback)

    def expand(self, *, timeout: Optional[float] = None, no_fallback: bool = False) -> ActionResult:
        return self._act("expand", timeout, no_fallback)

    def collapse(self, *, timeout: Optional[float] = None, no_fallback: bool = False) -> ActionResult:
        return self._act("collapse", timeout, no_fallback)

    def scroll_into_view(self, *, timeout: Optional[float] = None, no_fallback: bool = False) -> ActionResult:
        return self._act("scroll_into_view", timeout, no_fallback)

    def wait(self, state: Optional[str] = None, *, timeout: Optional[float] = None) -> Node:
        """Wait until the element exists (and is in ``state``, e.g. ``"checked"``)."""
        node = self.client.wait(self.selector, state=state, timeout=timeout)
        assert node is not None
        return node

    def wait_gone(self, *, timeout: Optional[float] = None) -> None:
        """Wait until nothing matches."""
        self.client.wait(self.selector, gone=True, timeout=timeout)

    def exists(self) -> bool:
        """True when anything matches now; does not wait."""
        return bool(self.client.find(self.selector))

    def count(self) -> int:
        """Number of matches now; does not wait."""
        return len(self.client.find(self.selector))

    def all(self) -> List[Node]:
        """Every match now; does not wait."""
        return self.client.find(self.selector)

    def inspect(self, *, timeout: Optional[float] = None) -> Node:
        """The one matching element, after auto-wait."""
        return self.client.inspect(self.selector, timeout=timeout)

    def text(self, *, timeout: Optional[float] = None) -> str:
        """The element's ``value``, or its ``name`` when it has no value."""
        node = self.inspect(timeout=timeout)
        value = node.get("value")
        if value is not None:
            return str(value)
        return str(node.get("name", ""))

    def screenshot(self, path: Optional[PathLike] = None, *, timeout: Optional[float] = None) -> bytes:
        """PNG of the element."""
        return self.client.screenshot(path, selector=self.selector, timeout=timeout)


# -- entry points (§11.2) -------------------------------------------------------


def is_running(url: Optional[str] = None) -> bool:
    """True when hangui answers ``GET /v1/health`` at ``url`` within 1 s. Never raises."""
    try:
        target = _settings.resolve_url(url)
        data = Transport(target).call("GET", "/v1/health", timeout_s=1.0, auth=False)
    except Exception:
        return False
    return isinstance(data, dict) and data.get("name") == "hangui"


def _health(transport: Transport) -> Health:
    try:
        data = transport.call("GET", "/v1/health", timeout_s=5.0, auth=False)
    except HanguiError as err:
        if isinstance(err, NotRunning):
            raise
        raise NotRunning(
            f"no hangui at {transport.url}: {err.message}",
            fix="start `hangui serve`, or use hangui.start() to start one from the test",
            cause=err,
        ) from err
    if not isinstance(data, dict) or data.get("name") != "hangui":
        raise NotRunning(
            f"something other than hangui answers at {transport.url}",
            fix="point HANGUI_URL / HANGUI_PORT at hangui, or use hangui.start(port=0)",
        )
    protocol = data.get("protocol")
    if protocol != PROTOCOL:
        server_version = data.get("version", "?")
        raise ProtocolMismatch(
            f"hangui {server_version} at {transport.url} speaks protocol {protocol}; "
            f"hangui-python {__version__} speaks protocol {PROTOCOL}",
            fix=f"install hangui {__version__} (or hangui-python {server_version}) so the versions match",
        )
    return cast(Health, data)


def connect(
    url: Optional[str] = None,
    *,
    port: Optional[int] = None,
    token: Optional[str] = None,
    timeout: Optional[float] = None,
) -> Hangui:
    """Connect to a running ``hangui serve``; raises :class:`~hangui.errors.NotRunning` if none.

    Address, token and timeout follow contracts.md §11.1. The server is not
    stopped by :meth:`Hangui.close`.
    """
    target = _settings.resolve_url(url, port)
    transport = Transport(target)
    health = _health(transport)
    return Hangui(target, _settings.resolve_token(token, target), timeout=timeout, health=health)


def start(
    port: Optional[int] = None,
    fixture: Optional[PathLike] = None,
    binary: Optional[PathLike] = None,
    args: Sequence[str] = (),
    *,
    url: Optional[str] = None,
    token: Optional[str] = None,
    timeout: Optional[float] = None,
) -> Hangui:
    """Use the hangui running at the address, or start one (contracts.md §11.2).

    A server that already runs is used and left running. Otherwise the binary
    is found or downloaded (:func:`ensure_binary`) and ``hangui serve`` starts
    as a child that dies with this process. ``port=0`` always starts an own
    server on a free port (parallel test workers).
    """
    if port != 0:
        target = _settings.resolve_url(url, port)
        if is_running(target):
            return connect(target, token=token, timeout=timeout)
        if not _settings.is_loopback(target):
            raise NotRunning(
                f"hangui is not running at {target}, and a server can only be started on this machine",
                fix="start `hangui serve` on that host, or use a 127.0.0.1 address",
            )
        serve_port = _settings.url_port(target)
    else:
        serve_port = 0
    path = ensure_binary(binary)
    server = ServerProcess.start(
        path,
        port=serve_port,
        fixture=os.fspath(fixture) if fixture is not None else None,
        args=args,
        timeout_ms=_settings.start_timeout_ms(),
    )
    try:
        server_token = token
        if server_token is None and server.state_file is not None:
            state = _settings.read_state(server.state_file)
            found = state.get("token") if state else None
            server_token = found if isinstance(found, str) else None
        if server_token is None:
            server_token = _settings.resolve_token(None, server.url)
        health = _health(Transport(server.url))
    except BaseException:
        server.stop(None, grace_s=0)
        raise
    return Hangui(server.url, server_token, timeout=timeout, health=health, server=server)


def launch(
    command: str,
    args: Sequence[str] = (),
    *,
    probe: Optional[str] = None,
    cdp: bool = False,
    env: Optional[Mapping[str, str]] = None,
    cwd: Optional[PathLike] = None,
    timeout: Optional[float] = None,
    port: Optional[int] = None,
    url: Optional[str] = None,
    binary: Optional[PathLike] = None,
) -> App:
    """Start (or find) hangui and launch an application in one call.

    The returned :class:`App` owns its client: ``app.close()`` closes the
    application and the server it started (a server that was already
    running is left alone). For three-line scripts without a test fixture::

        app = hangui.launch("gnome-calculator")
        app.locator('button[name="7"]').invoke()
        app.close()
    """
    client = start(port, binary=binary, url=url)
    try:
        app = client.launch(command, args, probe=probe, cdp=cdp, env=env, cwd=cwd, timeout=timeout)
    except BaseException:
        client.close()
        raise
    app._owns_client = True
    return app
