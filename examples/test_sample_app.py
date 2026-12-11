"""Tests against guiro's recorded sample application, no desktop needed.

    pytest examples --guiro-fixture <guiro-conformance-VERSION>/fixtures/sample-app.json

The ``guiro`` fixture starts ``guiro serve --fixture …`` for the session
(downloading guiro on first use) and stops it at the end. Against a real
desktop the same code drives a real application; use the ``guiro_app``
fixture to launch it, e.g. ``app = guiro_app("gnome-calculator")``.
"""

from __future__ import annotations

import pytest

import guiro as hg


@pytest.fixture
def ui(guiro: hg.Guiro) -> hg.Guiro:
    if not guiro.fixture:
        pytest.skip("these examples need --guiro-fixture sample-app.json")
    guiro.reset_fixture()  # every test starts from the recorded tree
    return guiro


def test_press_scan(ui: hg.Guiro) -> None:
    result = ui.locator('button[name="Scan"]').invoke()
    assert result["via"] == "semantic"


def test_enable_proxy(ui: hg.Guiro) -> None:
    proxy = ui.locator('*[id="proxyCheck"]')
    proxy.toggle()
    proxy.wait("checked")


def test_type_proxy_host(ui: hg.Guiro) -> None:
    host = ui.locator('*[id="hostInput"]')
    host.set_value("example.org")
    host.type(":8080")
    assert host.text() == "example.org:8080"


def test_a_disabled_button_says_so(ui: hg.Guiro) -> None:
    with pytest.raises(hg.Disabled):
        ui.locator('button[name="Reports"]').invoke(timeout=0)
