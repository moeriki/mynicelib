# Development: tests and the CLI

## Tests

The system `python3` is PEP-668 externally managed, so use a venv:

```bash
python3 -m venv .venv && .venv/bin/pip install pytest zeroconf
.venv/bin/python -m pytest -q
```

The suite includes the golden `<Sign>` vectors for STATUS and CHANGE (`docs/capture-findings.md` §5, §7).

## The live CLI

The CLI reads `NHK_*` from `.env.local`. `step`, `open`, `close` and `stop` move the real gate.

```bash
.venv/bin/python -m mynicelib status          # read-only
.venv/bin/python -m mynicelib step            # byte-verified move (app tile = 001)
```

Reuse the already-approved credential in `.env.local` (`NHK_USERNAME`, `NHK_PAIRING_PASSWORD`,
`NHK_SOURCE`, `NHK_TARGET_MAC`, relay `:7890`); no re-pairing needed. The `pairingPassword` is
long-lived and reusable off-device.

Prefer an explicit `close` (`004`) over a bare `step` when a definite end state matters: the gate
auto-closes ~10–15 s after opening, whatever was sent (`docs/capture-findings.md` §8).

## Home Assistant integration

`custom_components/mynice/` vendors the library. After a library change, re-sync it with
`tools/vendor_lib.py`. `hacs.json` at the root makes the repo HACS-installable.
