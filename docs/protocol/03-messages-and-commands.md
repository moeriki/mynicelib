# NHK messages, gate commands & status

XML is serialized with SimpleFramework XML (`org.simpleframework.xml.Persister`).
Root element is `<Request>` for requests, `<Response>` for replies, `<Event>` for
unsolicited pushes. All share the base attributes below.

## Base envelope (`NHKBaseRequest` / `NHKBaseResponse` / `NHKBaseEvent`)

| Attribute | Meaning |
|-----------|---------|
| `id` | message id (see `01-transport.md`; responses echo it) |
| `source` | app UDID (client id) on requests; device id on responses/events |
| `target` | device id / MAC on requests |
| `gw` | gateway id (optional) |
| `protocolType` | `NHK` (or `WNC` for WiFi config) |
| `protocolVersion` | `1.0` |
| `type` | request type (see below) |

Requests that require a session also carry a **`<Sign>…</Sign>`** child (empty
placeholder at build time, filled by `formatMessage` — see `02-crypto-and-auth.md`).
**`<Sign>` is always the LAST child of `<Request>`**, and the signature covers every
byte before the literal `<Sign>` tag. For body-less requests (STATUS) that means it sits
right after the opening tag; for body-bearing requests (CHANGE) it follows the body
(`</Devices>`) and the signature therefore covers the body. Verified byte-exactly for
both — see `../capture-findings.md` §5 (STATUS) and §7 (CHANGE).

## Two device families

The MyNice app talks to several Nice WiFi modules discovered over mDNS. The wire
framing, TLS, pairing and signing are **identical** across them; only the command
payload differs:

1. **IT4WIFI gate/garage module** → package `com.niceforyou.nhk_wifi_accessory`.
   Movement is a **`CHANGE`** request carrying a **`<T4Action>`** element whose text
   is the **base64** of a 3-char command code (see table). This is what our gate uses
   (**byte-captured live** — see `../capture-findings.md` §7). The `<DoorAction>`
   variant below is a *different* WiFi module family and is **not** what this project
   targets.
2. **BiDiWiFi / Core "T4" bidirectional automations** → package
   `com.niceforyou.nhk_core` (`CoreProtocol`). Movement is a **`RUN_COMMAND`**
   request carrying a `<Position>` (0–100) or an action type. Used for
   position/dimmer-style bidirectional automations. **Not** used by our gate — the
   `NHK_BIDI` label in the cloud metadata was misleading; the actual wire command is
   the IT4WIFI `<T4Action>` path.

All are documented below.

---

## IT4WIFI gate command — `CHANGE` with `<T4Action>` ✅ BYTE-CAPTURED

Built in `AutomationRepositoryImpl.changeCommand()` (sets
`DeviceChange.ServiceCommand.T4Action`). The actuator/door id on an IT4WIFI is **`1`**.
The command code table lives in `AutomationAction.Type` (`funct` = the base64 sent on
the wire, `value` = the decoded ASCII hex). **The tile in the app sends step-by-step
(`001`); for a step-by-step gate the device's own state machine decides open vs close.**

Exact request captured live from `com.niceforyou.welcome` 1.3.1 (before STX/ETX framing,
`\n` newlines shown; `formatMessage` upgrades to `\r\n` and fills `<Sign>`):

```xml
<Request gw="" id="1537" protocolType="NHK" protocolVersion="1.0" source="ios_app_XXXXXXX" target="AA:BB:CC:DD:EE:FF" type="CHANGE">
   <Devices>
      <Device id="1">
         <Services>
            <T4Action>MDAx</T4Action>
         </Services>
      </Device>
   </Devices>
   <Sign></Sign>
</Request>
```

Corrections to earlier guesses (all confirmed by the capture):

- **Element is `<T4Action>`, not `<DoorAction>`.** Its text is **base64**, not a plain
  word. `MDAx` = base64(`"001"`) = step-by-step.
- **`<Sign>` is the LAST child of `<Request>`** (after `</Devices>`), on its own
  3-space-indented line. It is **not** first. (For body-less STATUS there is no body,
  so `<Sign>` simply sits right after the opening tag — the rule "`<Sign>` is always
  last, signature covers everything before it" holds for both.)
- The signature covers the whole prefix **including the `<Devices>` body** up to the
  literal `<Sign>` (including the trailing `\r\n   ` indent). Same
  `SHA256(SHA256(prefix) ‖ sessionPassword)` algorithm as STATUS — golden vector in
  `../capture-findings.md` §7, reproduced byte-exactly.
- **No PIN is sent.** The automation's `pinCode` (cloud metadata) does not appear in the
  request body.
- Envelope attributes are the same alphabetical order / `gw=""` / colon-keeping `target`
  as every other request (chunk 1, `02-crypto-and-auth.md`).

Device replies with an empty `<Response type="CHANGE"></Response>`; no `<Error>` child
= accepted.

### T4Action command codes (`AutomationAction.Type`, IT4WIFI)

`T4Action` text = `base64(value)`, where `value` is the ASCII string in the table.
Which codes a given gate accepts is gated by a hardware bitmask
(`SupportedAutomationActionsKt.getWifiAccessorySupportedCommands(hexBitMask)`: a code is
supported iff `(1 << hexToDec(value)) & bitmask != 0`). Our SLIDING gate's tile uses
`001`; the rest are available where the hardware advertises them.

| Command | `value` | `T4Action` (base64) |
|---|---|---|
| Step-by-step (SBS) — **the app tile** | `001` | `MDAx` |
| Stop (as remote) | `002` | `MDAy` |
| Open (as remote) | `003` | `MDAz` |
| Close (as remote) | `004` | `MDA0` |
| Partial opening 1 / 2 / 3 | `005` / `006` / `007` | `MDA1` / `MDA2` / `MDA3` |
| Apartment step-by-step | `00b` | `MDBi` |
| Step-by-step HP | `00c` | `MDBj` |
| Open and block | `00d` | `MDBk` |
| Close and block | `00e` | `MDBl` |
| Block | `00f` | `MDBm` |
| Release | `010` | `MDEw` |
| Light timer on / toggle | `011` / `012` | `MDEx` / `MDEy` |
| Step-by-step door master | `013` | `MDEz` |
| Open / close door master | `014` / `015` | `MDE0` / `MDE1` |
| Step-by-step door slave | `016` | `MDE2` |
| Open / close door slave | `017` / `018` | `MDE3` / `MDE4` |
| Release and open | `019` | `MDE5` |
| Release and close | `01a` | `MDFh` |
| Enable / disable BlueBus inputs | `01b` / `01c` | `MDFi` / `MDFj` |

Every one of these is the **same CHANGE envelope** — only the `<T4Action>` text differs.
So "open and block", "release", etc. are structurally identical to open/close; a lib
just needs a name→base64 map.

---

## IT4WIFI gate command — `CHANGE` with `<DoorAction>` (other WiFi family, NOT our gate)

A *different* WiFi accessory family uses a plain `<DoorAction>open|close|stop` instead of
`<T4Action>`. `DeviceChange.ServiceCommand` carries both fields; the app fills exactly
one depending on the accessory type (`AutomationAction.Type.isT4ActionType` vs
`isDoorActionType`). Our IT4WIFI gate uses `<T4Action>` (captured); this `<DoorAction>`
shape is documented only for completeness and is **unverified against our device**.

```xml
<Request … type="CHANGE">
   <Devices><Device id="1"><Services>
      <DoorAction>open</DoorAction>
   </Services></Device></Devices>
   <Sign></Sign>
</Request>
```

## IT4WIFI status — `STATUS` / `INFO`

`STATUS` and `INFO` requests are just `<Request type="STATUS"><Sign>…</Sign></Request>`
(signed, no other body). The `STATUS` response reports each device's state:

```xml
<Response id="…" source="{deviceMac}" target="{appUdid}"
          protocolType="NHK" protocolVersion="1.0" type="STATUS">
   <Interface .../>
   <Devices>
      <Device id="1">
         <Properties>
            <DoorStatus>closed</DoorStatus>
            <Obstruct>0</Obstruct>
         </Properties>
         <Services> … </Services>
      </Device>
   </Devices>
</Response>
```

Door state string is **`<DoorStatus>`** with values (`NHKConstants.STATUS_*`):
`open`, `opening`, `closing`, `closed`, `stopped`.

## Unsolicited state events — `<Event type="CHANGE">`

The device pushes state changes on the same socket (`NHKChangeEvent`). Listeners
route them by target. Poll `STATUS` if you don't want to rely on push events.

```xml
<Event id="…" source="{deviceMac}" target="{appUdid}"
       protocolType="NHK" protocolVersion="1.0" type="CHANGE">
   <Devices><Device id="1"><Properties>
      <DoorStatus>opening</DoorStatus>
   </Properties></Device></Devices>
   <Timestamp>…</Timestamp>
</Event>
```

---

## BiDiWiFi / Core command — `RUN_COMMAND` with `<Position>`

`nhk_core` `CoreProtocol.runCommand(int outputId, Type type, Integer position)`
emits `type="RUN_COMMAND"`:

```xml
<Request … type="RUN_COMMAND">
   <Tables>
      <Table id="Output">
         <Output>{outputId}</Output>
         <Properties><Position>{0-100}</Position></Properties>
      </Table>
   </Tables>
   <Sign></Sign>
</Request>
```

Core status/state is read with `STATUS` / `DEVICE_STATUS` (`DeviceStatusRequest`
with `<Devices><Device id=".."><Properties><Status/><Position/><Info/></Properties>`).
Core request types (`CoreConstants`): `CHANGE, DEVICE_STATUS, BINDING, GROUPS,
GROUP_EDIT, INFO, LOGS, RUN_COMMAND, STATUS, SUBSCRIBE, TABLE_READ, TABLE_WRITE`.
`CHANGE` here is used for device admin (`Reboot`, `WiFiReset`, `FWupgrade`), not
movement.

---

## Full NHK request-type reference

`NHKConstants` (base SDK, pairing/session): `CHECK, CONFIG, CONNECT, IDENTIFY,
INFO, PAIR, PAIRINGS, REGISTER, SCAN, USER_EDIT, USER_NEW, VERIFY`.

- `PAIR` — first-time pairing (with `setupCode`), returns pairing password.
- `CONNECT` — start a session (challenge/response), yields session key.
- `VERIFY` — check a username exists / is valid.
- `CHECK` — session keepalive / permission check (returns your `perm`).
- `PAIRINGS` — list users/pairings on the device (admin).
- `USER_NEW` / `USER_EDIT` — create/modify a device user (admin).
- `IDENTIFY` — make the device blink/beep to identify it.
- `INFO` — device info (date, timezone, firmware).

`perm` values (`NHKConstants.PERMISSION_*`): `admin`, `user`, `wait`, `disable`.
A freshly PAIR-ed user starts at **`wait`** and must be approved (see
`../cloud/03-user-approval.md`).
