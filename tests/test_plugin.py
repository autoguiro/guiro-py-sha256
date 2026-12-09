"""The pytest plugin: fixtures, options, artifacts of a failed test (batch 17, task 5)."""

from __future__ import annotations

from pathlib import Path

import pytest

import hangui

ROOT = Path(__file__).resolve().parent.parent


def test_example_passes_on_the_fixture(pytester: pytest.Pytester, hangui_bin: Path, sample_fixture: Path) -> None:
    pytester.copy_example(str(ROOT / "examples" / "test_sample_app.py"))
    result = pytester.runpytest_subprocess(
        f"--hangui-fixture={sample_fixture}", f"--hangui-bin={hangui_bin}", "-p", "no:cacheprovider"
    )
    result.assert_outcomes(passed=4)


def test_session_server_is_reused_and_left_running(pytester: pytest.Pytester, server: hangui.Hangui) -> None:
    pytester.makepyfile(
        """
        def test_shared(hangui):
            assert not hangui.owns_server
            assert hangui.apps()[0]["name"] == "sample-app"
        """
    )
    result = pytester.runpytest_subprocess(f"--hangui-url={server.url}")
    result.assert_outcomes(passed=1)
    assert hangui.is_running(server.url)


def test_failure_saves_tree_and_screenshot(pytester: pytest.Pytester, hangui_bin: Path, sample_fixture: Path) -> None:
    # A fixture server cannot launch, so the test adopts the recorded app.
    pytester.makepyfile(
        """
        from hangui import App

        def test_fails(hangui, hangui_app):
            hangui_app.apps.append(App(hangui, {"pid": 4242, "app": {"name": "sample-app"}}))
            assert hangui.locator('button[name="Scan"]').text() == "Stop"
        """
    )
    result = pytester.runpytest_subprocess(
        f"--hangui-fixture={sample_fixture}", f"--hangui-bin={hangui_bin}", f"--basetemp={pytester.path / 'tmp'}"
    )
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(
        [
            "*hangui: sample-app (pid 4242) tree*",
            '*application "sample-app"*',
            "*screenshot: *hangui-sample-app-4242.png*",
        ]
    )
    saved = list((pytester.path / "tmp").rglob("hangui-sample-app-4242.*"))
    assert sorted(p.suffix for p in saved) == [".png", ".txt"], saved
    assert saved[0].parent.name.startswith("test_fails")


def test_options_are_registered(pytester: pytest.Pytester) -> None:
    result = pytester.runpytest_subprocess("--help")
    result.stdout.fnmatch_lines(["*--hangui-port*", "*--hangui-url*", "*--hangui-bin*", "*--hangui-fixture*"])
