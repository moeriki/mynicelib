# Raw NHK wire-protocol trace (subagent report)

This is the verbatim deep-trace of the local NHK / IT4WIFI wire protocol produced
while reversing `com.niceforyou.welcome` 1.3.1. The distilled version lives in
`../protocol/`. Kept here for byte-level reference.

Key file references (under `work/jadx-out/sources/`):
`com/niceforyou/nhk/util/NHKParseMessage.java`, `.../NHKConnection.java`,
`.../util/Algorithms.java`, `.../util/ParserMethods.java`, `.../NHKSession.java`,
`.../util/NHKConstants.java`, `.../protocol/NHKProtocolImpl.java`;
`com/niceforyou/nhk_wifi_accessory/communication/request/ChangeRequest.java`,
`.../element/DeviceChange.java`, `.../communication/response/StatusResponse.java`,
`.../communication/event/NHKChangeEvent.java`, `.../protocols/BaseWiFiProtocol.java`,
`.../BaseWifiConstants.java`; `com/niceforyou/welcome/data/repositories/AutomationRepositoryImpl.java`;
`com/niceforyou/nhk/extra/discovery/NiceServiceDiscoveryManager.java`,
`.../NhkBonjourRepository.java`.

## Byte-level cheatsheet

- Framing: `0x02` + UTF-8 XML + `0x03`; CRLF line endings inside; no length prefix.
- TLS: `SSLContext.getInstance("SSL")`, trust-all cert manager, `startHandshake()`.
- Hex helpers: `hexStringToByteArray` (2 chars/byte), `invertArray` = full byte
  reversal, `intToHexString`/`nextHexInt` = `%08x` uppercase.
- Base64: `android.util.Base64` flag `2` = NO_WRAP, for both encode and decode.
- Per-message signature: `SHA256( SHA256(prefixBytes) || sessionPassword )` → Base64
  → placed in `<Sign>…</Sign>`. `prefixBytes` = serialized message from the start
  (incl. `<?xml?>` + `<Request …>` open tag, after CRLF normalization) up to but
  excluding the `<Sign>` tag.
- Session key (after CONNECT):
  `SHA256( hexToBytes(pairingPassword) || invert(hexToBytes(sc)) || invert(hexToBytes(cc)) )`.
- Pairing password (after PAIR):
  `bytesToHexUpper( SHA256( utf8(setupCode) || invert(hexToBytes(sc)) || invert(hexToBytes(cc)) || utf8("Nice") ) )`.
- PAIR `check` attribute:
  `%08X of ( ~CRC32( utf8(setupCode) || invert(hexToBytes(cc)) || utf8("Nice4U") ) )`.
- Message id: no session → `GLOBAL_COUNTER++` (from 1); with session →
  `(sessionId & 0xFF) | (GLOBAL_COUNTER++ << 8)`.
- Gate command element: **CORRECTION (byte-captured, chunk 3)** — our IT4WIFI gate uses
  `<T4Action>{base64 code}</T4Action>` (e.g. `MDAx`=base64"001"=step-by-step), NOT
  `<DoorAction>`, inside `<Device id="1"><Services>` of a `type="CHANGE"` `<Request>`,
  with `<Sign>` as the **last** child. `<DoorAction>open|close|stop` is a different WiFi
  module family. See `../protocol/03` + `../capture-findings.md` §7.
- Gate state element: `<DoorStatus>open|opening|closing|closed|stopped</DoorStatus>`
  inside `<Device><Properties>` of a STATUS `<Response>` or CHANGE `<Event>`.

## mDNS

Service types browsed: `_mfi-config._tcp.local.`, `_wnc-config._tcp.local.`,
`_nap._tcp.local.`, `_hap._tcp.local.`. TXT keys: `deviceid`/`id` (MAC),
`protovers`, `model`/`md` (`"Mfr - MODEL - hw"`), `sf`. Port = SRV record port;
fallback 443.

## Auth flow XML shapes

PAIR request:
```xml
<Request … type="PAIR"><Authentication username="{u}" cc="{CC}" CType="phone"
  OSType="android" OSVer="{v}" desc="{d}" check="{CRC}"/></Request>
```
PAIR response carries `<Authentication sc="{SC}" …/>`.

CONNECT request:
```xml
<Request … type="CONNECT"><Authentication username="{u}" cc="{CC}"/></Request>
```
CONNECT response `<Authentication id="{sessionId}" sc="{SC}"/>`; then derive session
key and sign all further requests.

VERIFY request: `<Request … type="VERIFY"><User username="{u}"/></Request>`.

(Old app `com.nice.hki` confirms the same, and adds the user-management commands
`PAIRINGS` → active/waiting user lists, and `USER_EDIT` →
`<User id="{id}" username="{u}" perm="{perm}" notify="{b}" desc="{d}"/>`.)
