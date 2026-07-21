"""The custom component's vendored copy of the library must not drift.

Regenerate with ``python3 tools/vendor_lib.py``.
"""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "vendor_lib", Path(__file__).parent.parent / "tools" / "vendor_lib.py"
)
vendor_lib = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vendor_lib)


def test_vendored_lib_in_sync():
    for name in vendor_lib.VENDORED_MODULES:
        src = (vendor_lib.SRC / name).read_bytes()
        dest_path = vendor_lib.DEST / name
        assert dest_path.exists(), f"{name} missing — run tools/vendor_lib.py"
        assert dest_path.read_bytes() == src, (
            f"{name} out of sync — run tools/vendor_lib.py"
        )
