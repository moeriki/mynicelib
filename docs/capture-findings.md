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
  to hit the live gate.
- **A captured `CHANGE` (open/close)** — not captured, because it physically moves the
  gate. The `<DoorAction>` XML in `protocol/03` is unvalidated bytes; validate it (and
  the alpha attribute order) the first time the lib issues a real command.

## Repro notes

- Rootable AVD: `Pixel_3a_API_33_arm64-v8a` (google_apis, not Play) → `adb root`.
- frida-server `17.16.3` android-arm64 at `/data/local/tmp/frida-server`; hook script
  (`formatMessage` + `NHKProtocolImpl.connect`) at `$CLAUDE_JOB_DIR/tmp/hook.js`.
- Cloud REST validated with plain `curl` from the host (no app needed).
- mitmproxy CA was installed to the system store but is **not needed** — the NHK plaintext
  comes from the frida hook, and cloud REST was validated directly.
