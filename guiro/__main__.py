"""``python -m guiro fetch``: find or download the guiro binary (for CI images)."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from ._binary import ensure_binary
from ._version import __version__
from .errors import GuiroError


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m guiro", description=f"guiro-python {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch", help="find or download the guiro binary into the cache; print its path")
    fetch.add_argument("--binary", help="use this binary instead of searching (like GUIRO_BIN)")
    sub.add_parser("version", help="print the SDK version")
    args = parser.parse_args(argv)

    if args.command == "version":
        print(__version__)
        return 0
    try:
        path = ensure_binary(args.binary)
    except GuiroError as err:
        print(f"guiro: {err}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
