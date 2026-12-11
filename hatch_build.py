"""Build hook: embed the release's sha256 table before the package is built.

If ``GUIRO_CHECKSUMS`` names a ``checksums.json`` (or one lies in the
repository root), ``guiro/_checksums.py`` is regenerated from it. A release
build sets ``GUIRO_RELEASE=1``, which makes a missing table an error: a
published package must be able to download guiro (contracts.md §11.6).
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any, Dict

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class ChecksumsHook(BuildHookInterface):  # type: ignore[type-arg]
    PLUGIN_NAME = "custom"

    def initialize(self, version: str, build_data: Dict[str, Any]) -> None:
        root = Path(self.root)
        source = os.environ.get("GUIRO_CHECKSUMS", "").strip()
        checksums = Path(source) if source else root / "checksums.json"
        if checksums.is_file():
            spec = importlib.util.spec_from_file_location("gen_checksums", root / "scripts" / "gen_checksums.py")
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.generate(checksums, root)
        elif os.environ.get("GUIRO_RELEASE") == "1":
            raise RuntimeError("GUIRO_RELEASE=1 but no checksums.json: set GUIRO_CHECKSUMS to the release's file")
