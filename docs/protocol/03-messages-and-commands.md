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

## Two device families

The MyNice app talks to several Nice WiFi modules discovered over mDNS. The wire
framing, TLS, pairing and signing are **identical** across them; only the command
payload differs:

1. **IT4WIFI gate/garage module** → package `com.niceforyou.nhk_wifi_accessory`.
   Movement is a **`CHANGE`** request carrying a `<DoorAction>`. This is the classic
   gate opener. **Most likely what this project targets.**
2. **BiDiWiFi / Core "T4" bidirectional automations** → package
   `com.niceforyou.nhk_core` (`CoreProtocol`). Movement is a **`RUN_COMMAND`**
   request carrying a `<Position>` (0–100) or an action type. Used for
   position/dimmer-style bidirectional automations.

Both are documented below.

---

## IT4WIFI gate command — `CHANGE` with `<DoorAction>`

Built in `AutomationRepositoryImpl.changeCommand()` →
`BaseWiFiProtocol.change()`. The actuator/door id on an IT4WIFI is **`1`**.
Command strings: `open`, `close`, `stop` (`NHKConstants.COMMAND_*`).

Request (before signing + STX/ETX framing):

```xml
<?xml version="1.0" encoding="UTF-8"?>
<Request id="258" source="{appUdid}" target="{deviceMac}" gw="{gwId}"
         protocolType="NHK" protocolVersion="1.0" type="CHANGE">
   <Sign></Sign>
   <Devices>
      <Device id="1">
         <Services>
            <DoorAction>open</DoorAction>
         </Services>
      </Device>
   </Devices>
</Request>
```

`close` / `stop` swap the `<DoorAction>` text. Device replies with a `<Response
type="CHANGE">`; no `<Error>` child = accepted.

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
