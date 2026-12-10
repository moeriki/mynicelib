# mynicelib

A dependency-light Python client for Nice IT4WIFI / NHK gates, plus the Home Assistant integration
in `custom_components/mynice/` (vendors the lib: re-sync with `tools/vendor_lib.py` after lib changes).

- `docs/capture-findings.md` is the byte-verified ground truth; start there. `docs/protocol/` and
  `docs/cloud/` are the spec.
- `step`, `open`, `close` and `stop` physically move a real gate. Only `status` and the tests are safe
  to run unasked.
- The gate auto-closes ~10–15 s after opening; a `closing` that lingers past ~20 s is the device, not a bug.
- Secrets live only in the gitignored `.env.local` (`NHK_*`). This repo is public.

## Read before

- Running tests or the CLI: `docs/development.md`
- Regenerating the decompiled APKs or new captures: `docs/reverse-engineering.md`
