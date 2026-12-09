# Changelog

## 0.1.0 (unreleased)

First version, for hangui 0.1.0 (protocol 1).

- Client of `hangui serve` (contracts.md §10, §11): `is_running`, `connect`,
  `start`, `launch`, `ensure_binary`; `Hangui`, `App`, `Locator`.
- Errors by code (§6, §11.4), with `fix` and candidates in the message.
- Finding and downloading the binary with sha256 check (§11.6);
  `python -m hangui fetch`.
- pytest plugin: `hangui`, `hangui_app`, `--hangui-*` options, screenshot and
  tree of failed tests.
- Passes the hangui 0.1.0 conformance suite (local release build; the
  published release is pending).
