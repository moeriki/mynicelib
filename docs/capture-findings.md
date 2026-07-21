# Capture & validation findings — chunk 1

Captured 2026-07-21 against the real account + gate, on a rootable emulator
(`Pixel_3a_API_33_arm64-v8a`, google_apis image, `adb root` + frida-server 17.16.3)
with the MyNice app `com.niceforyou.welcome` 1.3.1. The reverse-engineered docs in
`protocol/` and `cloud/` are now **verified against real bytes**; corrections below.

**Secrets are not in this file.** The account password and the device
`pairingPassword` live in the gitignored `.env.local`.

## TL;DR — what's now verified

- ✅ **Cloud OAuth** (`oauth/token` password grant) works with the documented public
  Basic client cred → `HTTP 200`, real token shape.
- ✅ **Cloud REST (Bearer)** works; the account is **ADMIN** of the gate.
- ✅ **NHK transport is the cloud relay** `integration.niceappdomain.com:7890`
  (confirmed by the device's live TCP connection). The NAT'd emulator never touches
  the LAN — exactly as the handoff predicted.
- ✅ **The `<Sign>` byte layout is validated** — reproduced byte-exactly against 5 real
  captured messages (STATUS/INFO/CHECK). This was chunk 2's single biggest risk.
- ✅ **The per-user `pairingPassword` was extracted** (in `.env.local`).
- ✅ Bonus: the **setup code**, and the cloud relay's own controller credential, both
  leak from `GET api/v1/accessory`.
- ✅ **(chunk 3) The `CHANGE` gate-move command is byte-captured & verified** — it's
  `<T4Action>` (base64 code), `<Sign>` LAST, no PIN. Fixes the chunk 2 CHANGE bug and
  the wrong `<DoorAction>` guess. Full command-code table + golden vector in §7.
- ✅ **(chunk 4) The stuck-`closing` quirk is device/firmware-side, not a lib bug** — the
  app's "Step-by-Step" is byte-identical to the lib's `step()` (`001`); zero wire delta.
  The gate **auto-closes after ~10–15 s**, an independent state change and the prime
  suspect for the stuck status. Full app command map + analysis in §8.

---

## 1. Cloud OAuth (validated)

```
POST https://integration.niceappdomain.com/myNiceCloud/oauth/token
     ?grant_type=password&username={email}&password={pw}
Authorization: Basic YW5kcm9pZC1jbGllbnQtaWQ6YW5kcm9pZC1jbGllbnQtaWRfMjE=
Content-Type: application/json
→ HTTP 200
{ "access_token": "…(96)", "refresh_token": "…(97)",
  "token_type": "Bearer", "expires_in": 3600, "scope": "read write" }
```

Doc corrections: `token_type` is **`Bearer`** (capitalised, not `bearer`), and there is
an extra **`scope: "read write"`** field. Otherwise as documented.

## 2. Cloud REST / account (validated, read-only)

`GET api/v1/macrouser/user` and `GET api/v1/users/data-act/me` (no args, Bearer) both
`HTTP 200` and return the whole account graph. Key facts:

| Field | Value |
|---|---|
| User | <redacted>, id `00000`, `userState=AVAILABLE` |
| Home | id `10000`, "Home", <city> |
| Accessory | **IT4WIFI**, MAC **`AA:BB:CC:DD:EE:FF`**, serial `0X00000000N0000000`, fw `0.4.43`, `maintenanceState=ONLINE` |
| **My permission** | **`ADMIN`** on the accessory |
| Automation | id `20000`, model `SLIGHTR10`, `GATE.SLIDING`, `deviceId="1"`, `protocol=NHK_BIDI`, `pinCode=0000`, physical state `CLOSED` |

`GET api/v1/accessory?accessoryMacAddress=AA:BB:CC:DD:EE:FF` additionally leaks:

- **`setupCode` = `753-XX-XXX`** (full value in `.env.local` as `NHK_SETUP_CODE`) — the
  pairing/setup code. The lib can **self-pair without the physical sticker** using it.
- `cloudUser": "cloud_user_XXXXXXXXXXXXXXXX"` +
  `cloudSecurePassword": "<redacted: see .env.local>"` (64-hex) — the **cloud relay's own NHK
  controller** credential (the `controllerID="CLOUD"` user). **This is NOT the app
  user's pairing password** (see §4) — it's a separate approved user.

### The `accessoryuser` open question — NOT fired

`PUT api/v1/accessoryuser {permissions:"user"}` (the `wait→user` unblock, Path B) was
**deliberately not sent** — it mutates the gate's access-control list, an
outward/irreversible action needing an explicit go-ahead. What we *did* confirm: the
account is ADMIN (so the call is authorised), and there is currently **no pending
`hass_nicegate` user** to approve — `GET home/invite?homeId=10000` returns an empty
redeem list, and there is no cloud GET for accessory users. If/when an HA user is
paired and stuck at `wait`, run `tools/approve_user.py` (needs the MAC above).

## 3. NHK transport — cloud relay (confirmed)

The device held an ESTABLISHED TCP connection to `63.182.6.157:7890`
(`integration.niceappdomain.com:7890`, `0x1ED2`) throughout. **Default transport for
the lib should be the relay**, with local mDNS (`:8080`/`:443`) as an optimisation
only when on-LAN. TLS is trust-all (no validation/pinning), confirmed by
`NHKConnection.envelopSSLConnection`.

## 4. NHK session credential (extracted)

Captured via frida hook on `NHKProtocolImpl.connect(username, appUdid, target, gwId,
pairingPassword)`:

```
username        = user_00000              (email-prefix + user id, NOT the email)
source/appUdid  = ios_app_XXXXXXX        (yes, "ios_app" prefix even on Android)
target          = AA:BB:CC:DD:EE:FF      (MAC WITH colons)
gwId            = ""                      (empty)
pairingPassword = <pairing-password: see .env.local>         (64-hex → in .env.local)
```

The session key derivation was confirmed from source and matches the docs exactly:
`sessionPassword = SHA256( hexToBytes(pairingPassword) ‖ invert(sc) ‖ invert(cc) )`.
This `pairingPassword` is long-lived and reusable — the lib persists it and re-CONNECTs
without re-pairing. (A fresh app install obtained it right after cloud login, so the
cloud evidently provisions it; the lib can rely on it being available per user+device.)

## 5. The `<Sign>` algorithm — VERIFIED byte-exactly

Golden vector, captured from the live signed STATUS:

```
sessionPassword (hex) = 00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff

message on the wire (STX … ETX), CRLF line endings:
\x02<Request gw="" id="513" protocolType="NHK" protocolVersion="1.0" source="ios_app_XXXXXXX" target="AA:BB:CC:DD:EE:FF" type="STATUS">\r\n   <Sign>4UjQJW0e0KinBZZ1I+t9tcY06717Uy9L1RBZuhorOmA=</Sign>\r\n</Request>\x03

signed prefix = bytes from the start up to (excluding) "<Sign>":
'<Request gw="" id="513" protocolType="NHK" protocolVersion="1.0" source="ios_app_XXXXXXX" target="AA:BB:CC:DD:EE:FF" type="STATUS">\r\n   '

Sign = base64_nowrap( SHA256( SHA256(prefix_utf8) ‖ sessionPassword ) )
     = 4UjQJW0e0KinBZZ1I+t9tcY06717Uy9L1RBZuhorOmA=   ✅ matches
```

Reproduced independently in Python for **all 5** captured messages (STATUS, INFO,
CHECK) — every signature matched. The `<Sign>` implementation is de-risked.

### Serialization corrections to `protocol/` (important for chunk 2)

The `Persister().write(...)` output differs from the docs' guesses:

1. **No `<?xml … ?>` prolog.** The serialized message starts directly at `<Request`.
   The signed prefix therefore does **not** include any declaration.
2. **Attributes are emitted ALPHABETICALLY**, not in field/declaration order:
   `gw  id  protocolType  protocolVersion  source  target  type`.
   (`protocol/03` guessed `id source target gw …` — wrong; sign over the alpha order.)
3. **`gw=""` is always present** even when empty (do not omit it).
4. **`target` keeps its colons** (`AA:BB:CC:DD:EE:FF`), not stripped.
5. Indentation is **3 spaces**, line endings **`\r\n`** (formatMessage upgrades `\n`).
   Child `<Sign>` sits on its own indented line.

So the lib must emit this exact template and hash the literal bytes — do not use a
generic serializer. The `formatMessage` logic (unescape → expand self-closing root →
`\n`→`\r\n` → sign the pre-`<Sign>` slice) is confirmed verbatim in
`NHKParseMessage.formatMessage`.

## 6. Not yet done (optional / needs go-ahead)

- **Host-side relay round-trip** (CONNECT + signed STATUS from off-device, script at
  `$CLAUDE_JOB_DIR/tmp/relay_status.py`): written and ready, but **blocked pending
  authorization** — it opens an authenticated TLS session to the external gateway for a
  physical gate. It would additionally prove the credential is reusable off-device and
  that the relay routes by `target`. Run it (or a `STATUS`-only read) once you're happy
  to hit the live gate. *(Chunk 2 later confirmed this works off-device: STATUS
  round-trips live via the relay from the host.)*
- ~~**A captured `CHANGE` (open/close)**~~ — **DONE, see §7 below.** The command was
  captured live and the `<DoorAction>` guess in `protocol/03` was **wrong** — the real
  element is `<T4Action>`.

## 7. The `CHANGE` (gate move) command — VERIFIED byte-exactly (chunk 3)

Captured 2026-07-21 by tapping the gate tile in `com.niceforyou.welcome` 1.3.1, same
frida rig as chunk 1 (`Pixel_3a_API_33_arm64-v8a`, `formatMessage` hook). This settles
the one bug left from chunk 2 (CHANGE didn't move the gate). Three things were wrong in
our earlier `build_change_request()`; all are now fixed in the docs:

1. **The command element is `<T4Action>`, not `<DoorAction>`.** And its text is
   **base64**, not a plain word: `MDAx` = base64(`"001"`) = step-by-step. Full code
   table in `protocol/03`. (The app tile always sends `001` — for a step-by-step gate
   the device decides open-vs-close itself; both of our taps sent identical `001`.)
2. **`<Sign>` is the LAST child** (after `</Devices>`), not first. The signature covers
   the whole prefix *including the `<Devices>` body* up to `<Sign>`.
3. **No PIN** is sent (the automation's `pinCode=0000` does not appear in the body).

Also resolved: the cloud metadata's `protocol=NHK_BIDI` is **not** the Core
`RUN_COMMAND`/`<Position>` path — the real wire command is the IT4WIFI `<T4Action>` one.

### Golden CHANGE vector (reproduce in a unit test before touching the lib)

```
sessionPassword (hex) = 0f0e0d0c0b0a09080706050403020100f0e0d0c0b0a090807060504030201000
   (note: a per-session key — differs from §5's STATUS key; each CONNECT derives its own)

raw xml before formatMessage (\n newlines, empty <Sign> placeholder LAST):
<Request gw="" id="1537" protocolType="NHK" protocolVersion="1.0" source="ios_app_XXXXXXX" target="AA:BB:CC:DD:EE:FF" type="CHANGE">\n   <Devices>\n      <Device id="1">\n         <Services>\n            <T4Action>MDAx</T4Action>\n         </Services>\n      </Device>\n   </Devices>\n   <Sign></Sign>\n</Request>

framed wire bytes (STX … ETX, CRLF, <Sign> filled):
\x02<Request gw="" id="1537" protocolType="NHK" protocolVersion="1.0" source="ios_app_XXXXXXX" target="AA:BB:CC:DD:EE:FF" type="CHANGE">\r\n   <Devices>\r\n      <Device id="1">\r\n         <Services>\r\n            <T4Action>MDAx</T4Action>\r\n         </Services>\r\n      </Device>\r\n   </Devices>\r\n   <Sign>MrlzL7g0fj58oO7K02y1Ddgh2P44v98TpTcgWUiatFQ=</Sign>\r\n</Request>\x03

signed prefix = bytes from start up to (excluding) "<Sign>":
'<Request … type="CHANGE">\r\n   <Devices>\r\n      <Device id="1">\r\n         <Services>\r\n            <T4Action>MDAx</T4Action>\r\n         </Services>\r\n      </Device>\r\n   </Devices>\r\n   '

Sign = base64_nowrap( SHA256( SHA256(prefix_utf8) ‖ sessionPassword ) )
     = MrlzL7g0fj58oO7K02y1Ddgh2P44v98TpTcgWUiatFQ=   ✅ matches
```

Reproduced independently in Python — matches. The `formatMessage` mechanism is identical
to STATUS; only `<Sign>`'s position (last, after the body) changes for body-bearing
requests.

## 8. Full CHANGE command map + the "closing" stuck-status quirk (chunk 4)

Captured 2026-07-21 on the emulator (`Pixel_3a_API_33_arm64-v8a`, same `formatMessage`
frida rig). Goal: validate whether the **official app** exhibits the device-side
stuck-`DoorStatus=closing`-while-physically-closed quirk under the **same order of
operations** the lib used, and find any app-vs-lib delta on the wire.

**How the app's control UI is laid out.** A **short tap** on the Home tile does *not*
actuate — it opens the gate **detail view**. **Show more** in that view expands the full
button set. Every button emits exactly **one** `CHANGE` (one `formatMessage`), `<Sign>`
LAST, **no follow-up/finalizing command afterward**.

| Detail-view button | Wire element captured | Value |
|---|---|---|
| Open | `<DoorAction>open</DoorAction>` | word |
| Stop | `<DoorAction>stop</DoorAction>` | word *(inferred; Open/Close captured verbatim)* |
| Close | `<DoorAction>close</DoorAction>` | word |
| **Step-by-Step** | `<T4Action>MDAx</T4Action>` | **`001`** |
| Stop as remote | `<T4Action>MDAy</T4Action>` | `002` |
| Open as remote | `<T4Action>MDAz</T4Action>` | `003` |
| Close as remote | `<T4Action>MDA0</T4Action>` | `004` |

**Key result — there is ZERO wire delta on the path that triggered the quirk.** The app's
**Step-by-Step** button sends byte-for-byte the same request as the lib's `step()`:
`<T4Action>MDAx</T4Action>` (`001`), `<Sign>` last. The device cannot tell the app and the
lib apart, so any stuck-`closing` the lib provokes via `001`, the app provokes identically.
This confirms the quirk is **device/firmware-side**, not a lib bug.

Resolution of the chunk-3 handoff hypotheses:
- **#1 (detail view sends explicit 003/004 instead of 001): partially true but not the fix.**
  The detail view *does* expose `003`/`004` (the "…as remote" buttons) and `<DoorAction>`
  word commands — but its **Step-by-Step is still `001`**, identical to us. The app is not
  doing something magically different for the same step action.
- **#2 (app sends a follow-up command after CHANGE we omit): DISPROVEN.** One CHANGE per
  button press, nothing after.
- **#3 (firmware quirk the app inherits too): CONFIRMED as the operative explanation.**

**Observed behavior (app-driven, `001` only):** the first open/close cycle settles cleanly
(`Opened` → `Closed`), matching the lib. Across ~15 successive Step-by-Step presses the
observed state **desyncs from a naive press-count model** (an odd number of presses from
`Closed` ended `Opened`, etc.), because `001` leaves direction to the device's own state
machine **and** the gate is changing state on its own (see auto-close below). The specific
stuck-`closing`-while-closed was **not reproducible on demand** here (consistent with the
lib seeing it only intermittently, on "a later cycle").

**⚠ The gate AUTO-CLOSES after a ~10–15 s timeout (user-confirmed).** This is the single
most important behavioral fact for interpreting states, and the **prime suspect for the
stuck-`closing`**:
- Auto-close is a **background state change independent of any app/lib command**. Any status
  or press-count model that assumes state only changes in response to our commands is wrong —
  the gate may be mid-auto-close (`closing`) or already re-closed when we next read it.
- **Likely stuck-`closing` mechanism:** a `001` (step) issued *while the gate is already
  auto-closing*, or the auto-close motion finishing without the controller latching the
  fully-closed limit event, leaves `DoorStatus=closing` (Obstruct=0) with the gate physically
  seated closed. Both the app and the lib are equally exposed — the auto-close is device-side.
- **Practical implications for the lib:** (a) don't treat a post-command `closing` as an error
  — poll STATUS and expect it to resolve to `closed` within the timeout, and treat a
  `closing` that persists well past ~20 s as the known device quirk, not a lib fault;
  (b) if you need the gate to *stay* open, a single `open`/`003` is not enough — it will
  auto-close; (c) prefer explicit `close`/`004` over bare `step` so a close command is never
  ambiguously interpreted against an in-progress auto-close.

**Actionable delta = command CHOICE, not serialization.** Explicit **Close**
(`<DoorAction>close</DoorAction>`) and **Close as remote** (`004`) each drove a deterministic
`Opened`→`Closed` end-state in testing, whereas bare **`001`** is the drift-prone one. The
lib already maps `open/close/stop` → `003/004/002` ("…as remote"); prefer those (or explicit
`<DoorAction>` close) over bare `step()` whenever a definite end-state matters.

> Caveat / one loose end: the detail-view **Open** (`<DoorAction>open</DoorAction>`) did
> **not** appear to move the gate from `Closed` in one trial (STATUS still read `closed`),
> yet **Close** (`<DoorAction>close</DoorAction>`) moved `Opened`→`Closed` fine. The
> `<DoorAction>` word-form open may be unreliable on this automation; the `<T4Action>`
> `003`/`004` path is the proven one and is what the lib uses. Worth one more capture to
> confirm before relying on `<DoorAction>` words.

## Repro notes

- Rootable AVD: `Pixel_3a_API_33_arm64-v8a` (google_apis, not Play) → `adb root`.
- frida-server `17.16.3` android-arm64 at `/data/local/tmp/frida-server`; hook script
  (`formatMessage` + `NHKProtocolImpl.connect`) at `$CLAUDE_JOB_DIR/tmp/hook.js`.
- Cloud REST validated with plain `curl` from the host (no app needed).
- mitmproxy CA was installed to the system store but is **not needed** — the NHK plaintext
  comes from the frida hook, and cloud REST was validated directly.
