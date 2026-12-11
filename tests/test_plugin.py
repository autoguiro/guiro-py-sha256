"""The pytest plugin: fixtures, options, artifacts of a failed test (batch 17, task 5)."""

from __future__ import annotations

from pathlib import Path

import pytest

import guiro

ROOT = Path(__file__).resolve().parent.parent


def test_example_passes_on_the_fixture(pytester: pytest.Pytester, guiro_bin: Path, sample_fixture: Path) -> None:
    pytester.copy_example(str(ROOT / "examples" / "test_sample_app.py"))
    result = pytester.runpytest_subprocess(
        f"--guiro-fixture={sample_fixture}", f"--guiro-bin={guiro_bin}", "-p", "no:cacheprovider"
    )
    result.assert_outcomes(passed=4)


def test_session_server_is_reused_and_left_running(pytester: pytest.Pytester, server: guiro.Guiro) -> None:
    pytester.makepyfile(
        """
        def test_shared(guiro):
            assert not guiro.owns_server
            assert guiro.apps()[0]["name"] == "sample-app"
        """
    )
    result = pytester.runpytest_subprocess(f"--guiro-url={server.url}")
    result.assert_outcomes(passed=1)
    assert guiro.is_running(server.url)


def test_failure_saves_tree_and_screenshot(pytester: pytest.Pytester, guiro_bin: Path, sample_fixture: Path) -> None:
    # A fixture server cannot launch, so the test adopts the recorded app.
    pytester.makepyfile(
        """
        from guiro import App

        def test_fails(guiro, guiro_app):
            guiro_app.apps.append(App(guiro, {"pid": 4242, "app": {"name": "sample-app"}}))
            assert guiro.locator('button[name="Scan"]').text() == "Stop"
        """
    )
    result = pytester.runpytest_subprocess(
        f"--guiro-fixture={sample_fixture}", f"--guiro-bin={guiro_bin}", f"--basetemp={pytester.path / 'tmp'}"
    )
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(
        [
            "*guiro: sample-app (pid 4242) tree*",
            '*application "sample-app"*',
            "*screenshot: *guiro-sample-app-4242.png*",
        ]
    )
    saved = list((pytester.path / "tmp").rglob("guiro-sample-app-4242.*"))
    assert sorted(p.suffix for p in saved) == [".png", ".txt"], saved
    assert saved[0].parent.name.startswith("test_fails")


def test_options_are_registered(pytester: pytest.Pytester) -> None:
    result = pytester.runpytest_subprocess("--help")
    result.stdout.fnmatch_lines(["*--guiro-port*", "*--guiro-url*", "*--guiro-bin*", "*--guiro-fixture*"])
