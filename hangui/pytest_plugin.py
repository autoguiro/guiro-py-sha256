"""pytest plugin (entry point ``pytest11``): the ``hangui`` and ``hangui_app`` fixtures.

* ``hangui`` (session): a :class:`~hangui.Hangui` client. A server already
  running at the address is used and left running; otherwise one is started
  for the session and stopped at its end (contracts.md §11.2).
* ``hangui_app`` (test): a factory, ``hangui_app("kesl-gui", probe="auto")``
  → :class:`~hangui.App`. Every application it started is closed when the
  test ends. When the test fails, a screenshot and the text tree of each
  such application go to ``tmp_path`` and into the test report.

Options: ``--hangui-port``, ``--hangui-url``, ``--hangui-bin``,
``--hangui-fixture`` (a recorded tree instead of the desktop; implies a
private server on a free port unless a port or URL is given).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Generator, Iterator, List, Mapping, Optional, Sequence, Tuple

import pytest

from ._client import App, Hangui, PathLike, start
from .errors import HanguiError


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("hangui", "hangui GUI automation")
    group.addoption(
        "--hangui-port",
        type=int,
        default=None,
        help="port of hangui serve (default: HANGUI_PORT or 7357; 0 = own server on a free port)",
    )
    group.addoption("--hangui-url", default=None, help="address of a running hangui serve (default: HANGUI_URL)")
    group.addoption(
        "--hangui-bin", default=None, help="hangui binary to start (default: HANGUI_BIN, PATH, cache, download)"
    )
    group.addoption(
        "--hangui-fixture",
        default=None,
        help="serve this recorded tree instead of the desktop (hangui serve --fixture)",
    )


@pytest.fixture(scope="session")
def hangui(request: pytest.FixtureRequest) -> Iterator[Hangui]:
    """The session's hangui client."""
    get = request.config.getoption
    port: Optional[int] = get("hangui_port")
    url: Optional[str] = get("hangui_url")
    fixture: Optional[str] = get("hangui_fixture")
    if fixture and port is None and url is None:
        port = 0  # a recorded tree must not be confused with a real server on 7357
    client = start(port, fixture=fixture, binary=get("hangui_bin"), url=url)
    try:
        yield client
    finally:
        client.close()


class AppFactory:
    """What the ``hangui_app`` fixture gives: call it to launch an application."""

    def __init__(self, client: Hangui, tmp_path: Path) -> None:
        self.client = client
        self.tmp_path = tmp_path
        self.apps: List[App] = []

    def __call__(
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
        app = self.client.launch(command, args, probe=probe, cdp=cdp, env=env, cwd=cwd, timeout=timeout)
        self.apps.append(app)
        return app

    def capture(self) -> List[Tuple[str, str]]:
        """Screenshot and text tree of every app into ``tmp_path``; report sections."""
        sections: List[Tuple[str, str]] = []
        for app in self.apps:
            stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"hangui-{app.name or 'app'}-{app.pid}")
            title = f"hangui: {app.name or 'app'} (pid {app.pid})"
            notes: List[str] = []
            try:
                text = str(app.tree(text=True))
                tree_file = self.tmp_path / f"{stem}.txt"
                tree_file.write_text(text, encoding="utf-8")
                notes.append(f"tree: {tree_file}")
                sections.append((f"{title} tree", text))
            except HanguiError as err:
                notes.append(f"tree: not taken ({err.code}: {err.message})")
            try:
                png = self.tmp_path / f"{stem}.png"
                app.screenshot(png, timeout=2000)
                notes.append(f"screenshot: {png}")
            except HanguiError as err:
                notes.append(f"screenshot: not taken ({err.code}: {err.message})")
            if app.log:
                notes.append(f"app log: {app.log}")
            sections.append((f"{title} artifacts", "\n".join(notes)))
        return sections

    def close_all(self) -> None:
        errors: List[HanguiError] = []
        for app in reversed(self.apps):
            try:
                app.close()
            except HanguiError as err:
                errors.append(err)
        self.apps.clear()
        if errors:
            raise errors[0]


@pytest.fixture
def hangui_app(hangui: Hangui, tmp_path: Path) -> Iterator[AppFactory]:
    """Launch applications for one test; they are closed in teardown."""
    factory = AppFactory(hangui, tmp_path)
    try:
        yield factory
    finally:
        factory.close_all()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[Any]) -> Generator[None, Any, None]:
    outcome = yield
    report: pytest.TestReport = outcome.get_result()
    if report.when != "call" or not report.failed:
        return
    funcargs = getattr(item, "funcargs", {})
    factory = funcargs.get("hangui_app")
    if not isinstance(factory, AppFactory) or not factory.apps:
        return
    for title, content in factory.capture():
        report.sections.append((title, content))
        if title.endswith("artifacts"):
            item.user_properties.append((title, content))
