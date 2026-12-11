"""The SDK surface (contracts.md §11.2–§11.4) against ``guiro serve --fixture sample-app.json``."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest

import guiro
from guiro import App

SCAN = 'button[name="Scan"]'
PROXY = '*[id="proxyCheck"]'
HOST = '*[id="hostInput"]'


def test_health_and_flags(client: guiro.Guiro) -> None:
    health = client.health()
    assert health["name"] == "guiro"
    assert health["protocol"] == guiro.PROTOCOL
    assert client.fixture is True
    assert client.owns_server is True
    assert client.version
    assert guiro.is_running(client.url)


def test_apps_and_doctor(client: guiro.Guiro) -> None:
    apps = client.apps()
    assert [a["name"] for a in apps] == ["sample-app"]
    assert apps[0]["sources"] == ["a11y"]
    checks = client.doctor("sample-app")["checks"]
    assert checks[0]["name"] == "fixture"


def test_tree_json_and_text(client: guiro.Guiro) -> None:
    node = client.tree("tab_list", depth=1)
    assert isinstance(node, dict) and node["role"] == "tab_list"
    assert [c["name"] for c in node["children"]] == ["General", "Network", "About"]
    text = client.tree("tab_list", text=True)
    assert text.startswith("tab_list #tabs\n")
    assert 'tab "Network"' in text


def test_find_and_locator_queries(client: guiro.Guiro) -> None:
    assert len(client.find('button[name~="scan"]')) == 2
    assert client.find('button[name="Nope"]') == []
    assert client.locator('button[name~="scan"]').count() == 2
    assert client.locator(SCAN).exists()
    assert not client.locator('button[name="Nope"]').exists()
    scan = client.locator(SCAN)
    assert scan.inspect()["native_id"] == "scanButton"
    assert scan.text() == "Scan"
    nested = client.locator('application[name="sample-app"]').locator(SCAN)
    assert nested.selector == f'application[name="sample-app"] >> {SCAN}'
    assert nested.exists()


def test_actions(client: guiro.Guiro) -> None:
    result = client.locator(SCAN).invoke()
    assert result["ok"] is True and result["via"] == "semantic"
    assert result["target"]["name"] == "Scan"

    box = client.locator(PROXY)
    box.toggle()
    assert "checked" in box.wait("checked", timeout=1000)["states"]

    host = client.locator(HOST)
    host.set_value("example.org")
    host.type(":8080")
    assert host.text() == "example.org:8080"


def test_reset_fixture(client: guiro.Guiro) -> None:
    client.locator(PROXY).toggle()
    client.reset_fixture()
    assert "checked" not in client.locator(PROXY).inspect()["states"]


def test_wait_gone_and_wait(client: guiro.Guiro) -> None:
    client.locator("dialog").wait_gone()
    assert client.wait(SCAN) is not None
    assert client.wait("dialog", gone=True) is None


def test_screenshot(client: guiro.Guiro, tmp_path: Path) -> None:
    png = client.locator(SCAN).screenshot(tmp_path / "scan.png")
    assert png.startswith(b"\x89PNG")
    assert (tmp_path / "scan.png").read_bytes() == png
    assert client.screenshot(app="sample-app").startswith(b"\x89PNG")
    app = App(client, {"pid": 4242, "app": {"name": "sample-app"}})
    assert app.screenshot().startswith(b"\x89PNG")
    tree = app.tree(text=True)
    assert isinstance(tree, str) and tree.startswith('application "sample-app"')


def test_selector_for(client: guiro.Guiro) -> None:
    report = client.selector_for(SCAN)
    assert report["selector"] == 'application[name="sample-app"] >> *[id="scanButton"]'
    assert report["unique"] is True
    assert client.selector_for(focused=True)["selector"] == 'application[name="sample-app"]'


def test_not_found_and_timeout(client: guiro.Guiro) -> None:
    with pytest.raises(guiro.NotFound):
        client.inspect('button[name="Nope"]', timeout=0)
    with pytest.raises(guiro.Timeout) as err:
        client.locator('button[name="Nope"]').inspect(timeout=200)
    assert isinstance(err.value.cause, guiro.NotFound)
    assert "cause: not_found" in str(err.value)


def test_ambiguous_lists_candidates(client: guiro.Guiro) -> None:
    with pytest.raises(guiro.Ambiguous) as err:
        client.locator("button").invoke(timeout=0)
    assert len(err.value.candidates) >= 3
    text = str(err.value)
    assert "candidates:" in text
    assert 'button "Scan"' in text


def test_disabled_and_cause(client: guiro.Guiro) -> None:
    reports = client.locator('button[name="Reports"]')
    with pytest.raises(guiro.Disabled) as err:
        reports.invoke(timeout=0)
    assert err.value.fix and f"fix: {err.value.fix}" in str(err.value)
    with pytest.raises(guiro.Timeout) as timeout:
        reports.invoke(timeout=200)
    assert isinstance(timeout.value.cause, guiro.Disabled)


def test_unsupported_and_usage(client: guiro.Guiro) -> None:
    with pytest.raises(guiro.Unsupported):
        client.locator(SCAN).expand()
    with pytest.raises(guiro.Unsupported):
        client.press("enter")
    with pytest.raises(guiro.Unsupported):
        client.click_at((150, 490))
    with pytest.raises(guiro.Unsupported):
        client.launch("/bin/true")
    with pytest.raises(guiro.UsageError):
        client.find("button[name=Scan]")
    with pytest.raises(guiro.UsageError):
        client.locator(SCAN).wait("shiny")


def test_connect_to_running_server_is_not_owned(server: guiro.Guiro) -> None:
    with guiro.connect(server.url) as other:
        assert not other.owns_server
        assert other.apps()[0]["name"] == "sample-app"
    assert guiro.is_running(server.url)  # closing a connection never stops the server
    port = int(server.url.rsplit(":", 1)[1])
    with guiro.start(port) as again:  # start() on a busy guiro port reuses it
        assert not again.owns_server
    assert guiro.is_running(server.url)


def test_wrong_token_is_forbidden(server: guiro.Guiro) -> None:
    with guiro.connect(server.url, token="not-the-token") as other, pytest.raises(guiro.Forbidden) as err:
        other.apps()
    assert err.value.status == 403


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_connect_without_server() -> None:
    url = f"http://127.0.0.1:{_free_port()}"
    assert guiro.is_running(url) is False
    with pytest.raises(guiro.NotRunning) as err:
        guiro.connect(url)
    assert "guiro.start()" in str(err.value)


def test_start_on_port_held_by_another_program(guiro_bin: Path, sample_fixture: Path) -> None:
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        port = busy.getsockname()[1]
        with pytest.raises(guiro.PortInUse) as err:
            guiro.start(port, fixture=sample_fixture, binary=guiro_bin)
        assert err.value.fix


def test_start_with_missing_binary(sample_fixture: Path, tmp_path: Path) -> None:
    with pytest.raises(guiro.BinaryNotFound):
        guiro.start(0, fixture=sample_fixture, binary=tmp_path / "no-guiro")


def test_server_start_failed(guiro_bin: Path, sample_fixture: Path) -> None:
    with pytest.raises(guiro.ServerStartFailed) as err:
        guiro.start(0, fixture=sample_fixture, binary=guiro_bin, args=["--no-such-flag"])
    assert "exited with code" in str(err.value)
