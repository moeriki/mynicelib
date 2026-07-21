#!/usr/bin/env python3
"""Sync the library into the Home Assistant custom component.

The custom component vendors ``mynicelib`` (stdlib-only, so a plain file copy)
to avoid a PyPI dependency in its manifest. Run this after changing the library:

    python3 tools/vendor_lib.py

``tests/test_vendor.py`` fails if the copies drift.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "mynicelib"
DEST = REPO / "custom_components" / "mynice" / "mynicelib"

# Only what the integration needs: no CLI, no cloud REST helper.
VENDORED_MODULES = [
    "__init__.py",
    "client.py",
    "crypto.py",
    "messages.py",
    "transport.py",
]


def sync() -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    for name in VENDORED_MODULES:
        shutil.copyfile(SRC / name, DEST / name)
    for stale in DEST.glob("*.py"):
        if stale.name not in VENDORED_MODULES:
            stale.unlink()
    print(f"synced {len(VENDORED_MODULES)} modules -> {DEST.relative_to(REPO)}")


def check() -> bool:
    ok = True
    for name in VENDORED_MODULES:
        dest = DEST / name
        if not dest.exists() or dest.read_bytes() != (SRC / name).read_bytes():
            print(f"out of sync: {name}", file=sys.stderr)
            ok = False
    return ok


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(0 if check() else 1)
    sync()
