# hangui for Python

Read and drive any desktop GUI from Python tests. This package is a thin
client of [hangui](https://github.com/insigmo/hangui)'s local HTTP API
(`hangui serve`); it has no runtime dependencies.

```python
def test_view_opens_protection_center(hangui_app):
    app = hangui_app("kesl-gui", probe="auto")
    app.locator('button[name="View"]').invoke()
    app.locator('heading[name="Protection Center"]').wait()
```

Run it with plain `pytest`. The `hangui` fixture uses a hangui server that is
already running (and leaves it running), or starts one for the test session
and stops it at the end. If no hangui binary is around, it is downloaded once
into the cache, and every step is printed on stderr:

```
hangui: binary not found (HANGUI_BIN, PATH, cache) — downloading 0.1.0 for linux-x86_64
hangui: https://github.com/insigmo/hangui/releases/download/v0.1.0/hangui-0.1.0-linux-x86_64.gz
hangui:   -> /home/u/.cache/hangui/0.1.0/hangui
hangui: 6.2 MB, sha256 ok, ready in 3.1 s
```

## Without pytest

```python
import hangui

app = hangui.launch("gnome-calculator")  # starts (or finds) hangui, then the app
app.locator('button[name="7"]').invoke()
print(app.locator("edit").text())
app.close()  # closes the app and the server it started
```

or with an explicit client:

```python
with hangui.start() as client:  # connect, or start `hangui serve`
    app = client.launch("gnome-calculator")
    print(client.tree(app.selector, text=True))
```

`hangui.connect()` only connects (raises `NotRunning` otherwise),
`hangui.is_running()` asks without raising, and `hangui.ensure_binary()`
(or `python -m hangui fetch` in a CI image) finds or downloads the binary
without starting anything.

## Selectors and locators

Selectors are hangui's (`application[name="x"] >> button[name~="scan"]`,
`*[id="okButton"]`, `tab_list > tab:nth(2)`). A `Locator` is lazy: the
selector is resolved again on every call, and actions wait (default 5000 ms)
until exactly one visible, enabled element matches.

| Locator | |
|---|---|
| `invoke`, `click(button, count)`, `type(text)`, `press(chord)`, `set_value(v)`, `toggle`, `focus`, `select`, `expand`, `collapse`, `scroll_into_view` | actions; each takes `timeout=` (ms) and `no_fallback=` |
| `wait(state=None)`, `wait_gone()` | wait for the element (in a state such as `"checked"`) or for it to vanish |
| `exists()`, `count()`, `all()` | now, without waiting |
| `inspect()`, `text()`, `screenshot(path)` | the element, its value (or name), a PNG |

The client also has `apps`, `tree` (`text=True` for the indented form),
`find`, `inspect`, `wait`, `screenshot`, `doctor`, `selector_for` (a stable
selector for an element, for writing tests), `type`, `press` and
`reset_fixture`.

## Errors

Every error is a `hangui.HanguiError` with `code`, `message`, `fix`,
`candidates` and `cause`; subclasses by code: `NotFound`, `Ambiguous`,
`Disabled`, `Timeout`, `Unsupported`, `PermissionDenied`, `Stale`,
`UsageError`, `InternalError`, `Forbidden`, `PortInUse`, `NotRunning`,
`ProtocolMismatch`, `ServerStartFailed`, `BinaryNotFound`, `DownloadFailed`.
The text of the error includes the fix and the candidates, so whoever repairs
the test (you, or an AI) sees what to change.

## Settings

The first one found wins.

| What | Argument | Environment | Then |
|---|---|---|---|
| address | `url` / `port` | `HANGUI_URL`, `HANGUI_PORT` | `http://127.0.0.1:7357` |
| token | `token` | `HANGUI_TOKEN` | the server's state file (loopback only) |
| binary | `binary` | `HANGUI_BIN` | `PATH`, cache, download |
| action timeout | `timeout` (ms) | `HANGUI_TIMEOUT_MS` | 5000 |

Also: `HANGUI_START_TIMEOUT_MS` (10000), `HANGUI_CACHE_DIR`,
`HANGUI_DOWNLOAD=0` (never download), `HANGUI_DOWNLOAD_URL`,
`HANGUI_DOWNLOAD_TIMEOUT_MS` (120000), `HTTPS_PROXY` / `NO_PROXY`.

pytest options: `--hangui-port` (`0`: a private server on a free port, for
parallel workers), `--hangui-url`, `--hangui-bin`, `--hangui-fixture` (serve a
recorded tree instead of the desktop). When a test that used `hangui_app`
fails, a screenshot and the text tree of each of its applications are saved
in the test's `tmp_path` and added to the report.

## Versions

The package version equals the hangui version it is built for
(`HANGUI_VERSION`); it downloads exactly that hangui release and checks it
against sha256 sums embedded in the package.

## Development

```
uv venv && uv pip install -e . pytest mypy ruff hatchling
HANGUI_BIN=/path/to/hangui HANGUI_CONFORMANCE=/path/to/hangui-conformance-<version> pytest
mypy && ruff check && ruff format --check
```

`HANGUI_CONFORMANCE` is the unpacked `hangui-conformance-<version>.tar.gz`
from the hangui release (or its `.tar.gz` path); without it and `HANGUI_BIN`
the tests that need a server are skipped.
