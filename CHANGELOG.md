# Changelog

## 0.1.0 (unreleased)

First version, for guiro 0.1.0 (protocol 1).

- Client of `guiro serve` (contracts.md §10, §11): `is_running`, `connect`,
  `start`, `launch`, `ensure_binary`; `Guiro`, `App`, `Locator`.
- Errors by code (§6, §11.4), with `fix` and candidates in the message.
- Finding and downloading the binary with sha256 check (§11.6);
  `python -m guiro fetch`.
- pytest plugin: `guiro`, `guiro_app`, `--guiro-*` options, screenshot and
  tree of failed tests.
- Passes the guiro 0.1.0 conformance suite (local release build; the
  published release is pending).
