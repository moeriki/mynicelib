# NHK authentication & crypto

Source: `com.niceforyou.nhk.util.Algorithms`, `NHKProtocolImpl`, `NHKParseMessage`.

All hex strings are **uppercase**. `invert(x)` reverses a byte array end-to-end.
`hexToBytes`/`bytesToHex` are standard. `||` = byte concatenation.

## Building blocks (`Algorithms`)

- `nextHexInt()` → random 32-bit int formatted as 8 uppercase hex chars
  (`%08X`). Used as the **client challenge `cc`**. (RNG seed is time+freeMemory —
  weak, but we just need any random value; use `secrets` in Python.)
- `sha256(a, b, c, …)` = `SHA256(a || b || c || …)` (single digest fed all parts
  in order).
- `base64Encode/Decode` use flag `2` = **`Base64.NO_WRAP`** (no trailing newline).
- `formatPairingPassword(bytes)` = uppercase hex of each byte, concatenated, no
  separators. (Effectively `bytesToHex(bytes).upper()`.)
- `checkSetupCode(cc, setupCode)` (the PAIR `check` attribute):
  ```
  buf = utf8(setupCode) || invert(hexToBytes(cc)) || utf8("Nice4U")
  check = uppercase( %08x of ( ~CRC32(buf) & 0xFFFFFFFF ) )
  ```

## The three secrets

1. **setupCode** — the pairing/setup code printed on the device / QR sticker
   (the "MyNice Sticker"). Only used during first pairing.
2. **pairingPassword** — long-lived secret derived at pairing time, stored by the
   app and reused for every future `CONNECT`. This is the credential our lib must
   persist.
3. **sessionPassword** — ephemeral per-connection key derived at `CONNECT`, used to
   sign every subsequent message.

## First pairing (`firstPair`, request type `PAIR`)

Client picks `cc = nextHexInt()`, sends a PAIR request with an `<Authentication>`
carrying `username, cc, CType=phone, OSType, OSVer, desc, check=checkSetupCode(cc, setupCode)`.

Device replies with `<Authentication>` containing a server challenge `sc` (hex).
Client computes the pairing password:

```
pairingPassword = formatPairingPassword(
    SHA256( utf8(setupCode)
            || invert(hexToBytes(sc))
            || invert(hexToBytes(cc))
            || utf8("Nice") ) )
```

(`formatPairingPassword` → 64-char uppercase hex string.)

There is also a re-pair path (`pair`) where the device *returns* an already-computed
`pwd` (base64) in the response and `pairingPassword = formatPairingPassword(base64Decode(pwd))`.
This is used when an admin adds a new user; the normal first-time flow is `firstPair`.

## Connect / session key (`connect`, request type `CONNECT`)

Client picks a fresh `cc = nextHexInt()`, sends CONNECT with `<Authentication username cc>`.
Device replies with `<Authentication>` containing a session `id` (int) and a fresh
server challenge `sc` (hex). Client derives:

```
sessionPassword = SHA256( hexToBytes(pairingPassword)
                          || invert(hexToBytes(sc))
                          || invert(hexToBytes(cc)) )
```

and stores `NHKSession{ id, sessionPassword, username, source, target, gwId }`.
`sessionPassword` is a raw 32-byte value (not hex).

> Note: `pairingPassword` is a hex string; `hexToBytes(pairingPassword)` turns the
> 64 hex chars back into 32 bytes before hashing.

## Per-message signature (`NHKParseMessage.formatMessage`)

Every **session-authenticated** request is serialized with an empty
`<Sign></Sign>` element as a placeholder. Before sending, if a session exists:

```
prefix = message_string[0 : index_of("<Sign>")]      # everything before the Sign tag
sig    = base64_nowrap( SHA256( SHA256(utf8(prefix)) || sessionPassword ) )
```

The `<Sign></Sign>` (or `<Sign/>`) placeholder is replaced with `<Sign>{sig}</Sign>`,
then the whole document is wrapped in STX/ETX and written.

Key subtleties for a correct reimplementation:
- The signed `prefix` is the exact serialized bytes **up to but not including** the
  literal `<Sign>` tag — including the `<?xml …?>` declaration, the `<Request …>`
  open tag with all attributes in SimpleXML's emitted order, and any child elements
  that appear before `<Sign>`.
- Line endings are normalized to `\r\n` before signing (`formatMessage` converts
  lone `\n` → `\r\n`). Sign over the CRLF form.
- XML entities are un-escaped first (`StringEscapeUtils.unescapeXml`) and any
  self-closing `<Foo …/>` root is expanded to `<Foo …>\n</Foo>` before signing.
- Requests with **no session** (PAIR, CONNECT, IDENTIFY, VERIFY, WNC*) are sent
  unsigned (no `<Sign>` element, `sessionPassword == null`).

## Summary of what our lib must store

Persist per device: `mac/target id`, `gwId`, `username`, and **`pairingPassword`**
(the 64-hex-char string). Everything else (cc, sc, sessionPassword, message ids) is
recomputed per connection.
