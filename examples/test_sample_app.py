"""Tests against hangui's recorded sample application, no desktop needed.

    pytest examples --hangui-fixture <hangui-conformance-VERSION>/fixtures/sample-app.json

The ``hangui`` fixture starts ``hangui serve --fixture …`` for the session
(downloading hangui on first use) and stops it at the end. Against a real
desktop the same code drives a real application; use the ``hangui_app``
fixture to launch it, e.g. ``app = hangui_app("gnome-calculator")``.
"""

from __future__ import annotations

import pytest

import hangui as hg


@pytest.fixture
def ui(hangui: hg.Hangui) -> hg.Hangui:
    if not hangui.fixture:
        pytest.skip("these examples need --hangui-fixture sample-app.json")
    hangui.reset_fixture()  # every test starts from the recorded tree
    return hangui


def test_press_scan(ui: hg.Hangui) -> None:
    result = ui.locator('button[name="Scan"]').invoke()
    assert result["via"] == "semantic"


def test_enable_proxy(ui: hg.Hangui) -> None:
    proxy = ui.locator('*[id="proxyCheck"]')
    proxy.toggle()
    proxy.wait("checked")


def test_type_proxy_host(ui: hg.Hangui) -> None:
    host = ui.locator('*[id="hostInput"]')
    host.set_value("example.org")
    host.type(":8080")
    assert host.text() == "example.org:8080"


def test_a_disabled_button_says_so(ui: hg.Hangui) -> None:
    with pytest.raises(hg.Disabled):
        ui.locator('button[name="Reports"]').invoke(timeout=0)
