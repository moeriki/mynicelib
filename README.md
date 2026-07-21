# mynicelib — Nice IT4WIFI gate control + Home Assistant integration

A dependency-light Python client for **Nice IT4WIFI / NHK** gate modules (the ones the
**MyNice** app talks to), plus a ready-to-use **Home Assistant custom integration** that
exposes the gate as a `cover` entity with live push updates.

The protocol was reverse-engineered from the MyNice Android app and byte-verified against
a real gate — see [`docs/`](docs/) for the full protocol spec and
[`docs/capture-findings.md`](docs/capture-findings.md) for the verified wire facts.

> **Unofficial.** Not affiliated with Nice S.p.A. Use at your own risk — the commands
> physically move a gate.

## Home Assistant integration

[![Open your Home Assistant instance and open this repository inside HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=moeriki&repository=mynicelib&category=integration)

**Via HACS** (recommended): click the badge above (or HACS → *Custom repositories* → add
this repo URL with category *Integration*), install **MyNice Gate**, restart Home
Assistant, then add the integration under *Settings → Devices & services → Add
integration → MyNice Gate*.

**Manual**: copy `custom_components/mynice/` into your Home Assistant `config/custom_components/`
directory and restart.

You get:

- a **cover** entity (device class *gate*) — open / close / stop, with state pushed live
  from the device (`opening` / `closing` / `open` / `closed`);
- a **Step** button — the exact step-by-step command the MyNice app tile sends (for
  step-by-step gates the device itself decides open vs close);
- automatic reconnect if the relay drops the connection, plus a 60 s polling fallback.

### Credentials

The config flow asks for the four values of an already-paired NHK identity:

| Field | Example | What it is |
|---|---|---|
| Username | `user_00000` | The NHK username of an **approved** user on the device |
| Pairing password | *(base64 blob)* | The long-lived `pairingPassword` for that user |
| Source ID | `ios_app_XXXXXXX` | The app/client UDID the user was paired with |
| Gate MAC | `AA:BB:CC:DD:EE:FF` | The IT4WIFI module's MAC, colons kept |

These are the credentials the MyNice app stores after pairing; the pairing password is
long-lived and reusable off-device. See [`docs/protocol/02-crypto-and-auth.md`](docs/protocol/02-crypto-and-auth.md)
for how pairing works if you need to mint a fresh identity.

By default the integration talks to the gate through Nice's cloud relay
(`integration.niceappdomain.com:7890`), same as the app — it works from anywhere without
port forwarding. If your gate is reachable on the LAN you can point host/port at the
device directly (mDNS `_nhk._tcp`, port 8080).

### Known device quirk

Some gates **auto-close ~10–15 s after opening** (a device-side timer, independent of any
command), and the reported status can briefly linger in `closing`. A `closing` state that
persists past ~20 s is a firmware quirk, not an integration bug — the next poll corrects
it. Details in [`docs/capture-findings.md`](docs/capture-findings.md) §8.

## Using the library directly

Zero runtime dependencies (`zeroconf` only for the optional LAN discovery extra).

```python
from mynicelib import GateClient, DoorStatus

client = GateClient(
    username="user_00000",
    source="ios_app_XXXXXXX",
    target="AA:BB:CC:DD:EE:FF",
    pairing_password="…",
)
client.connect()
print(client.status())        # DoorStatus.CLOSED
client.add_status_listener(print)  # pushed events
client.step()                 # the app tile (001) — byte-verified
client.open()                 # "open as remote" (003)
client.close_gate()           # "close as remote" (004)
client.stop()                 # (002)
client.close()
```

The client is synchronous (thread-based reader); from async code run it in an executor —
that is exactly what the bundled Home Assistant integration does. Register
`add_disconnect_listener()` to get told when the peer drops the socket so you can
reconnect.

There is also a CLI for live testing:

```bash
python3 -m mynicelib status    # read-only
python3 -m mynicelib step      # MOVES THE GATE
python3 -m mynicelib listen    # stream pushed state changes
```

Credentials are read from a `.env.local` file (`NHK_USERNAME`, `NHK_SOURCE`,
`NHK_TARGET_MAC`, `NHK_PAIRING_PASSWORD`).

## Repo layout

```
mynicelib/               the library (stdlib only)
custom_components/mynice/  Home Assistant integration (vendors the library)
docs/                    reverse-engineered protocol + cloud API spec
tests/                   pytest, incl. golden <Sign> wire vectors
tools/                   vendor_lib.py (sync lib → custom component), cloud helpers
```

The custom component vendors a copy of the library so it installs with no PyPI
dependency; after changing the library run `python3 tools/vendor_lib.py` to re-sync
(`tests/test_vendor.py` fails if the copies drift).

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install pytest zeroconf
.venv/bin/python -m pytest -q
```

MIT licensed.
